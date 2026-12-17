"""Phone-style test of the Pipecat clinic bot: a fake Twilio caller on a WebSocket, a local model in Ollama.

    caller (Piper voice -> 8 kHz mu-law, Twilio Media Streams JSON, real time, over ws://127.0.0.1)
      -> Pipecat WebsocketServerTransport + TwilioFrameSerializer -> Silero VAD -> Whisper (local)
      -> PHIZero mask -> Ollama (local model, OpenAI API on 127.0.0.1:11434) -> PHIZero unmask
      -> TTS router: clean sentences to the "cloud" TTS stand-in, sentences with PHI to local Kokoro
      -> TwilioFrameSerializer -> mu-law media frames back to the caller

    python phone_test.py --models DIR --kokoro DIR --out DIR [--patients 3] [--off]

Checked, for 3 fake patients x (booking, intake) = 18 details: what the model received, what the cloud TTS
received, the logs (Pipecat's loguru output at DEBUG, through PHIZero's scrub) and the traces (Pipecat's
OpenTelemetry spans, through PHIScrubSpanProcessor). Every outbound connect is recorded with an audit hook;
anything not on 127.0.0.1 fails the test. With --off, PHIZero is not used anywhere (shows the scan sees leaks).
Fake patients only. $0: everything runs on this machine.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import os
import sys
import time
import wave
from pathlib import Path

CONNECTS: list[tuple[str, int]] = []


def _audit(event, args):
    if event == "socket.connect" and isinstance(args[1], tuple) and len(args[1]) >= 2:
        CONNECTS.append((str(args[1][0]), int(args[1][1])))


sys.addaudithook(_audit)
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np  # noqa: E402
import websockets  # noqa: E402
from bot import Record, TurnEnd, TurnToContext  # noqa: E402
from loguru import logger  # noqa: E402
from opentelemetry import trace  # noqa: E402
from opentelemetry.sdk.trace import TracerProvider  # noqa: E402
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult  # noqa: E402
from pipecat.audio.vad.silero import SileroVADAnalyzer  # noqa: E402
from pipecat.frames.frames import EndFrame, Frame, LLMTextFrame, TTSAudioRawFrame  # noqa: E402
from pipecat.pipeline.pipeline import Pipeline  # noqa: E402
from pipecat.pipeline.worker import PipelineParams, PipelineWorker  # noqa: E402
from pipecat.processors.aggregators.llm_context import LLMContext  # noqa: E402
from pipecat.processors.audio.vad_processor import VADProcessor  # noqa: E402
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor  # noqa: E402
from pipecat.serializers.twilio import TwilioFrameSerializer  # noqa: E402
from pipecat.services.openai.llm import OpenAILLMService  # noqa: E402
from pipecat.services.whisper.stt import WhisperSTTService  # noqa: E402
from pipecat.transports.websocket.server import WebsocketServerParams, WebsocketServerTransport  # noqa: E402
from pipecat.workers.runner import WorkerRunner  # noqa: E402
from piper import PiperVoice  # noqa: E402

from phizero import PHIGuard, load_policy  # noqa: E402
from phizero.adapters.pipecat import PHIMaskProcessor, PHIUnmaskProcessor, phi_tts_router  # noqa: E402
from phizero.evals import fake_patients  # noqa: E402
from phizero.kokoro import KokoroVoice  # noqa: E402
from phizero.leakscan import scan_text_detail  # noqa: E402
from phizero.logs import PHIScrubSpanProcessor, scrub_loguru  # noqa: E402

HERE = Path(__file__).resolve().parent
OLLAMA = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")
MODEL = os.environ.get("OLLAMA_MODEL", "phizero-qwen3-4b")
KINDS = ("booking", "intake")

SYSTEM = """You are the phone agent of Riverside Family Clinic. Reply in one or two short sentences.
Caller details appear as placeholders such as [NAME_1], [DOB_1] or [PHONE_1]. Never ask what a placeholder means.
You may repeat a placeholder exactly as written. Never make up names, dates, numbers or addresses.
Ask exactly these questions, one per reply, in this order, then thank the caller and say goodbye:
{questions}"""


class KokoroTTS(FrameProcessor):
    """Local Kokoro as a Pipecat TTS: the first piece of each sentence is played while the rest renders."""

    def __init__(self, voice: KokoroVoice, first_audio: list[float]):
        super().__init__()
        self.voice, self.first_audio = voice, first_audio

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMTextFrame) and frame.text.strip():
            t0 = time.perf_counter()
            it = self.voice.stream(frame.text)
            first = True
            while (audio := await asyncio.to_thread(next, it, None)) is not None:
                if first:
                    self.first_audio.append(round(time.perf_counter() - t0, 3))
                    first = False
                pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
                await self.push_frame(TTSAudioRawFrame(audio=pcm, sample_rate=self.voice.sample_rate, num_channels=1))
            return
        await self.push_frame(frame, direction)


class CloudTTSStandIn(FrameProcessor):
    """Stands in for a hosted TTS. Speaks nothing; the Record before it keeps what it was sent."""

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if not isinstance(frame, LLMTextFrame):
            await self.push_frame(frame, direction)


class JsonlSpans(SpanExporter):
    """Writes every exported span (after PHIZero's scrub, when on) as one JSON line."""

    def __init__(self, path: Path):
        self.path = path

    def export(self, spans):
        with self.path.open("a", encoding="utf-8") as f:
            for s in spans:
                f.write(s.to_json(indent=None) + "\n")
        return SpanExportResult.SUCCESS

    def shutdown(self):
        pass


def mulaw_frames(voice: PiperVoice, text: str) -> list[bytes]:
    """The caller's line as a phone line carries it: Piper -> 8 kHz -> G.711 mu-law, 20 ms frames."""
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        voice.synthesize_wav(text, w)
    with wave.open(io.BytesIO(b.getvalue())) as r:
        rate, x = r.getframerate(), np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).astype(np.float32)
    n = int(len(x) * 8000 / rate)
    y = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.int16)
    mu = _mulaw(y)
    return [mu[i:i + 160] for i in range(0, len(mu), 160)]


