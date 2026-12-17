"""local-kokoro: the default local TTS for sentences with PHI; local-piper still works when chosen."""

import io
import os
import re
import time
import wave
from pathlib import Path

import numpy as np
import pytest
import yaml

from phizero import PHIGuard
from phizero.evals import SCRIPTS, fake_patients
from phizero.kokoro import KokoroVoice, plan_pieces, spell_digits, split_phonemes, split_sentences
from phizero.leakscan import scan_text
from phizero.policy import DEFAULT_LOCAL_TTS, load_policy

from .conftest import BASE, make_policy

ROOT = Path(__file__).parents[1]
TOKEN = re.compile(r"\[[A-Z_]+_\d+\]")
KOKORO_DIR = os.environ.get("PHIZERO_KOKORO_DIR")  # folder with the files in phizero.kokoro.MODEL_FILES


def test_default_local_engine_is_kokoro():
    assert DEFAULT_LOCAL_TTS == "local-kokoro"
    ex = load_policy(ROOT / "examples" / "policy.yaml")
    assert ex.local_tts == "local-kokoro" and ex.engine("local-kokoro").phi_allowed
    assert ex.check_consistency() == []
    # Unset local_tts picks local-kokoro when the policy lists it.
    pol = make_policy(local_tts=None)
    assert pol.local_tts == "local-kokoro" and pol.check_consistency() == []


def test_unset_local_tts_without_kokoro_engine_still_fails_loudly():
    engines = [e for e in BASE["engines"] if e["name"] != "local-kokoro"]
    pol = make_policy(engines=engines, local_tts=None)
    assert pol.local_tts is None
    assert any("local_tts is not set" in p and "local-kokoro" in p for p in pol.check_consistency())


def test_piper_still_works_when_chosen(detector):
    engines = [*BASE["engines"], {"name": "local-piper", "kind": "tts", "phi_allowed": True}]
    pol = make_policy(engines=engines, local_tts="local-piper")
    assert pol.check_consistency() == []
    s = PHIGuard(pol, detector=detector).session("piper")
    s.note_agent_turn("Who am I speaking with?")
    s.mask("This is Marisol Quentaro.")
    r = s.for_tts("Thanks [NAME_1], see you Tuesday.", "cloud-tts")
    assert (r.engine, r.action) == ("local-piper", "routed") and "Marisol Quentaro" in r.text
    # The shared spec policy names local-piper and stays valid.
    assert load_policy(ROOT / "spec" / "test-policy.yaml").check_consistency() == []


def test_zero_of_18_details_reach_a_cloud_hop_with_kokoro(guard):
    """3 fake patients x 6 details. Cloud hops: the LLM input and the cloud TTS. Worst case: the
    model repeats every token it got, and once says a real name it should not know."""
    patients = fake_patients(3)
    secrets = [s for p in patients for s in p.secrets()]
    assert len(secrets) == 18
    cloud, local = [], []
    for i, p in enumerate(patients):
        for kind in SCRIPTS:
            s = guard.session(f"k-{kind}-{i}")
            masked = []
            for agent, caller in p.script(kind):
                s.note_agent_turn(agent)
                masked.append(s.mask(caller))
            cloud.extend(masked)  # what the cloud LLM receives
            tokens = sorted(set(TOKEN.findall(" ".join(masked))))
            reply = [f"I have {t} on file." for t in tokens] + [f"Thanks {p.first}, you are all set.", "See you Tuesday."]
            for sentence in reply:
                r = s.for_tts(sentence, "cloud-tts")
                (local if r.engine == "local-kokoro" else cloud).append(r.text)
                assert r.engine in ("local-kokoro", "cloud-tts")
    assert scan_text("\n".join(cloud), secrets) == []  # 0 of 18
    assert sorted(scan_text("\n".join(local), secrets)) == list(range(18))  # the caller still hears all 18, locally
    assert "See you Tuesday." in cloud  # clean sentences still use the cloud voice


@pytest.mark.parametrize(("text", "want"), [
    ("Call 555 301 6613 now.", "Call 5 5 5 3 0 1 6 6 1 3 now."),
    ("Call (555) 301-6613.", "Call 5 5 5 3 0 1 6 6 1 3."),
    ("MRN 01815908, member ZX860913909.", "MRN 0 1 8 1 5 9 0 8, member ZX8 6 0 9 1 3 9 0 9."),
    ("Born 1960, at 10:30, room 12.", "Born 1960, at 10:30, room 12."),
    ("", ""),
])
def test_spell_digits(text, want):
    assert spell_digits(text) == want


def test_split_sentences_and_long_phonemes():
    assert split_sentences("") == [] and split_sentences("   ") == []
    assert split_sentences("Hi there. You are booked! Bye") == ["Hi there.", "You are booked!", "Bye"]
    # Long sentences split at commas (first audio sooner); a short tail stays with its clause.
    assert split_sentences("Your member ID is ZX860913909, and your address is 21 Larkspur Lane, Dayton.") == [
        "Your member ID is ZX860913909,", "and your address is 21 Larkspur Lane, Dayton."]
    assert split_sentences("Yes, ok, fine.") == ["Yes, ok, fine."]
    long = " ".join(["wˈʌn"] * 300)
    parts = split_phonemes(long)
    assert len(parts) > 1 and all(len(x) <= 508 for x in parts) and " ".join(parts) == long
    assert all(len(x) <= 508 for x in split_phonemes("a" * 2000))  # no space to cut at


