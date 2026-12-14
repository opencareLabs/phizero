"""Fake patient caller for the LiveKit local audio test. Joins a room on the local LiveKit server
as a WebRTC participant, speaks each turn with Piper, waits for the agent's spoken reply, and
afterwards hears the replies with local Whisper to check the expected words.

Writes /vault/secrets.json (fake values for the leak scan) and /out/lk-caller.json (counts)."""
import netguard  # noqa: F401
import asyncio
import io
import json
import os
import sys
import time
import wave

import numpy as np
from faster_whisper import WhisperModel
from livekit import api, rtc
from piper import PiperVoice

sys.path.insert(0, "/app")
from caller import scenarios  # noqa: E402  (same scripts as the Pipecat demo)

from phizero.evals import fake_patients  # noqa: E402

URL = os.environ.get("LIVEKIT_URL", "ws://livekit:7880")
KEY, SECRET = os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"]
SR = 22050
voice = PiperVoice.load("/models/en_US-lessac-medium.onnx")


def speak(text: str) -> np.ndarray:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        voice.synthesize_wav(text, w)
    with wave.open(io.BytesIO(b.getvalue())) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


class Ear:
    """Collects the agent's audio and tells when a reply has ended (speech, then quiet)."""

    def __init__(self):
        self.frames: list[np.ndarray] = []
        self.last_loud = 0.0
        self.got_speech = False

    async def run(self, track: rtc.Track):
        async for ev in rtc.AudioStream(track, sample_rate=16000, num_channels=1):
            x = np.frombuffer(ev.frame.data, dtype=np.int16)
            self.frames.append(x)
            if np.sqrt(np.mean((x.astype(np.float32) / 32768) ** 2)) > 0.01:
                self.last_loud, self.got_speech = time.time(), True

    def take(self) -> np.ndarray:
        out = np.concatenate(self.frames) if self.frames else np.zeros(0, np.int16)
        self.frames, self.got_speech = [], False
        return out


async def call(room_name: str, turns) -> dict:
    token = (api.AccessToken(KEY, SECRET).with_identity(f"caller-{room_name}")
             .with_grants(api.VideoGrants(room_join=True, room=room_name)).to_jwt())
    room, ear = rtc.Room(), Ear()
    tasks = []

    @room.on("track_subscribed")
    def _sub(track, pub, participant):
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            tasks.append(asyncio.create_task(ear.run(track)))

    await room.connect(URL, token)
    src = rtc.AudioSource(SR, 1)
    await room.local_participant.publish_track(rtc.LocalAudioTrack.create_audio_track("mic", src),
                                               rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
    for _ in range(60):  # wait for the agent to join and publish its audio
        if tasks:
            break
        await asyncio.sleep(1)
    await asyncio.sleep(2)
    ear.take()
    rec = {"room": room_name, "turns": []}
    step = SR // 100
    for said, expect in turns:
        pcm = np.concatenate([speak(said), np.zeros(SR, np.int16)])  # then 1 s of quiet so VAD ends the turn
        t0 = time.time()
        for i in range(0, len(pcm) - step + 1, step):
            await src.capture_frame(rtc.AudioFrame(pcm[i:i + step].tobytes(), SR, 1, step))
        while time.time() - t0 < 180:  # the reply: speech, then 2 s quiet
            await asyncio.sleep(0.2)
            if ear.got_speech and time.time() - ear.last_loud > 2.0:
                break
        rec["turns"].append({"said": said, "expect": expect, "audio": ear.take(), "ms": round((time.time() - t0) * 1000)})
    await room.disconnect()
    for t in tasks:
        t.cancel()
    return rec


async def main():
    p = fake_patients(1)[0]
    secrets = [{"value": s.value, "label": s.label} for s in p.secrets()]
    json.dump(secrets, open("/vault/secrets.json", "w"), indent=1)
    recs = []
    for name, turns in scenarios(p).items():
        recs.append(await call(f"{name}-lk-{int(time.time())}", turns))
        await asyncio.sleep(3)
    stt = WhisperModel("/models/whisper-base.en", device="cpu", compute_type="int8")
    out = {"calls": len(recs), "turns": 0, "turns_ok": 0, "audio_seconds_from_agent": 0.0, "scenarios": {}}
    for r in recs:
        ok = 0
        for t in r["turns"]:
            x = t.pop("audio").astype(np.float32) / 32768
            out["audio_seconds_from_agent"] += round(len(x) / 16000, 1)
            heard = " ".join(s.text.strip() for s in stt.transcribe(x, language="en", beam_size=1)[0]).lower()
            t["pass"] = all(e in heard for e in t["expect"]) if len(x) else False
            ok += t["pass"]
            with open("/vault/lk-heard.jsonl", "a", encoding="utf-8") as f:  # stays inside the boundary
                f.write(json.dumps({"room": r["room"], "said": t["said"], "heard_agent": heard, "pass": t["pass"]}) + "\n")
        out["turns"] += len(r["turns"])
        out["turns_ok"] += ok
        out["scenarios"][r["room"].split("-lk-")[0]] = {"turns": len(r["turns"]), "turns_ok": ok,
                                                       "turn_ms": [t["ms"] for t in r["turns"]]}
    out["net"] = netguard.summary()["by_class"]
    json.dump(out, open("/out/lk-caller.json", "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
