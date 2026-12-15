"""Sum up the v0.2 demo runs (counts only). Usage: python tools/v02_table.py demo/runs"""
import json
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
SINKS = ["llm-received.jsonl", "cloudtts-received.jsonl", "agent.log", "agent-stdout.log", "traces.jsonl", "export"]
rows = []
for d in sorted(root.glob("v02-*")):
    n = json.loads((d / "out" / "demo-numbers.json").read_text())
    ev = [json.loads(x) for x in (d / "out" / "events.jsonl").read_text().splitlines() if x.strip()]
    rep = json.loads((d / "report" / "phizero-report.json").read_text())
    log = (d / "out" / "agent.log").read_text(encoding="utf-8", errors="replace")
    mp = d / "out" / "mem-peak.txt"  # written by PowerShell Tee-Object (UTF-16)
    mem = mp.read_bytes().decode("utf-16" if mp.read_bytes()[:2] == b"\xff\xfe" else "utf-8") if mp.exists() else ""
    rows.append({
        "run": d.name,
        "verdict": rep["verdict"],
        "leak_scan_all_files": f'{rep["leak_scan"]["secrets_found"]} of {rep["leak_scan"]["secrets_checked"]}'
                               f' (exact {rep["leak_scan"]["secrets_found_exact"]}, fuzzy {rep["leak_scan"]["secrets_found_fuzzy"]})',
        "llm": n["phi_values_found_in_llm_requests"], "cloud_tts": n["phi_values_found_in_cloud_tts_requests"],
        "agent_log": n["phi_values_found_in_agent_log"], "stdout": n["phi_values_found_in_agent_stdout"],
        "traces": n["phi_values_found_in_traces"], "export": n["phi_values_found_in_export"],
        "fuzzy_by_sink": n.get("of_which_sound_alike"),
        "connections_out": n["external_connections_succeeded"], "attempts_out": n["outbound_attempts_outside_network"],
        "pass_rates": n["pass_rates"], "tts": n["tts_sentences"], "wall_s": n["wall_seconds"],
        "llm_blocked": sum(1 for e in ev if e["hop"] == "llm" and e["action"] == "blocked"),
        "masked_by_final_check": sum(1 for e in ev if e.get("reason") == "found by the final check"),
        "masked_before_llm": rep["masked_before_llm"],
        "word_name_masked_in_log": len(re.findall(r"full \[NAME", log)),
        "nested_placeholders_in_log": log.count("[["),
        "mem_peak": mem.strip().replace("\n", "; "),
    })
print(json.dumps(rows, indent=1))
