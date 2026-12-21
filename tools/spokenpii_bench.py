"""SpokenPII-ASR benchmark: PHIZero on VoiceSafeKit's held-out speech-to-text set, scored by VoiceSafeKit's own rule.

Data and scorer: VoiceSafeKit (MIT, Copyright (c) 2026 Mohamad Kanso), https://github.com/MohamadKanso/VoiceSafeKit
at commit PIN. The 148-line file benchmarks/data/spokenpii-asr-heldout.jsonl (108 utterances with a fake detail,
40 without) is synthetic speech transcribed by Whisper. Nothing is copied into this repo: `fetch` downloads the
pinned commit into a cache folder and checks the file's SHA-256.

Scoring is VoiceSafeKit's `benchmarks/asr.py` `leaked()`: a sample leaks when the value can still be read back after
spoken-form normalisation (any 4 digits in a row of a number, the email's local part plus "@", the surname, the
birth year). A no-PII line is a false alarm when anything in it was redacted. Each line is masked on its own, with
no agent question before it, as VoiceSafeKit scores it. PHIZero tokens ([NAME_1]) become "[X]" before scoring, as
VoiceSafeKit's own spans do, so a token's digit is never read as part of a value.

    python tools/spokenpii_bench.py run --out bench/                  # fetch + redact (Python) + score
    python tools/spokenpii_bench.py score --redacted net.jsonl        # score the .NET harness output
                                                                      # (phizero-dotnet tools/spokenpii-bench)
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

PIN = "f89d28fe1015d8384b58bfe1a243f7777ed795be"
DATA = "benchmarks/data/spokenpii-asr-heldout.jsonl"
DATA_SHA256 = "dbf212339bf4b85167be18589d739b7db65054e51cb1f6de995a92d5bc265503"
SOURCE = f"https://github.com/MohamadKanso/VoiceSafeKit/tree/{PIN}"
_TOKEN = re.compile(r"\[[A-Z][A-Z_]*_\d+\]")


def fetch(cache: Path) -> Path:
    """The VoiceSafeKit checkout at PIN (downloaded once into cache). Raises if the data file changed."""
    root = cache / f"VoiceSafeKit-{PIN}"
    if not (root / DATA).exists():
        url = f"https://codeload.github.com/MohamadKanso/VoiceSafeKit/zip/{PIN}"
        with urllib.request.urlopen(url, timeout=60) as r:  # noqa: S310 (fixed https URL)
            zipfile.ZipFile(io.BytesIO(r.read())).extractall(cache)
    got = hashlib.sha256((root / DATA).read_bytes()).hexdigest()
    if got != DATA_SHA256:
        raise SystemExit(f"{DATA} at {PIN} has SHA-256 {got}, expected {DATA_SHA256}")
    return root


def rows(vsk: Path) -> list[dict]:
    return [json.loads(line) for line in (vsk / DATA).read_text(encoding="utf-8").splitlines() if line.strip()]


def redact(vsk: Path, out: Path, spacy_model: str, keep_dates_places: bool = False) -> Path:
    """PHIZero (Python) over every line: one new session per line, the LLM-hop mask."""
    from phizero import PHIGuard, Policy
    from phizero.policy import Detection

    guard = PHIGuard(Policy(detection=Detection(spacy_model=spacy_model, keep_dates_places=keep_dates_places)))
    with out.open("w", encoding="utf-8") as f:
        for i, r in enumerate(rows(vsk)):
            masked = guard.session(f"b{i}").mask(r["asr"])
            guard.end_session(f"b{i}")
            f.write(json.dumps({"id": r["id"], "redacted": _TOKEN.sub("[X]", masked)}, ensure_ascii=False) + "\n")
    return out


def score(vsk: Path, redacted: Path, engine: str) -> dict:
    """VoiceSafeKit's leak rule over a redacted JSONL ({"id", "redacted"} per line; tokens may still be in it)."""
    sys.path[:0] = [str(vsk), str(vsk / "benchmarks")]
    import asr  # VoiceSafeKit benchmarks/asr.py

    red = {}
    for line in redacted.read_text(encoding="utf-8").splitlines():
        if line.strip():
            d = json.loads(line)
            red[d["id"]] = _TOKEN.sub("[X]", d["redacted"])
    data = rows(vsk)
    missing = [r["id"] for r in data if r["id"] not in red]
    if missing:
        raise SystemExit(f"{len(missing)} ids missing from {redacted}, e.g. {missing[:3]}")
    per_type: dict[str, list[int]] = {}
    safe = alarms = 0
    pii = [r for r in data if r["form"] == "spoken"]
    neg = [r for r in data if r["form"] == "negative"]
    for r in pii:
        ok = not asr.leaked(r["type"], r["value"], red[r["id"]])
        safe += ok
        t = per_type.setdefault(r["type"], [0, 0])
        t[0] += ok
        t[1] += 1
    for r in neg:
        alarms += red[r["id"]] != r["asr"]
    return {"benchmark": "SpokenPII-ASR held-out (VoiceSafeKit)", "source": SOURCE, "data_sha256": DATA_SHA256,
            "engine": engine, "pii_lines": len(pii), "pii_protected": safe, "no_pii_lines": len(neg), "false_alarms": alarms,
            "per_type": {k: {"protected": v[0], "lines": v[1]} for k, v in sorted(per_type.items())}}


def table(res: dict) -> str:
    lines = [f"{res['benchmark']}, {res['source']}", "",
             "| Engine | PII protected (not leaked) | False alarms on no-PII |", "|---|---:|---:|",
             f"| {res['engine']} | {res['pii_protected'] / res['pii_lines']:.0%} ({res['pii_protected']}/{res['pii_lines']}) | "
             f"{res['false_alarms'] / res['no_pii_lines']:.0%} ({res['false_alarms']}/{res['no_pii_lines']}) |", "",
             "| Type | Protected |", "|---|---:|"]
    lines += [f"| {k} | {v['protected']}/{v['lines']} |" for k, v in res["per_type"].items()]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache", default=str(Path(tempfile.gettempdir()) / "phizero-bench"), help="where VoiceSafeKit is downloaded")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="download VoiceSafeKit at the pinned commit and check the data file")
    f.set_defaults(cmd="fetch")
    r = sub.add_parser("run", help="fetch, redact with PHIZero (Python), score")
    r.add_argument("--out", default="spokenpii-bench")
    r.add_argument("--spacy-model", default="en_core_web_lg")
    r.add_argument("--keep-dates-places", action="store_true", help="detection.keep_dates_places: true (expert determination)")
    s = sub.add_parser("score", help="score a redacted JSONL (e.g. from the .NET harness)")
    s.add_argument("--redacted", required=True)
    s.add_argument("--engine", default="PHIZero (.NET)")
    s.add_argument("--out", default="spokenpii-bench")
    a = ap.parse_args(argv)
    cache = Path(a.cache)
    cache.mkdir(parents=True, exist_ok=True)
    vsk = fetch(cache)
    if a.cmd == "fetch":
        print(vsk)
        return 0
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.cmd == "run":
        from phizero import __version__
        keep = a.keep_dates_places
        name = "python-keep-dates-places" if keep else "python"
        red = redact(vsk, out / f"redacted-{name}.jsonl", a.spacy_model, keep)
        res = score(vsk, red, f"PHIZero {__version__} (Python, {a.spacy_model}{', keep_dates_places' if keep else ''})")
    else:
        res = score(vsk, Path(a.redacted), a.engine)
        name = "score"
    (out / f"result-{name}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(table(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
