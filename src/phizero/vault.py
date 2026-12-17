"""Token vault: real value <-> stable token, per session.

The LLM sees "[PHONE_1]". The vault puts the real number back afterwards.
The same value always gets the same token in one session, so the LLM can
refer to it ("I will call [PHONE_1]").
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import fuzzy, spelled
from .crypto import open_sealed, seal

_LOOSE_LABELS = {"NAME", "ADDRESS", "LOCATION", "EMPLOYER"}

TOKEN = re.compile(r"\[([A-Z][A-Z_]*)_(\d+)\]")
_WORDNUM = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
            "six": "6", "seven": "7", "eight": "8", "nine": "9"}
_NUMRUN = re.compile(r"(?:(?:\b(?:zero|oh|one|two|three|four|five|six|seven|eight|nine|double|triple)\b|\d)[\s,.\-/()+]*)+", re.I)
_AAD = b"phizero-vault-v1"


def spoken_to_digits(s: str) -> str:
    out, mult = [], 1
    for w in re.findall(r"double|triple|zero|oh|one|two|three|four|five|six|seven|eight|nine|\d", s.lower()):
        if w == "double":
            mult = 2
        elif w == "triple":
            mult = 3
        else:
            out.append((_WORDNUM.get(w, w)) * mult)
            mult = 1
    return "".join(out)


def canon(value: str) -> str:
    d = spoken_to_digits(value)
    if len(d) >= 4:
        return "#" + d
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


class Vault:
    def __init__(self) -> None:
        self._by_canon: dict[str, str] = {}
        self._values: dict[str, str] = {}
        self._labels: dict[str, str] = {}
        self._count: dict[str, int] = {}

    def __len__(self) -> int:
        return len(self._values)

    def token_for(self, label: str, value: str) -> str:
        key = canon(value)
        tok = self._by_canon.get(key)
        if tok is None:
            n = self._count.get(label, 0) + 1
            self._count[label] = n
            tok = f"[{label}_{n}]"
            self._by_canon[key] = tok
            self._values[tok] = value.strip()
            self._labels[tok] = label
        return tok

    def label_of(self, token: str) -> str | None:
        return self._labels.get(token)

    def value_of(self, token: str) -> str | None:
        return self._values.get(token)

    def values(self) -> list[str]:
        return list(self._values.values())

    def items(self) -> list[tuple[str, str, str]]:
        """(token, value, label) for every entry."""
        return [(t, v, self._labels[t]) for t, v in self._values.items()]

    def rehydrate(self, text: str, allow_labels: set[str] | None = None) -> str:
        """Put real values back. With allow_labels, only those labels come back."""
        def sub(m: re.Match) -> str:
            tok = m.group(0)
            if tok not in self._values:
                return tok
            if allow_labels is not None and self._labels[tok] not in allow_labels:
                return tok
            return self._values[tok]
        return TOKEN.sub(sub, text)

    def find_known(self, text: str) -> list[tuple[int, int, str]]:
        """Spans of values this vault already holds: (start, end, token).

        Catches a value said again later, written differently ("555 210 4491"
        vs "five five five, two one zero ..."), and first or last names alone.
        """
        hits: list[tuple[int, int, str]] = []
        digit_keys = {k[1:]: t for k, t in self._by_canon.items() if k.startswith("#")}
        if digit_keys:
            runs = [(m.start(), m.start() + len(m.group(0).rstrip(" ,.-/()+")), d)
                    for m in _NUMRUN.finditer(text) if (d := spoken_to_digits(m.group(0)))]
            # one run, or neighbouring runs joined ("555. Then 301. Then 6613."), forwards or backwards
            for i, _ in enumerate(runs):  # one run alone: also a part of a value ("210 4491")
                d = runs[i][2]
                tok = next((t for kd, t in digit_keys.items() if len(d) >= 6 and d in kd), None)
                if tok:
                    hits.append((runs[i][0], runs[i][1], tok))

            def digit_test(d: str) -> str | None:
                return next((t for kd, t in digit_keys.items() if len(d) >= 4 and spelled.holds_value(d, kd)), None)

            for i, j, tok in spelled.matches(runs, digit_test):
                hits += [(a, b, tok) for a, b, _ in runs[i:j + 1]]
        words: dict[str, str] = {}
        for key, tok in self._by_canon.items():
            if not key.startswith("#"):
                for w in key.split():
                    if len(w) >= spelled.MIN_WORD and w.isalpha():
                        words.setdefault(w, tok)
        if words:
            # spelled letter by letter or in the NATO alphabet, maybe split over sentences or reversed
            lruns = spelled.letter_runs(text)
            for i, j, tok in spelled.matches(lruns, lambda acc: next(
                    (t for w, t in words.items() if spelled.holds_value(acc, w)), None)):
                hits += [(a, b, tok) for a, b, _ in lruns[i:j + 1]]
            for a, b, rev in spelled.reversed_words(text):  # "losiram"
                if rev in words and rev not in fuzzy.COMMON:
                    hits.append((a, b, words[rev]))
        for key, tok in self._by_canon.items():
            if key.startswith("#"):
                continue
            words = key.split()
            if not words:
                continue
            pats = [(r"[\W_]+".join(map(re.escape, words)), re.I)]
            if self._labels.get(tok) == "NAME":
                for w in words:
                    if len(w) >= 4:
                        # an everyday word ("Mark", "Rose") counts as the name only when capitalised
                        pats.append((re.escape(w[0].upper() + w[1:]), 0) if w in fuzzy.COMMON else (re.escape(w), re.I))
            for p, flags in pats:
                for m in re.finditer(rf"(?<![A-Za-z0-9]){p}(?![A-Za-z0-9])", text, flags):
                    hits.append((m.start(), m.end(), tok))
        hits += fuzzy.find(text, self._loose_words())
        return hits

    def _loose_words(self) -> dict[str, str]:
        """Words of known names and places that may match by sound ("Il-Sabot" ~ Ilsabet)."""
        out: dict[str, str] = {}
        for tok, val in self._values.items():
            if self._labels[tok] in _LOOSE_LABELS:
                for w in fuzzy.secret_words(val):
                    if w not in fuzzy.COMMON:
                        out.setdefault(w, tok)
        return out

    # ---- persistence (encrypted only) ----
    def save(self, path: str | Path, key: bytes) -> None:
        data = json.dumps({"values": self._values, "labels": self._labels, "count": self._count}).encode()
        Path(path).write_bytes(seal(key, data, _AAD))

    @classmethod
    def load(cls, path: str | Path, key: bytes) -> Vault:
        data = json.loads(open_sealed(key, Path(path).read_bytes(), _AAD))
        v = cls()
        v._values, v._labels, v._count = data["values"], data["labels"], data["count"]
        v._by_canon = {canon(val): tok for tok, val in v._values.items()}
        return v