def _mulaw(pcm: np.ndarray) -> bytes:
    s = pcm.astype(np.int32)
    sign = np.where(s < 0, 0x80, 0)
    s = np.minimum(np.abs(s), 32635) + 0x84
    exp = np.clip(np.floor(np.log2(s)).astype(np.int32) - 7, 0, 7)
    mant = (s >> (exp + 3)) & 0x0F
    return (~(sign | (exp << 4) | mant) & 0xFF).astype(np.uint8).tobytes()


SILENCE = b"\xff" * 160  # 20 ms of mu-law silence


async def run_call(guard, call_id, patient, kind, piper, kokoro, models, out, port, guarded, first_audio):
    script = patient.script(kind)
    questions = "\n".join(f"{i}) {q}" for i, (q, _) in enumerate(script[1:], 1))
    context = LLMContext(messages=[{"role": "system", "content": SYSTEM.format(questions=questions)},
                                   {"role": "assistant", "content": script[0][0]}])
    stream_sid = "MZ" + call_id
    transport = WebsocketServerTransport(
        params=WebsocketServerParams(
            serializer=TwilioFrameSerializer(stream_sid, params=TwilioFrameSerializer.InputParams(auto_hang_up=False)),
            audio_in_enabled=True, audio_out_enabled=True, add_wav_header=False),
        host="127.0.0.1", port=port)
    stt = WhisperSTTService(settings=WhisperSTTService.Settings(model=str(models / "whisper-base.en")), device="cpu",
                            compute_type="int8")
    llm = OpenAILLMService(api_key="local-no-key", base_url=OLLAMA,
                           settings=OpenAILLMService.Settings(model=MODEL, temperature=0.2, max_tokens=80, seed=7))
    end = TurnEnd(guard, call_id, context, guarded)
    cloud_tts = Pipeline([Record(out / "cloudtts-received.jsonl", "tts"), CloudTTSStandIn()])
    local_tts = Pipeline([Record(out / "localtts-received.jsonl", "tts"), KokoroTTS(kokoro, first_audio)])
    if guarded:
        guard.session(call_id).note_agent_turn(script[0][0])
        guard.session(call_id).remember("PHONE", patient.phone)  # the caller's number from the Twilio webhook (From)
        unmask = PHIUnmaskProcessor(guard, call_id, tts_engine="cloud-tts")
        local_name = guard.policy.local_tts
        middle = [PHIMaskProcessor(guard, call_id, llm_engine="cloud-llm"), Record(out / "llm-received.jsonl", "llm"), llm,
                  unmask, phi_tts_router(unmask, {"cloud-tts": cloud_tts, local_name: local_tts})]
    else:
        middle = [Record(out / "llm-received.jsonl", "llm"), llm, cloud_tts]
    pipeline = Pipeline([transport.input(), VADProcessor(vad_analyzer=SileroVADAnalyzer()), stt, TurnToContext(context),
                         *middle, transport.output(), end])
    worker = PipelineWorker(pipeline, params=PipelineParams(audio_in_sample_rate=16000, audio_out_sample_rate=24000),
                            enable_tracing=True, conversation_id=call_id, cancel_on_idle_timeout=False)

    @transport.event_handler("on_client_disconnected")
    async def _gone(t, client):
        await worker.queue_frame(EndFrame())

    got: list[dict] = []
    turns = []

    async def caller():
        await asyncio.sleep(1.0)
        async with websockets.connect(f"ws://127.0.0.1:{port}") as ws:
            async def listen():
                async for m in ws:
                    got.append(json.loads(m))
            lt = asyncio.create_task(listen())
            await ws.send(json.dumps({"event": "connected", "protocol": "Call", "version": "1.0.0"}))
            await ws.send(json.dumps({"event": "start", "sequenceNumber": "1", "streamSid": stream_sid, "start": {
                "streamSid": stream_sid, "callSid": "CA" + call_id, "tracks": ["inbound"],
                "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000, "channels": 1}}}))

            async def frame(payload: bytes):
                await ws.send(json.dumps({"event": "media", "streamSid": stream_sid,
                                          "media": {"track": "inbound", "payload": base64.b64encode(payload).decode()}}))
                await asyncio.sleep(0.02)  # real time, as a phone line

            for _, line in script:
                end.done.clear()
                t0 = time.time()
                for f in mulaw_frames(piper, line):
                    await frame(f)
                deadline = time.time() + 300
                while not end.done.is_set() and time.time() < deadline:
                    await frame(SILENCE)  # the line stays open while the bot thinks
                turns.append({"replied": end.done.is_set(), "seconds": round(time.time() - t0, 1)})
                for _ in range(25):
                    await frame(SILENCE)
            await ws.send(json.dumps({"event": "stop", "streamSid": stream_sid}))
            await asyncio.sleep(0.5)
            lt.cancel()

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    await asyncio.gather(runner.run(), caller())
    media = [m for m in got if m.get("event") == "media"]
    return {"call": call_id, "kind": kind, "turns": turns, "media_frames_back": len(media),
            "media_ok": all(m.get("streamSid") == stream_sid and m["media"]["payload"] for m in media)}


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8") if p.exists() else ""


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", type=Path, required=True, help="whisper-base.en and the Piper caller voice")
    ap.add_argument("--kokoro", type=Path, required=True, help="Kokoro model folder (docs/local-tts.md)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--patients", type=int, default=3)
    ap.add_argument("--off", action="store_true", help="PHIZero off (shows the scan is not blind)")
    ap.add_argument("--port", type=int, default=8771)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    for f in a.out.glob("*.jsonl"):
        f.unlink()
    (a.out / "logs.txt").unlink(missing_ok=True)
    guard = PHIGuard(load_policy(str(HERE.parent / "policy.yaml")))
    patients = fake_patients(a.patients)
    guarded = not a.off

    # logs: everything Pipecat logs (DEBUG holds transcripts and LLM context) goes to logs.txt
    logger.remove()
    logger.add(str(a.out / "logs.txt"), level="DEBUG", enqueue=False)
    if guarded:
        scrub_loguru(guard)
    # traces: Pipecat's OpenTelemetry spans
    tp = TracerProvider()
    exporter = SimpleSpanProcessor(JsonlSpans(a.out / "traces.jsonl"))
    tp.add_span_processor(PHIScrubSpanProcessor(exporter, guard) if guarded else exporter)
    trace.set_tracer_provider(tp)

    if guarded:
        guard.watch("NAME", [p.name for p in patients])  # today's appointment list (fake)
    piper = PiperVoice.load(str(a.models / "en_US-lessac-medium.onnx"))
    t = time.perf_counter()
    kokoro = KokoroVoice.load(a.kokoro)
    kokoro_load = round(time.perf_counter() - t, 2)
    first_audio: list[float] = []
    calls = []
    port = a.port
    for i, p in enumerate(patients):
        for kind in KINDS:
            calls.append(await run_call(guard, f"{kind}-p{i}", p, kind, piper, kokoro, a.models, a.out, port, guarded, first_audio))
            port += 1
            print(json.dumps(calls[-1]), flush=True)
    tp.force_flush()
    secrets = [s for p in patients for s in p.secrets()]
    hops = {"llm": "llm-received.jsonl", "cloud_tts": "cloudtts-received.jsonl", "logs": "logs.txt", "traces": "traces.jsonl",
            "local_tts": "localtts-received.jsonl"}
    found = {h: scan_text_detail(read(a.out / f), secrets) for h, f in hops.items()}
    outside = [c for c in CONNECTS if not c[0].startswith("127.") and c[0] not in ("::1", "localhost")]
    replied = sum(t["replied"] for c in calls for t in c["turns"])
    total = sum(len(c["turns"]) for c in calls)
    summary = {
        "label": "PC CPU", "mode": "guarded" if guarded else "off", "llm": f"Ollama {MODEL} at {OLLAMA}",
        "stt": "Whisper base.en (faster-whisper, int8, CPU)", "local_tts": "Kokoro-82M ONNX (phizero.kokoro)",
        "transport": "Pipecat WebsocketServerTransport + TwilioFrameSerializer (8 kHz mu-law), ws://127.0.0.1",
        "patients": len(patients), "phi_values": len(secrets),
        **{f"phi_to_{h}": len(v) for h, v in found.items()},
        "leaked_values": {h: sorted(secrets[i].value for i in v) for h, v in found.items() if h != "local_tts"},
        "turns_answered": f"{replied} of {total}", "calls": calls,
        "kokoro_load_and_warm_s": kokoro_load, "kokoro_first_audio_s": first_audio,
        "kokoro_first_audio_median_s": sorted(first_audio)[len(first_audio) // 2] if first_audio else None,
        "outbound_connects": len(CONNECTS), "outbound_off_this_machine": outside,
        "log_bytes": len(read(a.out / "logs.txt")), "trace_spans": len(read(a.out / "traces.jsonl").splitlines()),
        "ledger_totals": guard.ledger.totals(),
    }
    (a.out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "calls"}, indent=1))
    if a.off:
        ok = summary["phi_to_llm"] > 0
    else:
        ok = all(summary[f"phi_to_{h}"] == 0 for h in ("llm", "cloud_tts", "logs", "traces")) and not outside \
            and replied == total and summary["trace_spans"] > 0 and summary["log_bytes"] > 0
    print("PHONE TEST:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
