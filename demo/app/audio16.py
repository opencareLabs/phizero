"""WAV bytes -> 16 kHz mono float32 for faster-whisper (avoids PyAV, whose newest
release breaks faster-whisper 1.2.1's decode_audio)."""
import io, wave
import numpy as np


def load16k(data: bytes):
    with wave.open(io.BytesIO(data)) as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        x = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    if sr != 16000:
        t = np.arange(0, len(x) * 16000 // sr) * (sr / 16000)
        x = np.interp(t, np.arange(len(x)), x).astype(np.float32)
    return x
