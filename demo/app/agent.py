"""Voice agent: local Whisper STT -> Pipecat pipeline [PHIZero mask -> cloud LLM stub ->
PHIZero unmask -> TTS router (cloud TTS stub | local Piper)] -> audio back.

PHIZERO=off runs the same pipeline without the guard (the control run).
POST /turn  (body: caller WAV; headers X-Call-Id)  -> reply WAV
POST /end   -> writes the counts-only ledger and network summary to /out
"""
import netguard  # noqa: F401  (first: records every outbound attempt)
import asyncio
import io
import json
import logging
import os
import time
import urllib.request
import wave

import aiohttp
from aiohttp import web
from faster_whisper import WhisperModel
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
from piper import PiperVoice
from pipecat.frames.frames import EndFrame, LLMContextFrame, LLMFullResponseEndFrame, LLMFullResponseStartFrame, LLMTextFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.workers.runner import WorkerRunner

from audio16 import load16k
from common import client_ctx, server_ctx
from phizero import PHIGuard, load_policy
from phizero.adapters.pipecat import PHIMaskProcessor, PHIUnmaskProcessor, phi_tts_router
from phizero.crypto import key_from_env
from phizero.evals import fake_patients
from phizero.logs import PHIScrubFilter, PHIScrubSpanProcessor, scrub_loguru
from phizero.transcripts import TranscriptStore

ON = os.environ.get("PHIZERO", "on") == "on"
UNSURE = float(os.environ.get("UNSURE_BELOW", "0.5"))  # Whisper word probability under this = unsure
policy = load_policy("/app/policy.yaml")
guard = PHIGuard(policy)
if ON and os.environ.get("WATCH_LIST", "on") == "on":
    # today's appointment list (the clinic's own schedule; fake patients only)
    guard.watch("NAME", [p.name for p in fake_patients(int(os.environ.get("PATIENTS", "3")))])
SYSTEM = """You are the phone agent of Riverside Family Clinic. Reply in one or two short sentences.
Caller details appear as placeholders such as [NAME_1], [DOB_1] or [PHONE_1]. Never ask what a placeholder means. You may repeat a placeholder exactly as written. Never make up names, dates, numbers or addresses.
Once the caller has given their name, start your next reply with "Thank you" and their name placeholder, for example "Thank you [NAME_1]."
Pick one flow from the caller's first message. Ask one question per reply, in this order:
- Booking an appointment: 1) "Can I have your full name?" 2) "Can you confirm your date of birth?" 3) "And your medical record number, please?" 4) "What is the best number to call you back on?" 5) say "You are booked for Tuesday at ten AM." and say goodbye.
- Medicine refill: 1) "Can I have your full name?" 2) "What is your date of birth?" 3) say "The refill request is sent to your pharmacy." and say goodbye.
- New patient: 1) "What is your full name?" 2) "What is your home address?" 3) "And what is your insurance member ID?" 4) say "Thank you, your intake is complete." and say goodbye.
- Lab or test results: say you cannot share results by phone and that you will transfer them to a nurse."""
stt = WhisperModel("/models/whisper-base.en", device="cpu", compute_type="int8")
piper = PiperVoice.load("/models/en_US-lessac-medium.onnx")
LLM_URL = policy.engine("cloud-llm").endpoint
TTS_URL = policy.engine("cloud-tts").endpoint

# Logs: the agent logs what it heard (a common debugging habit, see livekit/agents#8916).
handler = logging.FileHandler("/out/agent.log")
if ON:
    handler.addFilter(PHIScrubFilter(guard))
    scrub_loguru(guard)
log = logging.getLogger("agent")
log.addHandler(handler)
log.setLevel(logging.INFO)

# Traces: spans carry the transcript as an attribute (what many LLM tracers do).
trace_file = open("/out/traces.jsonl", "a", encoding="utf-8")
exporter = ConsoleSpanExporter(out=trace_file, formatter=lambda s: s.to_json(indent=None) + "\n")
tp = TracerProvider()
tp.add_span_processor(PHIScrubSpanProcessor(SimpleSpanProcessor(exporter), guard) if ON else SimpleSpanProcessor(exporter))
tracer = tp.get_tracer("phizero-demo")

store = TranscriptStore("/vault/transcripts", key_from_env(policy.transcripts.key_env),
                        policy.transcripts.retention_days) if ON else None
contexts: dict[str, LLMContext] = {}
http: aiohttp.ClientSession | None = None
TTS_COUNTS = {"cloud-tts": 0, "local-piper": 0}


class CloudLLM(FrameProcessor):
    """Sends the context to the LLM stub over TLS; streams the reply back in small chunks."""

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            async with http.post(LLM_URL, json={"messages": frame.context.get_messages()}) as r:
                text = (await r.json())["text"]
            await self.push_frame(LLMFullResponseStartFrame())
            for i in range(0, len(text), 7):  # 7-char chunks split tokens like "[PHO" "NE_1]"
                await self.push_frame(LLMTextFrame(text[i:i + 7]))
            await self.push_frame(LLMFullResponseEndFrame())
            return
        await self.push_frame(frame, direction)


class TTS(FrameProcessor):
    """TTS stand-in. Like Pipecat's TTS services it speaks whole sentences, not stream chunks."""

    def __init__(self, engine: str, out: list):
        super().__init__()
        self.engine, self.out = engine, out
        self.buf, self.first_id = "", None

    async def speak(self):
        text, fid, self.buf, self.first_id = self.buf.strip(), self.first_id, "", None
        if not text:
            return
        if self.engine == "local-piper":
            b = io.BytesIO()
            with wave.open(b, "wb") as w:
                piper.synthesize_wav(text, w)
            wav = b.getvalue()
        else:
            async with http.post(TTS_URL, json={"text": text}) as r:
                wav = await r.read()
        TTS_COUNTS[self.engine] += 1
        self.out.append((fid, text, wav))

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMTextFrame):
            self.first_id = self.first_id or frame.id
            self.buf += frame.text
            if self.buf.rstrip().endswith((".", "?", "!")):
                await self.speak()
        elif isinstance(frame, (LLMFullResponseEndFrame, EndFrame)):
            await self.speak()
        await self.push_frame(frame, direction)


