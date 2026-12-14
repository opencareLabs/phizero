"""Pipecat adapter.

    pipeline = Pipeline([
        transport.input(), stt,
        user_aggregator,
        PHIMaskProcessor(guard, call_id, llm_engine="cloud-llm"),     # LLM sees tokens only
        llm,
        unmask := PHIUnmaskProcessor(guard, call_id, tts_engine="cloud-tts"),
        phi_tts_router(unmask, {"cloud-tts": cloud_tts, "local-piper": piper}),
        transport.output(), assistant_aggregator,
    ])

Tools: llm.register_function("book", guard_tool(guard, call_id, "book", book_handler)).
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Awaitable, Callable
from typing import Any

from pipecat.frames.frames import (
    EndFrame,
    Frame,
    InterimTranscriptionFrame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMTextFrame,
    TranscriptionFrame,
)
from pipecat.pipeline.parallel_pipeline import ParallelPipeline
from pipecat.processors.filters.function_filter import FunctionFilter
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from ..guard import PHIBlocked, PHIGuard

_SENTENCE_END = re.compile(r"[.!?](?:\s|$)")


def _text_of(content: Any) -> list[tuple[Any, str]]:
    """(holder, key) pairs of every text field in an OpenAI-style message content."""
    if isinstance(content, list):
        return [(p, "text") for p in content if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str)]
    return []


def _flat(messages: list[dict]) -> str:
    return "\n".join(m["content"] if isinstance(m.get("content"), str) else
                     " ".join(h[k] for h, k in _text_of(m.get("content"))) for m in messages)


def _map_text(m: dict, fn: Callable[[str], str]) -> dict:
    m = dict(m)
    c = m.get("content")
    if isinstance(c, str):
        m["content"] = fn(c)
    elif isinstance(c, list):
        parts = [dict(p) if isinstance(p, dict) else p for p in c]
        for holder, key in _text_of(parts):
            holder[key] = fn(holder[key])
        m["content"] = parts
    return m


class PHIMaskProcessor(FrameProcessor):
    """Place directly before the LLM service. Every message the LLM gets is masked.

    It also masks TranscriptionFrames if you place it right after STT instead.
    If PHI would still reach an LLM engine without phi_allowed, the context
    frame is dropped (the LLM is not called) and a blocked event is recorded.
    """

    def __init__(self, guard: PHIGuard, session_id: str, llm_engine: str, **kwargs):
        super().__init__(**kwargs)
        self.guard, self.session_id, self.llm_engine = guard, session_id, llm_engine
        self._done: set[str] = set()

    @property
    def session(self):
        return self.guard.session(self.session_id)

    def _mask(self, text: str, previous: str | None) -> str:
        if text in self._done:
            return text
        out = self.session.mask(text, previous_turn=previous)
        self._done.add(out)
        return out

    def mask_messages(self, messages: list[dict]) -> list[dict]:
        """Mask each message. A user message gets the assistant message before it as context;
        system, assistant and tool text get none (so a short reply is never taken as an answer)."""
        previous = ""
        out = []
        for m in messages:
            m = dict(m)
            role = m.get("role")
            ctx = previous if role == "user" else ""
            c = m.get("content")
            if isinstance(c, str):
                m["content"] = self._mask(c, ctx)
                text = m["content"]
            elif isinstance(c, list):
                parts = [dict(p) if isinstance(p, dict) else p for p in c]
                for holder, key in _text_of(parts):
                    holder[key] = self._mask(holder[key], ctx)
                m["content"] = parts
                text = " ".join(h[k] for h, k in _text_of(parts))
            else:
                text = ""
            if role == "assistant":
                previous = text
            out.append(m)
        return out

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame) and direction == FrameDirection.DOWNSTREAM:
            ctx = frame.context
            masked = self.mask_messages(ctx.get_messages())
            ctx.set_messages(masked)
            s = self.session
            if s.policy.engine(self.llm_engine).phi_allowed:
                pass
            elif s.learn(_flat(masked)):
                # The final check read the whole context and found more than the per-message
                # mask did. learn() kept those values: mask them, then check once more.
                masked = [_map_text(m, s.mask_known) for m in masked]
                for m in masked:
                    _map_text(m, lambda t: (self._done.add(t), t)[1])
                ctx.set_messages(masked)
                try:
                    s.assert_clean(_flat(masked), self.llm_engine)
                except PHIBlocked:
                    return  # do not call the LLM with PHI
            else:
                s.guard.ledger.add("llm", "allowed", engine=self.llm_engine, session=s.id)
        elif isinstance(frame, (TranscriptionFrame, InterimTranscriptionFrame)):
            frame.text = self.session.mask(frame.text)
        await self.push_frame(frame, direction)


class PHIUnmaskProcessor(FrameProcessor):
    """Place directly after the LLM service.

    Holds streamed LLM text until tokens are whole and a sentence ends, then
    asks the guard what the TTS may get: real values (allowed engine), real
    values routed to the local engine, or neutral words ("the number on file").
    """

    def __init__(self, guard: PHIGuard, session_id: str, tts_engine: str, **kwargs):
        super().__init__(**kwargs)
        self.guard, self.session_id, self.tts_engine = guard, session_id, tts_engine
        self._buf = ""
        self._turn = ""
        self.routes: dict[int, str] = {}  # frame id -> engine; read by phi_tts_router

    @property
    def session(self):
        return self.guard.session(self.session_id)

    def _ready(self) -> int:
        """Index up to which the buffer can be released."""
        cut = 0
        for m in _SENTENCE_END.finditer(self._buf):
            head = self._buf[: m.end()]
            if head.count("[") == head.count("]"):
                cut = m.end()
        return cut

    async def _release(self, text: str):
        if not text.strip():
            return
        self._turn += text
        route = self.session.for_tts(text, self.tts_engine)
        out = LLMTextFrame(route.text)
        self.routes[out.id] = route.engine
        while len(self.routes) > 512:  # router reads each id once; keep the map small
            self.routes.pop(next(iter(self.routes)))
        await self.push_frame(out)

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMTextFrame) and direction == FrameDirection.DOWNSTREAM:
            self._buf += frame.text
            cut = self._ready()
            if cut:
                text, self._buf = self._buf[:cut], self._buf[cut:]
                await self._release(text)
            return
        if isinstance(frame, (LLMFullResponseEndFrame, EndFrame)):
            text, self._buf = self._buf, ""
            await self._release(text)
            if self._turn:
                self.session.note_agent_turn(self._turn)
                self._turn = ""
        await self.push_frame(frame, direction)


def phi_tts_router(unmask: PHIUnmaskProcessor, tts_by_engine: dict[str, FrameProcessor]) -> ParallelPipeline:
    """One branch per TTS engine. Each LLMTextFrame reaches only the engine the guard chose."""

    def make_filter(name: str):
        async def keep(frame: Frame) -> bool:
            if isinstance(frame, LLMTextFrame):
                return unmask.routes.get(frame.id, unmask.tts_engine) == name
            return True
        return keep

    branches = [[FunctionFilter(make_filter(n)), tts] for n, tts in tts_by_engine.items()]
    return ParallelPipeline(*branches)


def guard_tool(guard: PHIGuard, session_id: str, tool: str,
               handler: Callable[[Any], Awaitable[None]]) -> Callable[[Any], Awaitable[None]]:
    """Wrap a Pipecat function handler: tokens -> real values only for labels the tool may get,
    and the tool's result is masked before it returns to the LLM."""

    async def wrapped(params):
        s = guard.session(session_id)
        try:
            args = s.tool_args(tool, dict(params.arguments))
        except PHIBlocked as e:
            await params.result_callback({"error": "blocked by PHIZero policy", "labels": sorted(set(e.labels))})
            return
        original = params.result_callback

        async def result_callback(result, *a, **kw):
            await original(s.tool_result(tool, result), *a, **kw)

        await handler(dataclasses.replace(params, arguments=args, result_callback=result_callback))

    return wrapped
