"""Kokoro first-audio time before/after v0.6 on this PC's CPU. Fake sentences only.

before: the v0.5 path (one sentence or long clause per piece, rendered when asked).
after:  KokoroVoice.stream (short first piece, render-ahead thread), after load()'s warm-up.
Playback is simulated: piece k plays when it has arrived and piece k-1 has finished.

    ROUNDS=3 python tools/kokoro_speed.py MODEL_DIR out.json
"""
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

from phizero.kokoro import KokoroVoice, split_sentences

SENTENCES = [
    "Thanks Marisol Quentaro, you are booked for Tuesday at ten.",
    "I have your medical record number as 01815908.",
    "We will call you back on 555 301 6613.",
    "Your member ID is ZX860913909, and your address is 21 Larkspur Lane, Dayton.",
    "Tobias Lindqvar, born July first, nineteen seventy seven, your refill is ready.",
]
ROUNDS = int(os.environ.get("ROUNDS", "3"))


def play(arrivals, lengths, t0):
    clock, stall = None, 0.0
    for a, n in zip(arrivals, lengths, strict=True):
        if clock is None:
            clock = a
        elif a > clock:
            stall += a - clock
            clock = a
        clock += n
    return round(arrivals[0] - t0, 3), round(stall, 3)


def run(v, s, mode):
    t0 = time.perf_counter()
    it = v.stream(s) if mode == "after" else v._render(split_sentences(s))
    arrivals, lengths = [], []
    for a in it:
        arrivals.append(time.perf_counter())
        lengths.append(a.size / v.sample_rate)
    ttfa, stall = play(arrivals, lengths, t0)
    return {"ttfa_s": ttfa, "stall_s": stall, "pieces": len(lengths), "audio_s": round(sum(lengths), 2),
            "total_s": round(arrivals[-1] - t0, 3)}


t = time.perf_counter()
v = KokoroVoice.load(sys.argv[1], spacy_model="en_core_web_md", warm=True)
load = round(time.perf_counter() - t, 2)
rows = {"before": [], "after": []}
for r in range(ROUNDS):
    for i, s in enumerate(SENTENCES, 1):
        for mode in ("before", "after"):
            rows[mode].append({"round": r + 1, "n": i, **run(v, s, mode)})
out = {"label": "PC CPU", "cpu": platform.processor(), "logical_cpus": os.cpu_count(),
       "note": "other apps were using about half the CPU during the run", "load_and_warm_s": load,
       "sentences": SENTENCES}
for mode, rr in rows.items():
    tt = [x["ttfa_s"] for x in rr]
    out[mode] = {"ttfa_median_s": round(statistics.median(tt), 3), "ttfa_max_s": max(tt),
                 "stall_total_s": round(sum(x["stall_s"] for x in rr), 3), "rows": rr}
Path(sys.argv[2]).write_text(json.dumps(out, indent=1), encoding="utf-8")
for mode in rows:
    print(mode, out[mode]["ttfa_median_s"], out[mode]["ttfa_max_s"], out[mode]["stall_total_s"])