def test_plan_pieces_short_first_piece_then_growing():
    assert plan_pieces("") == [] and plan_pieces("  ") == []
    assert plan_pieces("Thanks.") == ["Thanks."] and plan_pieces("Thanks Marisol.") == ["Thanks Marisol."]
    p = plan_pieces("Thanks Marisol Quentaro, you are booked for Tuesday at ten. See you then.")
    assert p[0] == "Thanks Marisol" and p[-1] == "See you then."
    assert " ".join(p) == "Thanks Marisol Quentaro, you are booked for Tuesday at ten. See you then."
    # Digits count as spoken: "01815908" is 8 spoken digits, so it is not glued to the first word.
    assert plan_pieces("MRN 01815908 is on file for you.")[0] == "MRN 01815908"
    long = plan_pieces("I have your medical record number as 01815908 and your member ID on file today.")
    assert long[0] == "I have your" and len(long) == 4 and len(long[1]) < len(long[2])
    assert all(len(x) for x in long)


class _FakeVoice(KokoroVoice):
    """KokoroVoice without the model: one 'sample' per character, 50 ms of work per piece."""

    def __init__(self):
        super().__init__(session=None, vocab={}, style=np.zeros((1, 256), np.float32), g2p=None)
        self.spoken = []

    def phonemize(self, text):
        return text

    def _speak(self, ps):
        time.sleep(0.05)
        self.spoken.append(ps)
        return np.ones(len(ps), np.float32)


def test_stream_yields_first_piece_early_and_stops_when_closed():
    v = _FakeVoice()
    text = "Thanks Marisol Quentaro, you are booked for Tuesday at ten. Bring your card. See you then."
    it = v.stream(text)
    first = next(it)
    assert first.size == len("Thanks Marisol")
    it.close()
    time.sleep(0.2)
    assert len(v.spoken) < len(plan_pieces(text))  # the thread stopped; not every piece was rendered
    v2 = _FakeVoice()
    whole = np.concatenate(list(v2.stream(text)))
    assert whole.size == sum(len(p) for p in plan_pieces(text))
    assert v2.synthesize(text).size == sum(len(p) for p in split_sentences(text))  # whole sentences


def test_stream_passes_errors_to_the_caller():
    class Broken(_FakeVoice):
        def _speak(self, ps):
            raise RuntimeError("model failed")

    with pytest.raises(RuntimeError, match="model failed"):
        list(Broken().stream("Thanks Marisol Quentaro, see you."))


@pytest.fixture(scope="module")
def kokoro():
    if not KOKORO_DIR:
        pytest.skip("set PHIZERO_KOKORO_DIR to the Kokoro model folder to run the real-audio tests")
    from phizero.kokoro import KokoroVoice

    return KokoroVoice.load(KOKORO_DIR, spacy_model=os.environ.get("PHIZERO_TEST_SPACY_MODEL", "en_core_web_lg"))


def test_kokoro_speaks_names_numbers_and_edge_cases(kokoro):
    ps = kokoro.phonemize("Thanks Marisol Quentaro, your MRN is 01815908.")
    assert "?" not in ps and "mˈɛɹəsɔl" in ps  # unknown names go to the BART fallback, not dropped
    assert kokoro.synthesize("").size == 0 and kokoro.synthesize("   ").size == 0
    short = kokoro.synthesize("Thanks Marisol.")
    assert short.size > 0.3 * kokoro.sample_rate and abs(short).max() <= 1.5
    long = kokoro.synthesize(" ".join(["Please bring your insurance card and a list of your medicines."] * 12))
    assert long.size > 20 * kokoro.sample_rate  # past one 510-token window, still whole
    it = kokoro.stream("Thanks Marisol Quentaro, you are booked for Tuesday at ten.")
    first = next(it)
    assert 0.3 * kokoro.sample_rate < first.size < 2.5 * kokoro.sample_rate  # "Thanks Marisol" only
    assert sum(a.size for a in it) > 2 * kokoro.sample_rate
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        kokoro.synthesize_wav("Call 555 301 6613.", w)
    buf.seek(0)
    with wave.open(buf) as r:
        assert (r.getframerate(), r.getnchannels(), r.getsampwidth()) == (24000, 1, 2) and r.getnframes() > 0


def test_spec_patients_file_matches_evals():
    # The routing test above uses the same fake patients as spec/fake-patients.yaml.
    spec = yaml.safe_load((ROOT / "spec" / "fake-patients.yaml").read_text(encoding="utf-8"))["patients"][:3]
    assert [p["name"] for p in spec] == [p.name for p in fake_patients(3)]
