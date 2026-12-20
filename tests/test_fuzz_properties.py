"""Property-based fuzz tests (Hypothesis): random text around fake values, random bytes, random forms.

The coverage-guided fuzzer (Atheris) is in fuzz/ and runs in the fuzz CI job; these run with every pytest.
"""

import time

import pytest
from cryptography.exceptions import InvalidTag
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from phizero import PHIGuard
from phizero.crypto import open_sealed, seal
from phizero.evals import _spoken_digits, fake_patients
from phizero.kokoro import plan_pieces, spell_digits, split_phonemes, split_sentences
from phizero.leakscan import Secret, scan_text, scan_text_detail
from phizero.rules import RULES, regex
from phizero.vault import TOKEN, Vault

from .conftest import make_policy

PATIENTS = fake_patients(3)
EVERYDAY = ["thanks", "my", "number", "is", "please", "call", "me", "on", "it's", "the", "and", "Tuesday", "at", "ten",
            "yes", "so", "that", "record", "okay", "um", "for", "a", "refill", "of", "lisinopril", "Riverside", "clinic"]
FAST = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])

words = st.lists(st.sampled_from(EVERYDAY), max_size=6).map(" ".join)


def _forms(label: str, value: str) -> list[str]:
    """The ways a caller (or STT) says a value that PHIZero claims to catch once it knows the value."""
    out = [value, value.upper(), value.lower()]
    digits = "".join(c for c in value if c.isdigit())
    if len(digits) >= 4:
        out += [" ".join(digits), "-".join(digits), _spoken_digits(digits), _spoken_digits(digits, 4)]
    if label == "NAME" and len(value) >= 4:
        out += ["-".join(value.upper()), " ".join(value.upper()), ". ".join(value.upper()) + "."]
    return out


def _values():
    for p in PATIENTS:
        yield "NAME", p.first
        yield "NAME", p.last
        yield "MRN", p.mrn
        yield "PHONE", p.phone
        yield "MEMBER_ID", p.member_id


VALUES = list(_values())


@pytest.fixture(scope="module")
def guard(detector):
    return PHIGuard(make_policy(), detector=detector)


@FAST
@given(i=st.integers(0, len(VALUES) - 1), form=st.integers(0, 8), before=words, after=words, n=st.integers(0, 10**6))
def test_a_known_value_never_reaches_the_llm_or_the_cloud_voice(guard, i, form, before, after, n):
    label, value = VALUES[i]
    forms = _forms(label, value)
    said = forms[form % len(forms)]
    s = guard.session(f"prop-{n}")
    s.remember(label, value)
    text = f"{before} {said} {after}".strip()
    out = s.mask(text, previous_turn="")
    assert scan_text_detail(out, [Secret(value, label)]) == {}, (text, out)
    r = s.for_tts(f"{before} {said} {after}.", "cloud-tts")
    if r.engine == "cloud-tts":
        assert scan_text(r.text, [Secret(value, label)]) == [], (text, r)
    guard.end_session(f"prop-{n}")


@FAST
@given(text=st.text(max_size=400))
def test_any_text_is_handled_without_errors(guard, text):
    s = guard.session("any")
    s.remember("NAME", "Marisol Quentaro")
    masked = s.mask(text)
    assert isinstance(masked, str)
    assert scan_text(masked, [Secret("Quentaro", "NAME")]) == []
    assert isinstance(guard.scrub(text), str)
    r = s.for_tts(text, "cloud-tts")
    assert r.engine in ("cloud-tts", "local-kokoro")
    if r.engine == "cloud-tts":
        assert scan_text(r.text, [Secret("Quentaro", "NAME")]) == []
    assert isinstance(s.unmask(masked), str)


@FAST
@given(text=st.text(alphabet=st.characters(codec="utf-8"), max_size=600))
def test_kokoro_text_helpers_keep_every_word(text):
    assert " ".join(plan_pieces(text)).split() == " ".join(split_sentences(text)).split()
    assert " ".join(split_sentences(text)).split() == text.split()
    assert all(p.strip() for p in plan_pieces(text))
    assert isinstance(spell_digits(text), str)
    assert all(len(x) <= 508 for x in split_phonemes(text))


@FAST
@given(data=st.binary(max_size=2048), aad=st.binary(max_size=64))
def test_sealed_data_opens_only_unchanged(data, aad):
    key = bytes(range(32))
    blob = seal(key, data, aad)
    assert open_sealed(key, blob, aad) == data
    bad = bytearray(blob)
    bad[-1] ^= 1
    with pytest.raises(InvalidTag):
        open_sealed(key, bytes(bad), aad)
    with pytest.raises((InvalidTag, ValueError)):
        open_sealed(key, blob, aad + b"x")


@FAST
@given(blob=st.binary(max_size=256))
def test_random_bytes_never_open(blob):
    with pytest.raises((InvalidTag, ValueError)):
        open_sealed(bytes(32), blob, b"phizero-vault-v1")


@FAST
@given(text=st.text(alphabet="0123456789 -,.abcdefghijklmnopqrstuvwxyzABCKJZRWX'", min_size=1, max_size=3000))
def test_shared_rules_regexes_finish_fast(text):
    """No rule backtracks for long on hostile input (ReDoS): each search over 3000 characters < 0.5 s."""
    pats = [regex(p["regex"]) for r in RULES["recognizers"] for p in r["patterns"]]
    pats += [regex(RULES[k]) for k in ("spoken_digits", "specific_date", "filler", "not_name_before", "slug")]
    pats += [regex(r[k]) for r in RULES["recognizers"] for k in ("not_if_before", "not_if_after") if k in r]
    for rx in pats:
        t = time.perf_counter()
        rx.findall(text)
        assert time.perf_counter() - t < 0.5, rx.pattern[:60]


@FAST
@given(text=st.text(max_size=300), label=st.sampled_from(["NAME", "PHONE", "AGE", "EMPLOYER", "PLATE"]),
       value=st.text(min_size=1, max_size=40))
def test_vault_tokens_are_stable_and_go_back(text, label, value):
    assume(value.strip())
    v = Vault()
    tok = v.token_for(label, value)
    assert TOKEN.fullmatch(tok) and v.token_for(label, value) == tok
    assert v.rehydrate(f"{text}{tok}").endswith(value.strip())
    assert isinstance(v.find_known(text), list)
