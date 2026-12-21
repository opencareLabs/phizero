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


_DECIMAL = re.compile(r"\d\.\d")
# a time, a date or a decimal with a fraction ("19:21:48.219", "13:51:33.896170Z", "2026-12-20", "8.25") is not a piece
_CLOCK = re.compile(r"\d+\.\d{2,}|\d{4}-\d{2}-\d{2}.*")
# a value right after a version key ("scope.version": "5.3.0", sdk.version=1.45.3) is a software version, not a piece
_VERSION_KEY = re.compile(r"version[\"']?\s*[:=]\s*[\"']?$")
_ASCII_ALNUM = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")


def _in_long_id(text: str, start: int, end: int) -> bool:
    """A run at the edge of a long letters-and-digits word is part of an ID, not a piece: a trace or span id
    such as "319c0e5f8a2b7d41" (12+ characters with a letter in them). Only a written run counts here."""
    if not text[start:end].isdigit():
        return False
    a, b = start, end
    while a > 0 and text[a - 1] in _ASCII_ALNUM:
        a -= 1
    while b < len(text) and text[b] in _ASCII_ALNUM:
        b += 1
    return b - a >= 12 and any(c.isalpha() for c in text[a:b])


def _piece_runs(text: str) -> list[str]:
    """Digit runs that may be a piece of a value: 3+ digits, or 2 digits said on their own ("zero eight", "08.").
    A run inside a time, a date or a decimal with a fraction ("19:21:48.219", "2026-12-20", "8.25") is not a piece,
    nor a 2-digit run inside an ID, a decimal, a key=value counter or a traceback line number
    ("a6ce95", "8.3", "Turn=12", "line 44")."""
    out = []
    for m in _NUMRUN.finditer(text):
        d = spoken_to_digits(m.group(0))
        if len(d) < 2:
            continue
        raw = m.group(0).rstrip(" ,.-/()+")
        before = text[m.start() - 1] if m.start() > 0 else " "
        after = text[m.start() + len(raw)] if m.start() + len(raw) < len(text) else " "
        if _CLOCK.fullmatch(raw) or before == ":" or after == ":" or _json_number(text, m.start()) \
                or _VERSION_KEY.search(text[max(0, m.start() - 24):m.start()]):
            continue  # a time, a date, a decimal with a fraction, a JSON number ("input_tokens": 166) or a version
        if len(d) >= 3:
            # not inside an ID ("0x2a016bf0") nor at the edge of a long one ("319c0e5f8a2b7d41")
            if not (before.isalnum() and after.isalnum()) and not _in_long_id(text, m.start(), m.start() + len(raw)):
                out.append(d)
            continue
        if not (before.isalnum() or before in ":-/#_=" or after.isalnum() or after in ":_" or _DECIMAL.fullmatch(raw)
                or _json_number(text, m.start())
                or text[max(0, m.start() - 5):m.start()] == "line "):  # source line numbers in tracebacks
            out.append(d)
    return out


def _json_number(text: str, at: int) -> bool:
    """A JSON number: "chars": 19."""
    k = at - 1
    while k >= 0 and text[k].isspace():
        k -= 1
    return k >= 1 and text[k] == ":" and text[k - 1] == '"'


def _all_digit_runs(text: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.start() + len(m.group(0).rstrip(" ,.-/()+")), d)
            for m in _NUMRUN.finditer(text) if (d := spoken_to_digits(m.group(0)))]


def scan_text_detail(text: str, secrets: list[Secret]) -> dict[int, str]:
    """{secret index: "exact" | "fuzzy" | "fragment"} for each secret found in text. Spelled ("Q-U-E-N"),
    NATO, reversed and split forms (phizero.spelled) count as exact. A digit run that is a piece of a value's
    digits (a record number split across phone turns: 3+ digits, or 2 said on their own) counts as "fragment"."""
    low = text.lower()
    runs = _digit_runs(low)
    short_runs = _piece_runs(low)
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
            elif any(r in d for r in short_runs):
                found[i] = "fragment"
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
