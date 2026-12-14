"""Counts for the LiveKit local audio test (values never printed). Usage: lk_summary.py <run dir>"""
import glob
import json
import sys
from pathlib import Path

from phizero.leakscan import Secret, scan_files

run = Path(sys.argv[1])
o = run / "out"
secrets = [Secret(s["value"], s["label"]) for s in json.loads((run / "vault" / "secrets.json").read_text())]
res = {"phi_values_planted": len(secrets)}
for name in ["llm-received.jsonl", "llm-replies.jsonl", "cloudtts-received.jsonl", "lk-agent.log",
             "lk-agent-stdout.log", "livekit-server.log"]:
    p = o / name
    if p.exists():
        r = scan_files([p], secrets)
        res[name] = {"found": r["secrets_found"], "of_which_sound_alike": r["secrets_found_fuzzy"]}
    else:
        res[name] = "missing"
caller = json.loads((o / "lk-caller.json").read_text())
res["caller"] = {k: caller[k] for k in ("calls", "turns", "turns_ok", "audio_seconds_from_agent", "net")}
res["scenarios"] = caller["scenarios"]
agents = [json.loads(Path(f).read_text()) for f in glob.glob(str(o / "lk-agent-*.json"))]
res["agent"] = {"calls_closed": len(agents),
                "stt_turns": max((a["stats"]["stt_turns"] for a in agents), default=0),
                "tts": agents[-1]["stats"]["tts"] if agents else None,
                "external_attempts": sum(len(a["net"]["external"]) for a in agents)}
# the ledger is cumulative: the longest file holds every call
events = max(([json.loads(line) for line in open(f)] for f in glob.glob(str(o / "lk-events-*.jsonl"))), key=len, default=[])
tot = {}
for e in events:
    k = f"{e['hop']}/{e['action']}"
    tot[k] = tot.get(k, 0) + 1
res["ledger"] = tot
res["llm_requests"] = sum(1 for _ in open(o / "llm-received.jsonl")) if (o / "llm-received.jsonl").exists() else 0
(o / "lk-numbers.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
