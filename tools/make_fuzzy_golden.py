"""Write spec/fuzzy-golden.json: phonetic keys and sound-alike scores from the Python package
(jellyfish + rapidfuzz), so the .NET port (opencareLabs/phizero-dotnet) can be checked against them word for word.

    python tools/make_fuzzy_golden.py
"""

from __future__ import annotations

import json
from pathlib import Path

import jellyfish
from rapidfuzz import fuzz

from phizero import fuzzy
from phizero.evals import _FIRST, _LAST, _STREETS, _TOWNS

OUT = Path(__file__).resolve().parents[1] / "spec" / "fuzzy-golden.json"
HEARD = ["ilsabot", "adouvernuy", "douvernoy", "ilsabet", "duvernoi", "marisole", "quentarro", "kwentaro", "tobyas",
         "lindquar", "okafremy", "brannock", "zelmani", "haldracker", "moravek", "thistlewud", "perin", "zophia",
         "kaelan", "nadeera", "ewen", "leasel", "larkspurr", "daytun", "harogate", "milbrook", "phillip", "knight",
         "schmidt", "macdonald", "kathleen", "xavier", "ghislaine", "thompson", "christian", "wright", "aesop"]


def main() -> None:
    common = sorted(fuzzy.COMMON)
    words = sorted({w.lower() for w in _FIRST + _LAST + _TOWNS + [s.split()[0] for s in _STREETS]} | set(HEARD)
                   | set(common[::9]))
    keys = {w: [jellyfish.metaphone(w), jellyfish.nysiis(w)] for w in words}
    known = sorted({w.lower() for w in _FIRST + _LAST + _TOWNS})
    pairs = []
    for h in HEARD + common[::97]:
        for k in known:
            pairs.append([h, k, round(fuzz.ratio(h, k), 6), round(fuzzy.score(h, k), 6)])
    OUT.write_text(json.dumps({"about": "jellyfish metaphone/nysiis keys and phizero.fuzzy scores (Python reference)",
                               "keys": keys, "pairs": pairs}, indent=0), encoding="utf-8", newline="\n")
    print(f"wrote {OUT}: {len(keys)} words, {len(pairs)} pairs")


if __name__ == "__main__":
    main()
