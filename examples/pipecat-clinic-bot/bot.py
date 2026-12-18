"""A clinic phone bot in Pipecat with PHIZero on the model hop and the TTS hop. Local engines only.

    audio in -> Whisper STT (local) -> context -> PHIZero mask -> LLM -> PHIZero unmask
             -> TTS router: clean sentences to the "cloud" TTS, sentences with PHI to local Piper

The LLM is any OpenAI-compatible server (llama.cpp, Ollama) at LLM_BASE_URL, or a rule-based stub
(LLM_BASE_URL unset). The policy (examples/policy.yaml) treats the LLM as a cloud model that may
not get PHI, so it only ever sees tokens such as [NAME_1]. The "cloud" TTS here is a stand-in that
records the text it gets; put a hosted TTS service in its place in a real bot.

Fake patients only. Not a compliance guarantee.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path

from pipecat.frames.frames import (
    Frame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from phizero import PHIGuard
from phizero.adapters.pipecat import PHIMaskProcessor, PHIUnmaskProcessor, phi_tts_router

SYSTEM = """You are the phone agent of Riverside Family Clinic. Reply in one or two short sentences.
Caller details appear as placeholders such as [NAME_1], [DOB_1] or [PHONE_1]. Never ask what a placeholder means. You may repeat a placeholder exactly as written. Never make up names, dates, numbers or addresses.
Once the caller has given their name, start your next reply with "Thank you" and their name placeholder, for example "Thank you [NAME_1]."
For a booking, ask one question per reply, in this order: 1) "Can I have your full name?" 2) "Can you confirm your date of birth?" 3) "And your medical record number, please?" 4) "What is the best number to call you back on?" 5) say "You are booked for Tuesday at ten AM." and say goodbye."""


class TurnToContext(FrameProcessor):
    """Adds each final transcript to the call's context and asks the LLM (a simple user aggregator)."""

    def __init__(self, context: LLMContext):
        super().__init__()
        self.context = context

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and frame.text.strip():
            self.context.add_message({"role": "user", "content": frame.text.strip()})
            await self.push_frame(LLMContextFrame(self.context))
            return
        await self.push_frame(frame, direction)


class Record(FrameProcessor):
    """Writes what passes it to a JSONL file: the context the LLM gets, or the text a TTS gets."""

    def __init__(self, path: Path, what: str):
        super().__init__()
        self.path, self.what = path, what

    def _write(self, rec: dict):
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if self.what == "llm" and isinstance(frame, LLMContextFrame):
            self._write({"messages": frame.context.get_messages()})
        elif self.what == "tts" and isinstance(frame, LLMTextFrame):
            self._write({"text": frame.text})
        await self.push_frame(frame, direction)


class StubLLM(FrameProcessor):
    """No model: the rule-based booking flow, for a quick $0 smoke test. Thanks the caller by token."""

    FLOW = ["Sure. Can I have your full name?", "Thank you {name}. Can you confirm your date of birth?",
            "And your medical record number, please?", "What is the best number to call you back on?",
            "You are booked for Tuesday at ten AM. We will call {phone} if anything changes. Goodbye."]

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            msgs = frame.context.get_messages()
            step = sum(1 for m in msgs if m["role"] == "assistant")
            hist = " ".join(m["content"] for m in msgs if m["role"] == "user")
            tok = lambda lab, d: (re.search(rf"\[{lab}_\d+\]", hist) or [d])[0]  # noqa: E731
            text = self.FLOW[min(step, len(self.FLOW) - 1)].format(name=tok("NAME", "you"), phone=tok("PHONE", "you"))
            await self.push_frame(LLMFullResponseStartFrame())
            for i in range(0, len(text), 7):  # small chunks, as a streaming model sends them
                await self.push_frame(LLMTextFrame(text[i:i + 7]))
            await self.push_frame(LLMFullResponseEndFrame())
            return
        await self.push_frame(frame, direction)


class CloudTTSStandIn(FrameProcessor):
    """Stands in for a hosted TTS. Speaks nothing; the Record before it keeps what it was sent."""

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if not isinstance(frame, LLMTextFrame):
            await self.push_frame(frame, direction)


class TurnEnd(FrameProcessor):
    """Last in the pipeline: counts reply audio, adds the agent's (masked) reply to the context."""

    def __init__(self, guard: PHIGuard, call_id: str, context: LLMContext, guarded: bool):
        super().__init__()
        self.guard, self.call_id, self.context, self.guarded = guard, call_id, context, guarded
        self.audio_bytes = 0
        self.done = asyncio.Event()
        self._reply = ""

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TTSAudioRawFrame):
            self.audio_bytes += len(frame.audio)
        elif isinstance(frame, LLMTextFrame) and not self.guarded:
            self._reply += frame.text
        elif isinstance(frame, LLMFullResponseEndFrame):
            said = self.guard.session(self.call_id).last_agent_turn if self.guarded else self._reply
            self.context.add_message({"role": "assistant", "content": (said or "").strip()})
            self._reply = ""
            self.done.set()
        await self.push_frame(frame, direction)


def build(guard: PHIGuard, call_id: str, out: Path, *, stt, llm, local_tts, guarded: bool = True):
    """The bot's pipeline for one call. Returns (pipeline, context, turn_end)."""
    context = LLMContext(messages=[{"role": "system", "content": SYSTEM}])
    end = TurnEnd(guard, call_id, context, guarded)
    cloud_tts = Pipeline([Record(out / "cloudtts-received.jsonl", "tts"), CloudTTSStandIn()])
    piper = Pipeline([Record(out / "localtts-received.jsonl", "tts"), local_tts])
    if guarded:
        unmask = PHIUnmaskProcessor(guard, call_id, tts_engine="cloud-tts")
        # the branch name must be the policy's local engine (local_tts), or sentences with PHI reach no branch
        procs = [stt, TurnToContext(context), PHIMaskProcessor(guard, call_id, llm_engine="cloud-llm"),
                 Record(out / "llm-received.jsonl", "llm"), llm, unmask,
                 phi_tts_router(unmask, {"cloud-tts": cloud_tts, guard.policy.local_tts or "local-piper": piper}), end]
    else:  # PHIZero off: the same bot, everything to the "cloud" engines
        procs = [stt, TurnToContext(context), Record(out / "llm-received.jsonl", "llm"), llm, cloud_tts, end]
    return Pipeline(procs), context, end


def make_services(models: Path):
    """Pipecat's own local services: Whisper (faster-whisper, CPU), Piper, and the LLM."""
    from pipecat.services.piper.tts import PiperTTSService
    from pipecat.services.whisper.stt import WhisperSTTService

    stt = WhisperSTTService(settings=WhisperSTTService.Settings(model=str(models / "whisper-base.en")),
                            device="cpu", compute_type="int8")
    local_tts = PiperTTSService(settings=PiperTTSService.Settings(voice="en_US-lessac-medium"), download_dir=models)
    base = os.environ.get("LLM_BASE_URL")
    if base:
        from pipecat.services.openai.llm import OpenAILLMService
        llm = OpenAILLMService(api_key="local-no-key", base_url=base,
                               settings=OpenAILLMService.Settings(model=os.environ.get("LLM_MODEL", "local"),
                                                                  temperature=0.2, max_tokens=80, seed=7))
    else:
        llm = StubLLM()
    return stt, llm, local_tts
