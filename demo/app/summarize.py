"""Collect the demo numbers for the proof report (counts only). Usage: summarize.py <run dir>"""
import json
import sys
from pathlib import Path

from phizero.leakscan import Secret, scan_files

run = Path(sys.argv[1])
o = run / "out"
secrets = [Secret(s["value"], s["label"]) for s in json.loads((run / "vault" / "secrets.json").read_text())]


def load(p):
    return json.loads((o / p).read_text()) if (o / p).exists() else {}


FUZZY = {}


def scan(name, paths=None):
    """Known values found (exact + sound-alike). The sound-alike part is kept in FUZZY."""
    ps = paths or [o / name]
    if not all(p.exists() for p in ps):
        return "missing"
    r = scan_files(ps, secrets)
    FUZZY[name] = r["secrets_found_fuzzy"]
    return r["secrets_found"]


caller, agent, probe_ctl = load("caller-summary.json"), load("agent-summary.json"), load("control-probe.json")
llm_requests = sum(1 for _ in open(o / "llm-received.jsonl")) if (o / "llm-received.jsonl").exists() else 0
ext = agent.get("agent_net", {}).get("external", [])
demo = {
    "run": sys.argv[2] if len(sys.argv) > 2 else run.name,
    "calls": caller.get("calls"),
    "turns": caller.get("turns"),
    "pass_rates": caller.get("pass_rates"),
    "llm_requests": llm_requests,
    "phi_values_planted": len(secrets),
    "phi_values_found_in_llm_requests": scan("llm-received.jsonl"),
    "phi_values_found_in_llm_replies": scan("llm-replies.jsonl"),
    "llm_mode": load("llm-mode.json").get("mode", "unknown"),
    "phi_values_found_in_cloud_tts_requests": scan("cloudtts-received.jsonl"),
    "phi_values_found_in_agent_log": scan("agent.log"),
    "phi_values_found_in_agent_stdout": scan("agent-stdout.log"),
    "phi_values_found_in_traces": scan("traces.jsonl"),
    "phi_values_found_in_export": scan("export", [run / "export"]),
    "tts_sentences": agent.get("tts_counts"),
    "careless_export": caller.get("careless_export"),
    "egress_probes": caller.get("probes"),
    "egress_probes_on_normal_network_control": probe_ctl,
    "outbound_attempts_outside_network": caller.get("caller_external_attempts", 0) + len(ext),
    "agent_canary": load("agent-canary.json").get("result"),
    "audio_bytes_inside_network": caller.get("audio_bytes_inside_network"),
    "wall_seconds": (o / "wall.txt").read_text().strip() if (o / "wall.txt").exists() else None,
}
demo["of_which_sound_alike"] = FUZZY
reps = [json.loads(line) for line in open(o / "llm-replies.jsonl")] if (o / "llm-replies.jsonl").exists() else []
if reps:
    ms = sorted(r["ms"] for r in reps)
    demo["llm_replies"] = len(reps)
    demo["llm_reply_ms_median"] = ms[len(ms) // 2]
    demo["llm_reply_ms_max"] = ms[-1]
succeeded = [k for k, v in (caller.get("probes") or {}).items() if v == "connected"]
demo["external_connections_succeeded"] = len(succeeded) + (1 if demo["agent_canary"] == "connected" else 0)
(o / "demo-numbers.json").write_text(json.dumps(demo, indent=1))
print(json.dumps(demo, indent=1))
