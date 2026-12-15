"""Smoke test for the Pipecat clinic bot: fake callers speak (Piper), the bot hears them (Whisper),
and a leak scan checks what reached the LLM and the "cloud" TTS. Exit code 0 = pass.

    python smoke.py --models DIR --out DIR [--patients 1] [--off]

LLM_BASE_URL set: the real local model; unset: the stub. Every outbound connect is recorded with a
Python audit hook; any connect to a host other than LLM_BASE_URL's host fails the test.
Fake patients only.
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import socket
import sys
import time
import wave
from pathlib import Path
from urllib.parse import urlparse

CONNECTS: list[tuple[str, int]] = []


def _audit(event, args):
    if event == "socket.connect" and isinstance(args[1], tuple) and len(args[1]) >= 2:
        CONNECTS.append((str(args[1][0]), int(args[1][1])))


sys.addaudithook(_audit)

import numpy as np  # noqa: E402
from bot import build, make_services  # noqa: E402
from pipecat.frames.frames import EndFrame, InputAudioRawFrame, VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame  # noqa: E402
from pipecat.pipeline.worker import PipelineParams, PipelineWorker  # noqa: E402
from pipecat.workers.runner import WorkerRunner  # noqa: E402
from piper import PiperVoice  # noqa: E402

from phizero import PHIGuard, load_policy  # noqa: E402
from phizero.evals import _spoken_digits, fake_patients  # noqa: E402
from phizero.leakscan import scan_text_detail  # noqa: E402

HERE = Path(__file__).resolve().parent


def booking(p) -> list[str]:
    """The caller's side of a booking call, said the way callers say it (as demo/app/caller.py)."""
    phone = _spoken_digits(p.phone[:6]) + ", " + _spoken_digits(p.phone[6:], 4)
    return ["Hi, I would like to book an appointment.", f"My name is {p.name}.", f"It's {p.dob_spoken}.",
            _spoken_digits(p.mrn) + ".", phone + "."]


def speak16k(voice: PiperVoice, text: str) -> bytes:
    """Piper -> 16 kHz mono 16-bit PCM (what a phone transport hands the STT)."""
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        voice.synthesize_wav(text, w)
    with wave.open(io.BytesIO(b.getvalue())) as r:
        rate, x = r.getframerate(), np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).astype(np.float32)
    n = int(len(x) * 16000 / rate)
    y = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    pad = np.zeros(3200, dtype=np.float32)  # 0.2 s of silence on each side
    return np.concatenate([pad, y, pad]).astype(np.int16).tobytes()


async def run_call(guard, call_id, lines, voice, models, out, guarded):
    stt, llm, local_tts = make_services(models)
    pipeline, context, end = build(guard, call_id, out, stt=stt, llm=llm, local_tts=local_tts, guarded=guarded)
    worker = PipelineWorker(pipeline, params=PipelineParams(audio_in_sample_rate=16000), cancel_on_idle_timeout=False)
    started = asyncio.Event()

    @worker.event_handler("on_pipeline_started")
    async def _started(w, f):
        started.set()

    turns = []

    async def caller():
        await asyncio.wait_for(started.wait(), 30)
        for line in lines:
            pcm = speak16k(voice, line)
            end.done.clear()
            t0 = time.time()
            await worker.queue_frame(VADUserStartedSpeakingFrame())
            for i in range(0, len(pcm), 640):  # 20 ms frames
                await worker.queue_frame(InputAudioRawFrame(audio=pcm[i:i + 640], sample_rate=16000, num_channels=1))
            await worker.queue_frame(VADUserStoppedSpeakingFrame())
            try:
                await asyncio.wait_for(end.done.wait(), 240)  # a CPU model can be slow
                ok = True
            except TimeoutError:
                ok = False  # the guard dropped the LLM call (fail closed), or the model hung
            turns.append({"replied": ok, "seconds": round(time.time() - t0, 1)})
        await worker.queue_frame(EndFrame())

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    await asyncio.gather(runner.run(), caller())
    return turns, end.audio_bytes, context.get_messages()


def wait_for_model(base: str, tries: int = 150):
    """llama.cpp answers /health with 200 once the model is loaded."""
    import urllib.request
    url = base.rsplit("/v1", 1)[0] + "/health"
    for _ in range(tries):
        try:
            if urllib.request.urlopen(url, timeout=2).status == 200:
                return
        except OSError:
            pass
        time.sleep(2)
    raise TimeoutError(f"model server not ready: {url}")


def read_jsonl(p: Path) -> str:
    return p.read_text(encoding="utf-8") if p.exists() else ""


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--patients", type=int, default=1)
    ap.add_argument("--off", action="store_true", help="PHIZero off (shows the scan is not blind)")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    for f in a.out.glob("*.jsonl"):
        f.unlink()
    if os.environ.get("LLM_BASE_URL"):
        wait_for_model(os.environ["LLM_BASE_URL"])
    guard = PHIGuard(load_policy(str(HERE.parent / "policy.yaml")))
    patients = fake_patients(a.patients)
    if not a.off:
        guard.watch("NAME", [p.name for p in patients])  # today's appointment list (fake)
    voice = PiperVoice.load(str(a.models / "en_US-lessac-medium.onnx"))
    calls = []
    for i, p in enumerate(patients):
        turns, audio, msgs = await run_call(guard, f"booking-p{i}", booking(p), voice, a.models, a.out, not a.off)
        calls.append({"call": f"booking-p{i}", "turns": turns, "reply_audio_bytes": audio,
                      "agent_replies": sum(1 for m in msgs if m["role"] == "assistant")})
    secrets = [s for p in patients for s in p.secrets()]
    llm_host = urlparse(os.environ.get("LLM_BASE_URL", "")).hostname
    allowed = {llm_host} if llm_host else set()
    allowed_ips = {socket.gethostbyname(h) for h in allowed}
    outside = [c for c in CONNECTS if c[0] not in allowed_ips and c[0] not in allowed and not c[0].startswith("127.")]
    found = {name: scan_text_detail(read_jsonl(a.out / f), secrets) for name, f in
             [("llm", "llm-received.jsonl"), ("cloud_tts", "cloudtts-received.jsonl"), ("local_tts", "localtts-received.jsonl")]}
    summary = {
        "mode": "off" if a.off else "guarded", "llm": "local model at " + os.environ["LLM_BASE_URL"] if llm_host else "stub",
        "patients": len(patients), "phi_values": len(secrets), "calls": calls,
        "phi_to_llm": len(found["llm"]), "phi_to_cloud_tts": len(found["cloud_tts"]),
        "phi_to_local_tts": len(found["local_tts"]),
        "outbound_connects": len(CONNECTS), "outbound_outside_llm": len(outside),
        "ledger_totals": guard.ledger.totals(),
    }
    (a.out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "calls"}, indent=1))
    replied = sum(t["replied"] for c in calls for t in c["turns"])
    total = sum(len(c["turns"]) for c in calls)
    print(f"turns answered: {replied} of {total}")
    if a.off:
        ok = summary["phi_to_llm"] > 0  # the scan must see the leak when the guard is off
    else:
        ok = summary["phi_to_llm"] == 0 and summary["phi_to_cloud_tts"] == 0 and not outside and replied == total
    print("SMOKE:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
