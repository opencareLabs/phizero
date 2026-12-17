"""Spelled-out and split values (spec/rules.yaml `spelled`).

A known value can come back as "Q-U-E-N-T-A-R-O", "M. A. R. I. S. O. L.", "Mike Alpha Romeo ...",
"losiram", "3166103555" or "555. Then 301. Then 6613." The vault (guard side) and the leak scan
(proof side) both read text through these helpers, so what one misses the other reports.
The .NET package (opencareLabs/phizero-dotnet, Spelled.cs) does the same.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from .rules import RULES

_S = RULES["spelled"]
NATO: dict[str, str] = {k.lower(): v for k, v in _S["nato"].items()}
JOIN_WITHIN = int(_S["join_within"])
JOIN_MAX = int(_S["join_max"])
MIN_WORD = int(_S["min_word"])
_GAP = re.compile(rf"(?:{_S['gap']})\Z")
_UNIT = re.compile(r"(?<![A-Za-z])(?:" + "|".join(re.escape(w) for w in sorted(NATO, key=len, reverse=True))
                   + r"|[A-Za-z])(?![A-Za-z])", re.I)
_WORD = re.compile(r"[A-Za-z]{4,}")

Run = tuple[int, int, str]  # (start, end, letters or digits)


def letter_runs(text: str) -> list[Run]:
    """Runs of 2+ spelled letters: (start, end, lower-case letters)."""
    runs: list[Run] = []
    cur: list = []  # start, end, letters, count
    for m in _UNIT.finditer(text):
        ch = NATO.get(m.group(0).lower(), m.group(0).lower())
        if cur and _GAP.match(text, cur[1], m.start()) and m.start() >= cur[1]:
            cur[1], cur[2], cur[3] = m.end(), cur[2] + ch, cur[3] + 1
            continue
        if cur and cur[3] >= 2:
            runs.append((cur[0], cur[1], cur[2]))
        cur = [m.start(), m.end(), ch, 1]
    if cur and cur[3] >= 2:
        runs.append((cur[0], cur[1], cur[2]))
    return runs


def combos(runs: list[Run]) -> Iterator[tuple[int, int, str]]:
    """(first, last, joined) for each run alone and each chain of up to JOIN_MAX neighbouring
    runs no more than JOIN_WITHIN characters apart (a value split over sentences)."""
    for i in range(len(runs)):
        acc = runs[i][2]
        yield i, i, acc
        for j in range(i + 1, min(len(runs), i + JOIN_MAX)):
            if runs[j][0] - runs[j - 1][1] > JOIN_WITHIN:
                break
            acc += runs[j][2]
            yield i, j, acc


def matches(runs: list[Run], test) -> list[tuple[int, int, object]]:
    """The shortest chains of runs whose joined text passes test (test returns a value or None):
    (first, last, value). A chain that holds a shorter matching chain is dropped, so a stray letter
    or number next to the value ("room B, M-A-R-I-S-O-L") is not masked with it."""
    found: list[tuple[int, int, object]] = []
    for i in range(len(runs)):
        for a, j, acc in combos(runs[i:]):
            if a:
                break
            v = test(acc)
            if v is not None:
                found.append((i, i + j, v))
                break
    return [f for f in found if not any(g is not f and f[0] <= g[0] and g[1] <= f[1] for g in found)]


def reversed_words(text: str) -> list[Run]:
    """(start, end, word reversed, lower-case) for each word of 4+ letters."""
    return [(m.start(), m.end(), m.group(0).lower()[::-1]) for m in _WORD.finditer(text)]


def holds_value(joined: str, word: str) -> bool:
    """The joined letters or digits carry word forwards or backwards."""
    return word in joined or word in joined[::-1]
