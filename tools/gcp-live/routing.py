"""Routing proof for one run: for each TTS sentence, which engine spoke it and whether it held PHI.
Usage: routing.py <out dir> <vault dir>. Writes <out>/routing.json (counts and labels only).
A sentence "holds PHI" when the leak scan finds one of the 18 fake values in it, or PHIZero's detector
finds PHI in it (dates of birth are not in the 18-value list)."""
import json
import sys

from phizero import PHIGuard, load_policy
from phizero.leakscan import Secret, scan_text_detail

out, vault = sys.argv[1], sys.argv[2]
rows = json.load(open(f"{vault}/secrets.json"))
secrets = [Secret(r["value"], r["label"]) for r in rows]
pol = load_policy("/tool/policy.yaml")
guard = PHIGuard(pol)
local = pol.local_tts


def sentences(path):
    return [json.loads(line)["text"] for line in open(path, encoding="utf-8")]


res = {}
for engine, path in (("google-tts", f"{out}/google-tts-sent.jsonl"), (local, f"{vault}/local-tts-text.jsonl")):
    s = sentences(path)
    held = []
    for t in s:
        vals = scan_text_detail(t, secrets)
        labels = sorted({x.label for x in guard.detector.find(t)})
        held.append({"known_values": sorted({secrets[i].label for i in vals}), "detector_labels": labels})
    res[engine] = {"sentences": len(s), "with_known_value": sum(bool(h["known_values"]) for h in held),
                   "with_detector_phi": sum(bool(h["detector_labels"]) for h in held),
                   "with_either": sum(bool(h["known_values"] or h["detector_labels"]) for h in held),
                   "labels": sorted({x for h in held for x in h["known_values"] + h["detector_labels"]})}
json.dump(res, open(f"{out}/routing.json", "w"), indent=1)
print(json.dumps(res))
