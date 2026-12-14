"""LiveKit Agents worker for the local audio test. Everything is local, on a Docker --internal network:

  caller (LiveKit rtc client) --WebRTC--> local LiveKit server (--dev) --WebRTC--> this worker
  this worker: Silero VAD + local Whisper STT -> PHIZeroAgent -> LLM proxy (logs) -> llama.cpp model
               -> PHIZero TTS routing -> cloud-TTS stub (clean sentences) | local Piper (PHI sentences)

record=False, and the PHIZero recording check runs at start. Fake data only.
"""
import netguard  # noqa: F401  (first: records every outbound attempt)
import io
import json
import logging
import os
import sys
import time
import wave

import aiohttp
import numpy as np
from faster_whisper import WhisperModel
from livekit import rtc
from livekit.agents import AgentServer, AgentSession, APIConnectOptions, JobContext, JobExecutorType, cli, llm, stt, tts
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS
from livekit.plugins import silero
from piper import PiperVoice

sys.path.insert(0, "/app")
from prompt import SYSTEM  # noqa: E402  (same prompt as the Pipecat demo)
from common import client_ctx  # noqa: E402

from phizero import PHIGuard, load_policy  # noqa: E402
from phizero.adapters.livekit import PHIZeroAgent  # noqa: E402
from phizero.evals import fake_patients  # noqa: E402
from phizero.logs import PHIScrubFilter, install_log_filter  # noqa: E402

UNSURE = 0.5
policy = load_policy("/app/policy.yaml")
guard = PHIGuard(policy)
guard.watch("NAME", [p.name for p in fake_patients(int(os.environ.get("PATIENTS", "1")))])
whisper = WhisperModel("/models/whisper-base.en", device="cpu", compute_type="int8")
piper = PiperVoice.load("/models/en_US-lessac-medium.onnx")
LLM_URL = policy.engine("cloud-llm").endpoint
TTS_URL = policy.engine("cloud-tts").endpoint
SR = 22050

handler = logging.FileHandler("/out/lk-agent.log")
log = logging.getLogger("lk-demo")
log.addHandler(handler)
log.setLevel(logging.INFO)
handler.addFilter(PHIScrubFilter(guard))
STATS = {"stt_turns": 0, "tts": {"cloud-tts": 0, "local-piper": 0}}


def _pcm(wav: bytes) -> bytes:
    with wave.open(io.BytesIO(wav)) as w:
        assert w.getframerate() == SR and w.getnchannels() == 1
        return w.readframes(w.getnframes())


class WhisperSTT(stt.STT):
    """Local faster-whisper (phi_allowed in the policy). Non-streaming; VAD cuts the turns."""

    def __init__(self, session_id: str):
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))
        self.session_id = session_id

    async def _recognize_impl(self, buffer, *, language=None, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        frame = rtc.combine_audio_frames(buffer)
        x = np.frombuffer(frame.data, dtype=np.int16).astype(np.float32) / 32768.0
        if frame.num_channels > 1:
            x = x.reshape(-1, frame.num_channels).mean(axis=1)
        if frame.sample_rate != 16000:
            t = np.arange(0, len(x) * 16000 // frame.sample_rate) * (frame.sample_rate / 16000)
            x = np.interp(t, np.arange(len(x)), x).astype(np.float32)
        segs = list(whisper.transcribe(x, language="en", beam_size=1, word_timestamps=True)[0])
        text = " ".join(s.text.strip() for s in segs)
        guard.session(self.session_id).note_unsure(
            [w.word.strip() for s in segs for w in (s.words or []) if w.probability < UNSURE])
        STATS["stt_turns"] += 1
        return stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT,
                               alternatives=[stt.SpeechData(language="en", text=text)])


class _Chunked(tts.ChunkedStream):
    def __init__(self, *, tts_, input_text, conn_options, speak):
        super().__init__(tts=tts_, input_text=input_text, conn_options=conn_options)
        self._speak = speak

    async def _run(self, output_emitter):
        output_emitter.initialize(request_id="r", sample_rate=SR, num_channels=1, mime_type="audio/pcm")
        output_emitter.push(await self._speak(self.input_text))


class PiperTTS(tts.TTS):
    """Local Piper (phi_allowed): speaks sentences that carry PHI."""

    def __init__(self):
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=SR, num_channels=1)

    async def speak(self, text: str) -> bytes:
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            piper.synthesize_wav(text, w)
        STATS["tts"]["local-piper"] += 1
        return _pcm(b.getvalue())

    def synthesize(self, text, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS):
        return _Chunked(tts_=self, input_text=text, conn_options=conn_options, speak=self.speak)


