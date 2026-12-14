"""Leak scan: does any known PHI value appear in what left?

Matches survive STT spelling and formatting: digits are compared as digit
strings (spoken or written), words by similarity (Quentaro ~ Quintero).
Results name values by index and label, never by value.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from pathlib import Path

from .vault import _NUMRUN, spoken_to_digits

_WORD = re.compile(r"[a-z]{4,}")
_COMMON = {"with", "from", "that", "this", "your", "have", "test", "call", "lane", "street", "road",
           "doctor", "clinic", "march", "june", "july", "april", "nineteen", "seventy", "eighty", "fifty"}


@dataclass
class Secret:
    value: str
    label: str = "PHI"


def _digit_runs(text: str) -> list[str]:
    return [d for d in (spoken_to_digits(m.group(0)) for m in _NUMRUN.finditer(text)) if len(d) >= 4]


def scan_text(text: str, secrets: list[Secret], fuzzy: float = 0.82) -> list[int]:
    """Indexes of secrets found in text."""
    low = text.lower()
    runs = _digit_runs(low)
    words = set(_WORD.findall(low))
    found = []
    for i, s in enumerate(secrets):
        d = spoken_to_digits(s.value)
        if len(d) >= 4:
            if any(d in r or (len(r) >= 6 and r in d) for r in runs):
                found.append(i)
            continue
        targets = [w for w in _WORD.findall(s.value.lower()) if w not in _COMMON]
        if not targets:
            continue
        if any(t in words or any(difflib.SequenceMatcher(None, t, w).ratio() >= fuzzy for w in words) for t in targets):
            found.append(i)
    return found


def scan_files(paths: list[str | Path], secrets: list[Secret]) -> dict:
    files = []
    hits: set[int] = set()
    for p in paths:
        p = Path(p)
        if not p.exists():
            files.append({"file": str(p), "bytes": 0, "found": [], "missing": True})
            continue
        items = [q for q in p.rglob("*") if q.is_file()] if p.is_dir() else [p]
        for q in items:
            text = q.read_text(encoding="utf-8", errors="replace")
            f = scan_text(text, secrets)
            hits.update(f)
            files.append({"file": str(q), "bytes": q.stat().st_size,
                          "found": [{"index": i, "label": secrets[i].label} for i in f]})
    return {"secrets_checked": len(secrets), "secrets_found": len(hits), "files": files}
