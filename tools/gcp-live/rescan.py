"""Leak scan of one run: each fake value, each place it could have gone. Usage: rescan.py <out dir> <vault dir>

Leak columns (what left this process): model_requests, google_tts_text, google_stt_request_fields
(every STT request field except the audio), log, traces.
Context columns (stay on this PC, not leaks): stt_heard (Google's transcript, before PHIZero) and
local_tts_text (sentences the router sent to the local Kokoro voice).
Writes <vault>/values.json (has the fake values) and <out>/values-counts.json (labels and counts only)."""
import glob
import json
import os
import sys

from phizero.leakscan import Secret, scan_text_detail

LEAKS = {"model_requests": "llm-received.jsonl", "google_tts_text": "google-tts-sent.jsonl",
         "google_stt_request_fields": "stt-requests.jsonl", "log": "agent.log", "traces": "traces.jsonl"}


def read(path: str) -> str:
    return open(path, encoding="utf-8").read() if os.path.exists(path) else ""


def scan(out: str, vault: str) -> dict:
    rows = json.load(open(f"{vault}/secrets.json"))
    secrets = [Secret(r["value"], r["label"]) for r in rows]
    texts = {k: read(f"{out}/{f}") for k, f in LEAKS.items()}
    heard = "".join(line[len("heard: "):] for p in sorted(glob.glob(f"{vault}/heard-*.txt"))
                    for line in read(p).splitlines(True) if line.startswith("heard: "))
    texts["stt_heard"] = heard
    texts["local_tts_text"] = read(f"{vault}/local-tts-text.jsonl") if os.path.exists(f"{vault}/local-tts-text.jsonl") else None
    found = {k: (scan_text_detail(t, secrets) if t is not None else None) for k, t in texts.items()}
    values = [{**r, **{k: ("not recorded" if f is None else f.get(i, "no")) for k, f in found.items()}}
              for i, r in enumerate(rows)]
    json.dump(values, open(f"{vault}/values.json", "w"), indent=1)
    counts = {"values_checked": len(rows),
              "values_found": {k: (None if f is None else len(f)) for k, f in found.items()},
              "values_found_fuzzy": {k: (None if f is None else sum(v == "fuzzy" for v in f.values())) for k, f in found.items()},
              "per_value": [{"patient": r["patient"], "label": r["label"],
                             **{k: ("not recorded" if f is None else f.get(i, "no")) for k, f in found.items()}}
                            for i, r in enumerate(rows)]}
    json.dump(counts, open(f"{out}/values-counts.json", "w"), indent=1)
    return counts


if __name__ == "__main__":
    c = scan(sys.argv[1], sys.argv[2])
    print(json.dumps({k: c[k] for k in ("values_checked", "values_found", "values_found_fuzzy")}))
