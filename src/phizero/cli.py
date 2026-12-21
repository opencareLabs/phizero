"""phizero check | report | map | keygen"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import report as rpt
from .crypto import generate_key, key_from_env
from .leakscan import Secret, scan_files
from .ledger import Ledger
from .policy import load_policy
from .transit import HopLock
from .transit import check_all as transit_all
from .vendor_map import add_parser as add_map_parser
from .vendors import check_all as vendor_all


def _check(args) -> int:
    pol = load_policy(args.policy)
    problems = pol.check_consistency()
    hops = transit_all(pol.engines, pol.transit, probe=args.probe)
    findings = vendor_all(pol.engines)
    for p in problems:
        print(f"FAIL policy: {p}")
    for h in hops:
        print(f"{'ok  ' if h.ok else 'FAIL'} hop {h.engine} ({h.kind}) {h.endpoint} -> {h.lock}" + (f": {h.problem}" if h.problem else ""))
    for f in findings:
        print(f"{f.severity.upper():4} vendor {f.engine} {f.setting}={f.value!r}: {f.message} [{f.source}]")
    if args.json:
        Path(args.json).write_text(json.dumps({"problems": problems, "hops": [h.as_dict() for h in hops],
                                               "vendor_findings": [f.as_dict() for f in findings]}, indent=1), encoding="utf-8")
    failed = problems or any(not h.ok for h in hops) or any(f.severity == "fail" for f in findings)
    print("RESULT:", "FAIL" if failed else "PASS")
    return 1 if failed else 0


def _secrets(args, pol) -> list[Secret]:
    out: list[Secret] = []
    if args.secrets:
        for item in json.loads(Path(args.secrets).read_text(encoding="utf-8")):
            out.append(Secret(item["value"], item.get("label", "PHI")) if isinstance(item, dict) else Secret(str(item)))
    if args.vault:
        from .vault import Vault
        v = Vault.load(args.vault, key_from_env(pol.vault.key_env))
        out += [Secret(val, label) for _tok, val, label in v.items()]
    return out


def _report(args) -> int:
    pol = load_policy(args.policy)
    ledger = Ledger.read_jsonl(args.ledger) if args.ledger else Ledger()
    if args.hops:  # reuse a `phizero check --probe --json` result taken inside the network
        hops = [HopLock(**h) for h in json.loads(Path(args.hops).read_text(encoding="utf-8"))["hops"]]
    else:
        hops = transit_all(pol.engines, pol.transit, probe=args.probe)
    findings = vendor_all(pol.engines)
    scan = scan_files(args.scan, _secrets(args, pol)) if args.scan else None
    extra = {"demo": json.loads(Path(args.extra).read_text(encoding="utf-8"))} if args.extra else None
    rep = rpt.build(pol, ledger, hops, findings, scan, extra)
    j, m = rpt.write(rep, args.out)
    print(f"verdict {rep['verdict']}; wrote {j} and {m}")
    return 0 if rep["verdict"] == "PASS" else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="phizero", description="Keep PHI out of every hop, with proof.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check transit locks and vendor settings in a policy")
    c.add_argument("policy")
    c.add_argument("--probe", action="store_true", help="open a real TLS handshake to each endpoint")
    c.add_argument("--json", help="also write results to this file")
    c.set_defaults(fn=_check)
    r = sub.add_parser("report", help="write the proof report (JSON + Markdown)")
    r.add_argument("--policy", required=True)
    r.add_argument("--ledger", help="events.jsonl written by Ledger.write_jsonl")
    r.add_argument("--scan", nargs="*", help="exported files or folders to leak-scan")
    r.add_argument("--secrets", help="JSON list of known (fake) PHI values to look for")
    r.add_argument("--vault", help="encrypted vault file; key from the policy's vault.key_env")
    r.add_argument("--extra", help="JSON object of extra numbers to include")
    r.add_argument("--probe", action="store_true")
    r.add_argument("--hops", help="hop locks from `phizero check --json` (instead of checking again)")
    r.add_argument("--out", default="phizero-report")
    r.set_defaults(fn=_report)
    add_map_parser(sub)
    k = sub.add_parser("keygen", help="print a new AES-256 key (base64)")
    k.set_defaults(fn=lambda a: print(generate_key()) or 0)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
