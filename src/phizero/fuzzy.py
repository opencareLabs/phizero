"""Sound-alike matching for names that speech-to-text garbles.

Whisper heard the fake name "Ilsabet Duvernoy" as "Il-Sabot" and as
"Il- Adouvernuy". Neither is an exact match, and the name finder misses both.
Here a heard word matches a known word when it is close in spelling
(rapidfuzz ratio >= HIGH), or fairly close (>= LOW) and it sounds the same
(same Metaphone or NYSIIS key, from jellyfish).

Kept low on false hits:
* known words need 4+ letters; shorter names only match exactly;
* a heard word that is a common English word (data/common_en.txt, 18k
  lower-case words from the Whisper/GPT-2 vocabulary) never matches;
* the lengths must be close.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import jellyfish
from rapidfuzz import fuzz, process

HIGH = 85.0
LOW = 75.0
MIN_LEN = 4
_VOWELS = "aeiou"
_WORD = re.compile(r"[A-Za-z]+")
# "Il-" or "Il- " glued before the match: a split-off piece of the same name.
_FRAGMENT = re.compile(r"(?<![A-Za-z])[A-Za-z]{1,3}-\s?$")
# Street words are not secret on their own.
_STREET = {"street", "avenue", "road", "lane", "drive", "boulevard", "court", "place", "terrace",
           "close", "crescent", "parkway", "highway", "square"}

COMMON: frozenset[str] = frozenset(
    (Path(__file__).parent / "data" / "common_en.txt").read_text(encoding="utf-8").split())
# Short words (under 4 letters, so not in COMMON) that are never part of a name.
STOP = frozenset({"my", "is", "it", "its", "im", "i", "am", "the", "a", "an", "and", "or", "of", "on", "in", "at",
                  "to", "for", "yes", "no", "hi", "hey", "so", "um", "uh", "ok", "me", "you", "we", "be", "s", "m",
                  "by", "via", "per", "as", "but", "not", "his", "her", "our", "are", "was", "has", "had", "did",
                  "do", "can", "may", "will", "all", "any", "new", "now", "see", "get", "got", "set", "up"})


@lru_cache(maxsize=8192)
def _keys(w: str) -> tuple[str, str]:
    return jellyfish.metaphone(w), jellyfish.nysiis(w)


def secret_words(value: str) -> list[str]:
    """The words of a known value that may be matched loosely."""
    return [w for w in (x.lower() for x in _WORD.findall(value))
            if len(w) >= MIN_LEN and w not in _STREET]


def score(heard: str, known: str) -> float:
    """0 when not alike, else the spelling score (0-100). Both lower-case letters only."""
    if len(known) < MIN_LEN or heard in COMMON:
        return 0.0
    cands = [heard]
    if len(heard) > MIN_LEN and heard[0] in _VOWELS:
        cands.append(heard[1:])  # "Adouvernuy": a sound glued on in front
    best = 0.0
    for c in cands:
        if len(c) < MIN_LEN or abs(len(c) - len(known)) > max(2, len(known) // 3):
            continue
        r = fuzz.ratio(c, known)
        if r >= HIGH or (r >= LOW and (_keys(c)[0] == _keys(known)[0] or _keys(c)[1] == _keys(known)[1])):
            best = max(best, r)
    return best


def similar(heard: str, known: str) -> bool:
    return score(heard.lower(), known.lower()) > 0


def candidates(text: str) -> list[tuple[int, int, str]]:
    """(start, end, lower-case letters) for each heard word, plus pairs split by a hyphen or
    a short piece ("Il-Sabot" -> "ilsabot", "Ilsa bet" -> "ilsabet")."""
    words = [(m.start(), m.end(), m.group(0).lower()) for m in _WORD.finditer(text)]
    out = [w for w in words if len(w[2]) >= MIN_LEN]
    for (a, b, x), (c, d, y) in zip(words, words[1:], strict=False):
        gap = text[b:c]
        if x in STOP or y in STOP:
            continue  # "Quentaro on" is not one garbled word ("quentaroon")
        if re.fullmatch(r"-\s?|\s", gap) and (gap.startswith("-") or min(len(x), len(y)) <= 4):
            out.append((a, d, x + y))
    return out


def find(text: str, known: dict[str, str]) -> list[tuple[int, int, str]]:
    """Spans in text that equal or sound like a known word: (start, end, known[word])."""
    if not known:
        return []
    hits = []
    keys = list(known)
    for a, b, w in candidates(text):
        best, val = 0.0, None
        # quick spelling pre-filter (C speed); leading-vowel drop is checked in score()
        near = {k for k, _, _ in process.extract(w, keys, scorer=fuzz.ratio, score_cutoff=LOW - 10, limit=5)}
        if len(w) > MIN_LEN and w[0] in _VOWELS:
            near |= {k for k, _, _ in process.extract(w[1:], keys, scorer=fuzz.ratio, score_cutoff=LOW, limit=5)}
        for k in near:
            v = known[k]
            s = score(w, k)
            if s > best:
                best, val = s, v
        if val is not None:
            m = _FRAGMENT.search(text, 0, a)
            hits.append((m.start() if m else a, b, val))
    return hits
