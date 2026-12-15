"""Proof report: every hop, its lock, engines used, blocked events, and a leak scan."""

from __future__ import annotations

import json
import time
from pathlib import Path

from . import __version__
from .ledger import Ledger
from .policy import Policy
from .transit import HopLock
from .vendors import Finding


def build(policy: Policy, ledger: Ledger, hops: list[HopLock], findings: list[Finding],
          leak_scan: dict | None = None, extra: dict | None = None) -> dict:
    blocked = [e for e in ledger.events if e.action == "blocked"]
    rep = {
        "phizero_version": __version__,
        "phizero_impl": "python",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "engines": [{"name": e.name, "kind": e.kind, "phi_allowed": e.phi_allowed, "endpoint": e.endpoint,
                     "vendor": e.vendor} for e in policy.engines],
        "hops": [h.as_dict() for h in hops],
        "vendor_findings": [f.as_dict() for f in findings],
        "totals": ledger.totals(),
        "masked_before_llm": ledger.labels("llm", "masked"),
        "tts": {a: ledger.count("tts", a) for a in ("allowed", "rehydrated", "routed", "blocked")},
        "blocked_events": [{"hop": e.hop, "engine": e.engine, "labels": e.labels, "reason": e.reason} for e in blocked],
        "leak_scan": leak_scan,
    }
    if extra:
        rep.update(extra)
    fails = [h for h in hops if not h.ok] + [f for f in findings if f.severity == "fail"]
    leaks = (leak_scan or {}).get("secrets_found", 0)
    rep["verdict"] = "PASS" if not fails and not leaks else "FAIL"
    return rep


def to_markdown(rep: dict) -> str:
    L = ["# PHIZero proof report", "", f"Verdict: **{rep['verdict']}**  ", f"Generated: {rep['generated_at']}, PHIZero {rep['phizero_version']}", ""]
    if rep.get("leak_scan"):
        ls = rep["leak_scan"]
        L += [f"Leak scan: **{ls['secrets_found']} of {ls['secrets_checked']}** PHI values found in {len(ls['files'])} exported file(s)"
              f" (exact {ls.get('secrets_found_exact', ls['secrets_found'])}, sound-alike {ls.get('secrets_found_fuzzy', 0)}).", ""]
    for k, v in (rep.get("demo") or {}).items():
        L.append(f"- {k}: {v}")
    if rep.get("demo"):
        L.append("")
    L += ["## Hops", "", "| Engine | Kind | Endpoint | Lock | OK | Problem |", "|---|---|---|---|---|---|"]
    for h in rep["hops"]:
        L.append(f"| {h['engine']} | {h['kind']} | {h['endpoint']} | {h['lock']} | {'yes' if h['ok'] else 'NO'} | {h['problem'] or ''} |")
    L += ["", "## Engines", "", "| Engine | Kind | May get PHI | Vendor |", "|---|---|---|---|"]
    for e in rep["engines"]:
        L.append(f"| {e['name']} | {e['kind']} | {'yes' if e['phi_allowed'] else 'no'} | {e['vendor'] or 'self-hosted'} |")
    L += ["", "## Vendor settings", ""]
    if rep["vendor_findings"]:
        L += ["| Engine | Setting | Severity | What it means |", "|---|---|---|---|"]
        for f in rep["vendor_findings"]:
            L.append(f"| {f['engine']} | {f['setting']} = {f['value']} | {f['severity']} | {f['message']} |")
    else:
        L.append("No known traps found in the configured settings.")
    L += ["", "## What the guard did (counts only)", ""]
    L.append(f"- Masked before the LLM: {rep['masked_before_llm'] or 'nothing'}")
    L.append(f"- TTS decisions: {rep['tts']}")
    for k, v in rep["totals"].items():
        L.append(f"- {k}: {v}")
    L += ["", "## Blocked events", ""]
    if rep["blocked_events"]:
        L += ["| Hop | Engine | Labels | Reason |", "|---|---|---|---|"]
        for b in rep["blocked_events"][:200]:
            L.append(f"| {b['hop']} | {b['engine'] or ''} | {b['labels']} | {b['reason'] or ''} |")
    else:
        L.append("None.")
    if rep.get("leak_scan"):
        L += ["", "## Leak scan by file", "", "| File | Bytes | PHI values found |", "|---|---|---|"]
        for f in rep["leak_scan"]["files"]:
            L.append(f"| {f['file']} | {f['bytes']} | {len(f['found'])} |")
    L += ["", "This report holds labels and counts only. It holds no PHI values.", ""]
    return "\n".join(L)


def write(rep: dict, out_dir: str | Path) -> tuple[Path, Path]:
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    j, m = d / "phizero-report.json", d / "phizero-report.md"
    j.write_text(json.dumps(rep, indent=1), encoding="utf-8")
    m.write_text(to_markdown(rep), encoding="utf-8")
    return j, m
