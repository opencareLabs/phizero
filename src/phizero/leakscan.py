"""Leak scan: does any known PHI value appear in what left?

Matches survive STT spelling and formatting: digits are compared as digit
strings (spoken or written), words exactly or by sound-alike match
(phizero.fuzzy: "Il-Sabot" ~ Ilsabet, "Adouvernuy" ~ Duvernoy). Each find is
counted as "exact" or "fuzzy". Results name values by index and label, never
by value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import fuzzy, spelled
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


def _all_digit_runs(text: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.start() + len(m.group(0).rstrip(" ,.-/()+")), d)
            for m in _NUMRUN.finditer(text) if (d := spoken_to_digits(m.group(0)))]


def scan_text_detail(text: str, secrets: list[Secret]) -> dict[int, str]:
    """{secret index: "exact" | "fuzzy"} for each secret found in text. Spelled ("Q-U-E-N"),
    NATO, reversed and split forms (phizero.spelled) count as exact."""
    low = text.lower()
    runs = _digit_runs(low)
    joined_digits = [acc for _, _, acc in spelled.combos(_all_digit_runs(low)) if len(acc) >= 4]
    joined_letters = [acc for _, _, acc in spelled.combos(spelled.letter_runs(text))]
    words = set(_WORD.findall(low)) | {w for _, _, w in spelled.reversed_words(text)}
    found: dict[int, str] = {}
    loose: dict[str, int] = {}
    for i, s in enumerate(secrets):
        d = spoken_to_digits(s.value)
        if len(d) >= 4:
            if any(d in r or (len(r) >= 6 and r in d) for r in runs) \
                    or any(spelled.holds_value(acc, d) for acc in joined_digits):
                found[i] = "exact"
            continue
        targets = [w for w in fuzzy.secret_words(s.value) if w not in _COMMON]
        if any(t in words for t in targets) \
                or any(spelled.holds_value(acc, t) for acc in joined_letters for t in targets):
            found[i] = "exact"
            continue
        for t in targets:
            loose.setdefault(t, i)
    for _, _, i in fuzzy.find(text, loose):
        found.setdefault(i, "fuzzy")
    return dict(sorted(found.items()))


def scan_text(text: str, secrets: list[Secret]) -> list[int]:
    """Indexes of secrets found in text (exact or fuzzy)."""
    return list(scan_text_detail(text, secrets))


def scan_files(paths: list[str | Path], secrets: list[Secret]) -> dict:
    files = []
    hits: dict[int, str] = {}
    for p in paths:
        p = Path(p)
        if not p.exists():
            files.append({"file": str(p), "bytes": 0, "found": [], "missing": True})
            continue
        items = [q for q in p.rglob("*") if q.is_file()] if p.is_dir() else [p]
        for q in items:
            text = q.read_text(encoding="utf-8", errors="replace")
            f = scan_text_detail(text, secrets)
            for i, kind in f.items():
                if hits.get(i) != "exact":
                    hits[i] = kind
            files.append({"file": str(q), "bytes": q.stat().st_size,
                          "found": [{"index": i, "label": secrets[i].label, "match": k} for i, k in f.items()]})
    kinds = list(hits.values())
    return {"secrets_checked": len(secrets), "secrets_found": len(hits),
            "secrets_found_exact": kinds.count("exact"), "secrets_found_fuzzy": kinds.count("fuzzy"), "files": files}