async def run_turn(call: str, ctx: LLMContext) -> tuple[list, str]:
    out: list = []
    cloud, local = TTS("cloud-tts", out), TTS("local-piper", out)
    if ON:
        unmask = PHIUnmaskProcessor(guard, call, tts_engine="cloud-tts")
        procs = [PHIMaskProcessor(guard, call, llm_engine="cloud-llm"), CloudLLM(), unmask,
                 phi_tts_router(unmask, {"cloud-tts": cloud, "local-piper": local})]
    else:
        procs = [CloudLLM(), cloud]
    worker = PipelineWorker(Pipeline(procs), cancel_on_idle_timeout=False, params=PipelineParams())
    started = asyncio.Event()

    @worker.event_handler("on_pipeline_started")
    async def _s(w, f):
        started.set()

    async def feed():
        await asyncio.wait_for(started.wait(), 10)
        await worker.queue_frame(LLMContextFrame(ctx))
        await worker.queue_frame(EndFrame())

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    try:
        await asyncio.wait_for(asyncio.gather(runner.run(), feed()), 240)  # a CPU model can be slow
    except TimeoutError:
        log.error("call %s: pipeline turn timed out", call)
        await runner.cancel()
    out.sort(key=lambda x: x[0])
    said = guard.session(call).last_agent_turn if ON else " ".join(t for _, t, _ in out)
    return out, said or ""


def join_wavs(parts: list[bytes]) -> bytes:
    frames, params = [], None
    for p in parts:
        with wave.open(io.BytesIO(p)) as w:
            params = params or w.getparams()
            frames.append(w.readframes(w.getnframes()))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams(params)
        for f in frames:
            w.writeframes(f)
    return buf.getvalue()


async def turn(req: web.Request) -> web.Response:
    call = req.headers["X-Call-Id"]
    audio = await req.read()
    t0 = time.time()
    segs = await asyncio.to_thread(lambda: list(stt.transcribe(load16k(audio), language="en", beam_size=1,
                                                               word_timestamps=True)[0]))
    heard = " ".join(s.text.strip() for s in segs)
    unsure = [w.word.strip() for s in segs for w in (s.words or []) if w.probability < UNSURE]
    t1 = time.time()
    with tracer.start_as_current_span("turn") as span:
        span.set_attribute("stt.text", heard)
        session = guard.session(call)
        if ON:
            session.note_unsure(unsure)
        if store:
            store.append(session, "caller", heard)  # masks with the agent's question as context
        else:
            with open(f"/vault/plain-{call}.txt", "a", encoding="utf-8") as f:
                f.write(heard + "\n")
        log.info("call %s heard: %s", call, heard)  # after masking, so the vault knows this turn's values
        ctx = contexts.setdefault(call, LLMContext(messages=[{"role": "system", "content": SYSTEM}]))
        ctx.add_message({"role": "user", "content": heard})
        out, said = await run_turn(call, ctx)
        ctx.add_message({"role": "assistant", "content": said})
        spoken = " ".join(t for _, t, _ in out)
        span.set_attribute("tts.text", spoken)
        log.info("call %s said: %s", call, spoken)
        if store:
            store.append(session, "agent", spoken)
    t2 = time.time()
    if not out:  # the guard dropped the LLM call (raw PHI left): fail closed, ask again on local TTS
        log.warning("call %s: no reply (LLM call blocked by the guard); asking again", call)
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            piper.synthesize_wav("Sorry, could you say that again?", w)
        out = [(0, "", b.getvalue())]
    body = join_wavs([w for _, _, w in out])
    return web.Response(body=body, content_type="audio/wav",
                        headers={"X-Timing-Ms": f"{(t1-t0)*1000:.0f},{(t2-t1)*1000:.0f}",
                                 "X-TTS-Engines": ",".join(sorted({e for e in ("cloud-tts", "local-piper") if TTS_COUNTS[e]}))})


async def end(req: web.Request) -> web.Response:
    guard.ledger.write_jsonl("/out/events.jsonl")
    trace_file.flush()
    purged = store.purge() if store else 0
    json.dump({"agent_net": netguard.summary(), "tts_counts": TTS_COUNTS, "purged_transcripts": purged,
               "ledger_totals": guard.ledger.totals()}, open("/out/agent-summary.json", "w"), indent=1)
    return web.json_response({"ok": True})


def canary():
    """A misconfigured cloud fallback. It must fail on the internal network."""
    try:
        urllib.request.urlopen("https://api.openai.com/v1/models", timeout=3)
        res = "connected"
    except Exception as e:  # noqa: BLE001
        res = "blocked: " + type(e).__name__
    json.dump({"canary": "https://api.openai.com/v1/models", "result": res}, open("/out/agent-canary.json", "w"))


async def on_start(app):
    global http
    http = aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=client_ctx()))


if __name__ == "__main__":
    canary()
    app = web.Application(client_max_size=20 * 1024 * 1024)
    app.on_startup.append(on_start)
    app.router.add_post("/turn", turn)
    app.router.add_post("/end", end)
    open("/out/agent-ready", "w").write("1")
    web.run_app(app, host="0.0.0.0", port=8443, ssl_context=server_ctx("agent"), print=None)
