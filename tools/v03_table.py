"""Collect the v0.3 demo runs (real local model) into docs/v03-demo-runs.json and print a table."""
import json
import re
from pathlib import Path

runs = Path("demo/runs")
names = [f"v03-{n}-guarded" for n in range(1, 6)] + ["v03-unguarded"]
keys = ["llm_requests", "llm_replies", "phi_values_planted", "phi_values_found_in_llm_requests",
        "phi_values_found_in_llm_replies", "phi_values_found_in_cloud_tts_requests", "phi_values_found_in_agent_log",
        "phi_values_found_in_agent_stdout", "phi_values_found_in_traces", "phi_values_found_in_export",
        "of_which_sound_alike", "pass_rates", "tts_sentences", "external_connections_succeeded",
        "outbound_attempts_outside_network", "llm_reply_ms_median", "llm_reply_ms_max", "wall_seconds", "llm_mode",
        "calls", "turns", "careless_export"]
out = {}
for n in names:
    d = runs / n
    num = json.loads((d / "out" / "demo-numbers.json").read_text())
    rep = json.loads((d / "report" / "phizero-report.json").read_text())
    led = [json.loads(line) for line in open(d / "out" / "events.jsonl")] if (d / "out" / "events.jsonl").exists() else []
    peak = {}
    raw = (d / "out" / "mem-peak.txt").read_bytes()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "ignore")
    for line in text.splitlines():
        m = re.match(r"(\S+) peak_mib=(\d+)", line.strip("\ufeff"))
        if m:
            peak[m.group(1)] = int(m.group(2))
    out[n] = {**{k: num.get(k) for k in keys},
              "verdict": rep.get("verdict"),
              "scan": rep.get("leak_scan", rep.get("scan")),
              "llm_dropped": sum(1 for e in led if e["hop"] == "llm" and e["action"] == "blocked"),
              "masked_by_final_check": sum(1 for e in led if e.get("reason") == "found by the final check"),
              "mem_peak_mib": peak}
Path("docs/v03-demo-runs.json").write_text(json.dumps(out, indent=1))
for n, r in out.items():
    print(n, r["verdict"], "llm", r["phi_values_found_in_llm_requests"], "replies", r["phi_values_found_in_llm_replies"],
          "tts", r["phi_values_found_in_cloud_tts_requests"], "log", r["phi_values_found_in_agent_log"],
          "traces", r["phi_values_found_in_traces"], "stdout", r["phi_values_found_in_agent_stdout"],
          "export", r["phi_values_found_in_export"], "fuzzy", r["of_which_sound_alike"], "pass", r["pass_rates"],
          "tts", r["tts_sentences"], "ext", r["external_connections_succeeded"], "/", r["outbound_attempts_outside_network"],
          "ms", r["llm_reply_ms_median"], r["llm_reply_ms_max"], "wall", r["wall_seconds"], "drop", r["llm_dropped"],
          "final", r["masked_by_final_check"], "mem", r["mem_peak_mib"])