class CloudTTS(PiperTTS):
    """The cloud-TTS stub over TLS (not allowed PHI; it logs what it gets)."""

    def __init__(self, http):
        super().__init__()
        self.http = http

    async def speak(self, text: str) -> bytes:
        async with self.http.post(TTS_URL, json={"text": text}) as r:
            wav = await r.read()
        STATS["tts"]["cloud-tts"] += 1
        return _pcm(wav)


class ProxyLLM(llm.LLM):
    """Sends the (masked) chat to the LLM proxy over TLS, which logs it and asks the local model."""

    def __init__(self, http):
        super().__init__()
        self.http = http

    def chat(self, *, chat_ctx, tools=None, conn_options=DEFAULT_API_CONNECT_OPTIONS, **kw):
        return _ProxyStream(self, chat_ctx=chat_ctx, tools=tools or [], conn_options=conn_options)


class _ProxyStream(llm.LLMStream):
    async def _run(self):
        msgs = []
        for it in self._chat_ctx.items:
            if isinstance(it, llm.ChatMessage) and it.text_content:
                role = "system" if it.role in ("system", "developer") else it.role
                msgs.append({"role": role, "content": it.text_content})
        async with self._llm.http.post(LLM_URL, json={"messages": msgs}) as r:
            text = (await r.json())["text"]
        for i in range(0, len(text), 7):  # 7-char chunks split tokens like "[NAM" "E_1]"
            self._event_ch.send_nowait(llm.ChatChunk(id="c", delta=llm.ChoiceDelta(role="assistant", content=text[i:i + 7])))


# one process, jobs in threads: the models above load once (no idle worker processes on 8 CPUs)
server = AgentServer(job_executor_type=JobExecutorType.THREAD, num_idle_processes=0)


@server.rtc_session()
async def entry(ctx: JobContext):
    install_log_filter(guard)  # LiveKit's own stdout handler (set up by cli), incl. its lk.pii.* extras
    await ctx.connect()
    call = ctx.room.name
    http = aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=client_ctx()))
    cloud, local = CloudTTS(http), PiperTTS()
    agent = PHIZeroAgent(guard=guard, session_id=call, llm_engine="cloud-llm", stt_engine="local-whisper",
                         tts_engine="cloud-tts", tts_by_engine={"cloud-tts": cloud, "local-piper": local},
                         instructions=SYSTEM)
    session = AgentSession(stt=stt.StreamAdapter(stt=WhisperSTT(call), vad=silero.VAD.load()),
                           llm=ProxyLLM(http), tts=cloud)

    @session.on("conversation_item_added")
    def _item(ev):
        if isinstance(ev.item, llm.ChatMessage):  # skip agent handoffs
            log.info("call %s %s: %s", call, ev.item.role, ev.item.text_content)

    async def _done(*_):
        guard.ledger.write_jsonl(f"/out/lk-events-{call}.jsonl")
        json.dump({"stats": STATS, "routes": agent.phz_routes, "net": netguard.summary(), "t": time.time()},
                  open(f"/out/lk-agent-{call}.json", "w"), indent=1)
        await http.close()

    ctx.add_shutdown_callback(_done)
    await session.start(agent=agent, room=ctx.room, record=False)


if __name__ == "__main__":
    cli.run_app(server)
