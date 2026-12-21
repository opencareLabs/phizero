"""`phizero map`: which vendor saw what in a run, and does each one that got PHI have a BAA/DPA.

Joins the policy's engines (vendor, endpoint, ``baa_or_dpa``) with the ledger of a run (counts only)
and, optionally, a leak scan of what each vendor kept (``--scan ENGINE=PATH``):

* ``phi_sent``: values that reached the engine as real values (ledger ``rehydrated`` / ``routed``
  events with that engine) plus secrets the leak scan found in that engine's files.
* ``phi_masked``: values kept back before the engine (``masked`` and ``scrubbed`` events).
* ``status``: ``FAIL`` when a remote engine with no BAA/DPA got PHI; ``not watched`` when PHIZero saw
  no event for the engine and no scan was given, so the map cannot say what it got; else ``ok``.

The map is only as good as the wiring: an engine PHIZero does not sit in front of shows ``not watched``.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .ledger import Ledger
from .policy import Engine, Policy

SENT = ("rehydrated", "routed")
KEPT_BACK = ("masked", "scrubbed")
MAP_VERSION = 1


def _remote(e: Engine) -> bool:
    return e.endpoint not in ("inproc", "local") and e.settings.get("self_hosted") is not True


def _row(name: str, e: Engine | None, events: list, leaks: int | None) -> dict:
    sent, kept = Counter(), Counter()
    blocked = 0
    for ev in events:
        if ev.action in SENT:
            sent.update(ev.labels)
        elif ev.action in KEPT_BACK:
            kept.update(ev.labels)
        elif ev.action == "blocked":
            blocked += 1
    phi_sent = sum(sent.values()) + (leaks or 0)
    covered = bool(e and e.settings.get("baa_or_dpa"))
    remote = _remote(e) if e else True
    watched = bool(events) or leaks is not None
    if e is None:
        status = "FAIL" if phi_sent else "not in policy"
    elif remote and not covered and phi_sent:
        status = "FAIL"
    elif not watched:
        status = "not watched"
    else:
        status = "ok"
    return {
        "engine": name, "vendor": (e.vendor if e else None) or "?", "kind": e.kind if e else "?",
        "hops": sorted({ev.hop for ev in events}), "remote": remote, "baa_or_dpa": covered,
        "phi_allowed": bool(e and e.phi_allowed), "phi_sent": phi_sent, "phi_sent_labels": dict(sorted(sent.items())),
        "phi_masked": sum(kept.values()), "blocked": blocked, "events": len(events), "leaks_found": leaks,
        "watched": watched, "status": status,
    }


def build(pol: Policy, ledger: Ledger, scans: dict[str, dict] | None = None) -> dict:
    """The map as a dict (shape: MAP_VERSION). scans: {engine name: leakscan.scan_files result}."""
    scans = scans or {}
    by_engine: dict[str, list] = {}
    loose: Counter = Counter()
    for ev in ledger.events:
        if ev.engine:
            by_engine.setdefault(ev.engine, []).append(ev)
        else:
            loose[(ev.hop, ev.action)] += 1
    rows = [_row(e.name, e, by_engine.pop(e.name, []), scans[e.name]["secrets_found"] if e.name in scans else None)
            for e in pol.engines]
    rows += [_row(n, None, evs, None) for n, evs in sorted(by_engine.items())]
    return {
        "map_version": MAP_VERSION,
        "rows": rows,
        "unattributed": [{"hop": h, "action": a, "events": n} for (h, a), n in sorted(loose.items())],
        "result": "FAIL" if any(r["status"] == "FAIL" for r in rows) else "PASS",
    }


def render(m: dict) -> str:
    lines = [f"{'engine':<18} {'vendor':<14} {'hops':<22} {'BAA/DPA':<8} {'PHI sent':>8} {'masked':>7}  status"]
    for r in m["rows"]:
        baa = "yes" if r["baa_or_dpa"] else ("local" if not r["remote"] else "no")
        lines.append(f"{r['engine']:<18} {r['vendor']:<14} {','.join(r['hops']) or '-':<22} {baa:<8} "
                     f"{r['phi_sent']:>8} {r['phi_masked']:>7}  {r['status']}")
    for u in m["unattributed"]:
        lines.append(f"(no engine) hop {u['hop']} {u['action']}: {u['events']} events")
    lines.append(f"RESULT: {m['result']}")
    return "\n".join(lines)


def _run(args) -> int:
    from .cli import _secrets  # the same --secrets / --vault handling as `phizero report`
    from .leakscan import scan_files
    from .policy import load_policy

    pol = load_policy(args.policy)
    ledger = Ledger.read_jsonl(args.ledger) if args.ledger else Ledger()
    scans = {}
    if args.scan:
        secrets = _secrets(args, pol)
        for item in args.scan:
            engine, sep, path = item.partition("=")
            if not sep or not engine or not path:
                raise SystemExit(f"--scan wants ENGINE=PATH, got {item!r}")
            pol.engine(engine)  # KeyError for an engine not in the policy
            scans[engine] = scan_files([path], secrets)
    m = build(pol, ledger, scans)
    print(render(m))
    if args.json:
        Path(args.json).write_text(json.dumps(m, indent=1), encoding="utf-8")
    return 1 if m["result"] == "FAIL" else 0


def add_parser(sub) -> None:
    """Adds `phizero map` to the CLI's sub-parsers."""
    p = sub.add_parser("map", help="vendor map: which vendor got PHI in a run, and is it covered by a BAA/DPA")
    p.add_argument("--policy", required=True)
    p.add_argument("--ledger", help="events.jsonl of the run (Ledger.write_jsonl)")
    p.add_argument("--scan", nargs="*", help="ENGINE=PATH: leak-scan what that vendor kept (exported logs, traces)")
    p.add_argument("--secrets", help="JSON list of known (fake) PHI values to look for")
    p.add_argument("--vault", help="encrypted vault file; key from the policy's vault.key_env")
    p.add_argument("--json", help="also write the map to this file")
    p.set_defaults(fn=_run)


__all__ = ["build", "render", "add_parser", "MAP_VERSION"]
