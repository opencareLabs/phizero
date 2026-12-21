"""Token vault: real value <-> stable token, per session.

The LLM sees "[PHONE_1]". The vault puts the real number back afterwards.
The same value always gets the same token in one session, so the LLM can
refer to it ("I will call [PHONE_1]").
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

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


@dataclass(frozen=True)
class VaultEntry:
    """One vault entry: the token the LLM sees, the real value, its label."""

    token: str
    value: str
    label: str


class VaultStore(Protocol):
    """Where vault entries live. The default, InMemoryVaultStore, keeps them in this process.
    When several copies of an app serve the same calls (behind a load balancer), give every copy
    the same shared store (phizero.redis_store.RedisVaultStore), so a token made by one copy is
    put back by another. Same design as IVaultStore in phizero-dotnet."""

    def token_for(self, session_id: str, label: str, canon: str, value: str) -> VaultEntry:
        """The entry for this value in this session: the one already made for the same canon
        form, or a new one with the next number for label. Atomic across every copy."""

    def entries(self, session_id: str) -> list[VaultEntry]:
        """Every entry of the session, oldest first."""

    def purge(self, session_id: str) -> None:
        """Forget the session (PHIGuard.end_session calls it)."""


class InMemoryVaultStore:
    """Vault entries in this process (the default store)."""

    def __init__(self) -> None:
        self._sessions: dict[str, tuple[dict[str, VaultEntry], list[VaultEntry], dict[str, int]]] = {}
        self._lock = threading.Lock()

    def token_for(self, session_id: str, label: str, canon: str, value: str) -> VaultEntry:
        with self._lock:
            by_canon, entries, count = self._sessions.setdefault(session_id, ({}, [], {}))
            e = by_canon.get(canon)
            if e is None:
                count[label] = n = count.get(label, 0) + 1
                e = by_canon[canon] = VaultEntry(f"[{label}_{n}]", value, label)
                entries.append(e)
            return e

    def entries(self, session_id: str) -> list[VaultEntry]:
        with self._lock:
            s = self._sessions.get(session_id)
            return list(s[1]) if s else []

    def purge(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def _restore(self, session_id: str, entries: list[VaultEntry], count: dict[str, int]) -> None:
        with self._lock:
            self._sessions[session_id] = ({canon(e.value): e for e in entries}, list(entries), dict(count))


class Vault:
    """The vault of one session, kept in a store (in this process by default)."""

    def __init__(self, store: VaultStore | None = None, session_id: str = "vault") -> None:
        self._store = store if store is not None else InMemoryVaultStore()
        self._session = session_id
        # Entries never change once made, so this copy keeps the ones it has seen; find_known and
        # items read the store each time, so tokens made by another copy of the app are seen too.
        self._by_token: dict[str, VaultEntry] = {}
        self._by_canon: dict[str, str] = {}
        self._lock = threading.Lock()

    def _entries(self) -> list[VaultEntry]:
        all_ = self._store.entries(self._session)
        with self._lock:
            for e in all_:
                self._by_token[e.token] = e
                self._by_canon.setdefault(canon(e.value), e.token)
        return all_

    def _entry(self, token: str) -> VaultEntry | None:
        with self._lock:
            e = self._by_token.get(token)
        if e is not None or not TOKEN.fullmatch(token):
            return e
        self._entries()  # made by another copy since this one last looked?
        with self._lock:
            return self._by_token.get(token)

    def __len__(self) -> int:
        return len(self._entries())

    def token_for(self, label: str, value: str) -> str:
        key = canon(value)
        with self._lock:
            tok = self._by_canon.get(key)
        if tok is not None:
            return tok
        e = self._store.token_for(self._session, label, key, value.strip())  # atomic in the store
        with self._lock:
            self._by_token[e.token] = e
            self._by_canon.setdefault(key, e.token)
        return e.token

    def label_of(self, token: str) -> str | None:
        e = self._entry(token)
        return e.label if e else None

    def value_of(self, token: str) -> str | None:
        e = self._entry(token)
        return e.value if e else None

    def values(self) -> list[str]:
        return [e.value for e in self._entries()]

    def items(self) -> list[tuple[str, str, str]]:
        """(token, value, label) for every entry."""
        return [(e.token, e.value, e.label) for e in self._entries()]

    def rehydrate(self, text: str, allow_labels: set[str] | None = None) -> str:
        """Put real values back. With allow_labels, only those labels come back.
        A SECRET (v0.8) comes back only when allow_labels names it (a tool whose allow_phi lists SECRET)."""
        def sub(m: re.Match) -> str:
            e = self._entry(m.group(0))
            if e is None or (allow_labels is not None and e.label not in allow_labels) \
                    or (e.label == "SECRET" and allow_labels is None):
                return m.group(0)
            return e.value
        return TOKEN.sub(sub, text)

    def find_known(self, text: str) -> list[tuple[int, int, str]]:
        """Spans of values this vault already holds: (start, end, token).

        Catches a value said again later, written differently ("555 210 4491"
        vs "five five five, two one zero ..."), and first or last names alone.
        """
        hits: list[tuple[int, int, str]] = []
        entries = self._entries()
        by_canon: dict[str, str] = {}
        for e in entries:
            by_canon.setdefault(canon(e.value), e.token)
        labels = {e.token: e.label for e in entries}
        digit_keys = {k[1:]: t for k, t in by_canon.items() if k.startswith("#")}
        if digit_keys:
            runs = [(m.start(), m.start() + len(m.group(0).rstrip(" ,.-/()+")), d)
                    for m in _NUMRUN.finditer(text) if (d := spoken_to_digits(m.group(0)))]
            # one run, or neighbouring runs joined ("555. Then 301. Then 6613."), forwards or backwards
            for i, _ in enumerate(runs):  # one run alone: also a part of a value ("210 4491")
                d = runs[i][2]
                tok = next((t for kd, t in digit_keys.items() if len(d) >= 6 and d in kd), None)
                # v0.7: a short value the vault learned (a piece of a number split across phone turns) said again
                tok = tok or next((t for kd, t in digit_keys.items() if len(d) >= 2 and d == kd), None)
                if tok:
                    hits.append((runs[i][0], runs[i][1], tok))

            def digit_test(d: str) -> str | None:
                return next((t for kd, t in digit_keys.items() if len(d) >= 4 and spelled.holds_value(d, kd)), None)

            for i, j, tok in spelled.matches(runs, digit_test):
                hits += [(a, b, tok) for a, b, _ in runs[i:j + 1]]
        words: dict[str, str] = {}
        for key, tok in by_canon.items():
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
        for key, tok in by_canon.items():
            if key.startswith("#"):
                continue
            words = key.split()
            if not words:
                continue
            pats = [(r"[\W_]+".join(map(re.escape, words)), re.I)]
            if labels.get(tok) == "NAME":
                for w in words:
                    if len(w) >= 4:
                        # an everyday word ("Mark", "Rose") counts as the name only when capitalised
                        pats.append((re.escape(w[0].upper() + w[1:]), 0) if w in fuzzy.COMMON else (re.escape(w), re.I))
            for p, flags in pats:
                for m in re.finditer(rf"(?<![A-Za-z0-9]){p}(?![A-Za-z0-9])", text, flags):
                    hits.append((m.start(), m.end(), tok))
        hits += fuzzy.find(text, _loose_words(entries))
        return hits

    # ---- persistence (encrypted only) ----
    def save(self, path: str | Path, key: bytes) -> None:
        entries = self._entries()
        count: dict[str, int] = {}
        for e in entries:
            count[e.label] = max(count.get(e.label, 0), int(TOKEN.fullmatch(e.token).group(2)))
        data = json.dumps({"values": {e.token: e.value for e in entries},
                           "labels": {e.token: e.label for e in entries}, "count": count}).encode()
        Path(path).write_bytes(seal(key, data, _AAD))

    @classmethod
    def load(cls, path: str | Path, key: bytes) -> Vault:
        data = json.loads(open_sealed(key, Path(path).read_bytes(), _AAD))
        store = InMemoryVaultStore()
        store._restore("vault", [VaultEntry(t, v, data["labels"][t]) for t, v in data["values"].items()], data["count"])
        return cls(store, "vault")


def _loose_words(entries: list[VaultEntry]) -> dict[str, str]:
    """Words of known names and places that may match by sound ("Il-Sabot" ~ Ilsabet)."""
    out: dict[str, str] = {}
    for e in entries:
        if e.label in _LOOSE_LABELS:
            for w in fuzzy.secret_words(e.value):
                if w not in fuzzy.COMMON:
                    out.setdefault(w, e.token)
    return out
