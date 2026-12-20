"""Coverage-guided fuzzing of PHIZero's text and crypto code with Atheris (libFuzzer for Python).

    pip install -e . atheris
    python fuzz/fuzz_phizero.py -max_total_time=120 corpus/     # corpus/: a copy of fuzz/seeds/

Each input picks one target by its first byte. A target fails (and libFuzzer saves the input) on any
exception it does not expect, or when a check below does not hold. No model is loaded (no spaCy, no NER):
the targets are the parts that read untrusted text or bytes without one. Fake values only.
"""

import sys
import time

import atheris

with atheris.instrument_imports():
    from cryptography.exceptions import InvalidTag

    from phizero import spelled
    from phizero.crypto import open_sealed, seal
    from phizero.kokoro import plan_pieces, spell_digits, split_phonemes, split_sentences
    from phizero.leakscan import Secret, scan_text_detail
    from phizero.rules import RULES, regex
    from phizero.vault import TOKEN, Vault, canon

KEY = bytes(range(32))
AAD = b"phizero-vault-v1"
SECRETS = [Secret("Marisol", "NAME"), Secret("Quentaro", "NAME"), Secret("01815908", "MRN"),
           Secret("5553016613", "PHONE"), Secret("ZX860913909", "MEMBER_ID")]
PATTERNS = [regex(p["regex"]) for r in RULES["recognizers"] for p in r["patterns"]]
PATTERNS += [regex(RULES[k]) for k in ("spoken_digits", "specific_date", "filler", "not_name_before", "slug")]
PATTERNS += [regex(r[k]) for r in RULES["recognizers"] for k in ("not_if_before", "not_if_after") if k in r]


def _vault() -> Vault:
    v = Vault()
    for s in SECRETS:
        v.token_for(s.label, s.value)
    v.token_for("EMPLOYER", "Quillon Freight")
    v.token_for("PLATE", "KJ51 ZRW")
    return v


VAULT = _vault()


def known(text: str) -> None:
    for a, b, tok in VAULT.find_known(text):
        assert 0 <= a < b <= len(text), (a, b)
        assert VAULT.value_of(tok) is not None
    back = VAULT.rehydrate(text)
    assert isinstance(back, str)
    canon(text)


def leakscan(text: str) -> None:
    for i, how in scan_text_detail(text, SECRETS).items():
        assert 0 <= i < len(SECRETS) and isinstance(how, str)


def spelled_forms(text: str) -> None:
    runs = spelled.letter_runs(text)
    for r in runs:
        assert 0 <= r[0] <= r[1] <= len(text)
    spelled.reversed_words(text)
    spelled.matches(runs, lambda acc: None)


def kokoro_text(text: str) -> None:
    assert " ".join(plan_pieces(text)).split() == text.split()
    assert " ".join(split_sentences(text)).split() == text.split()
    spell_digits(text)
    assert all(len(x) <= 508 for x in split_phonemes(text))


def rules(text: str) -> None:
    for rx in PATTERNS:
        t = time.perf_counter()
        rx.findall(text)
        assert time.perf_counter() - t < 1.0, f"slow rule (ReDoS?): {rx.pattern[:60]}"


def crypto(data: bytes) -> None:
    try:
        open_sealed(KEY, data, AAD)
    except (InvalidTag, ValueError):
        pass
    assert open_sealed(KEY, seal(KEY, data, AAD), AAD) == data


TEXT_TARGETS = [known, leakscan, spelled_forms, kokoro_text, rules]


def TestOneInput(data: bytes) -> None:
    if not data:
        return
    pick, rest = data[0], data[1:]
    if pick % (len(TEXT_TARGETS) + 1) == len(TEXT_TARGETS):
        crypto(rest)
        return
    fdp = atheris.FuzzedDataProvider(rest)
    text = fdp.ConsumeUnicodeNoSurrogates(4096)
    TEXT_TARGETS[pick % (len(TEXT_TARGETS) + 1)](text)
    TOKEN.findall(text)


def main() -> None:
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
