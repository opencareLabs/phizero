"""Part 2: text with PHI never reaches a TTS (or STT) engine that is not allowed PHI."""

from phizero import PHIGuard
from phizero.leakscan import Secret, scan_text

from .conftest import make_policy

REPLY = "Thanks [NAME_1], we will call you back on [PHONE_1]."


def _session(guard):
    s = guard.session("tts")
    s.note_agent_turn("Who am I speaking with?")
    s.mask("This is Marisol Quentaro.")
    s.note_agent_turn("Best number to call you back on?")
    s.mask("Five five five, two one zero, four four nine one.")
    return s


SECRETS = [Secret("Quentaro", "NAME"), Secret("5552104491", "PHONE")]


def test_without_guard_cloud_tts_gets_phi(guard):
    s = _session(guard)
    naive = s.unmask(REPLY)  # what a pipeline does if it just rehydrates
    assert len(scan_text(naive, SECRETS)) == 2


def test_route_local(guard):
    r = _session(guard).for_tts(REPLY, "cloud-tts")
    assert r.engine == "local-kokoro" and r.action == "routed"
    assert len(scan_text(r.text, SECRETS)) == 2  # the caller still hears their own details


def test_block_speaks_neutral_words(detector):
    g = PHIGuard(make_policy(tts_on_phi="block", local_tts=None), detector=detector)
    r = _session(g).for_tts(REPLY, "cloud-tts")
    assert r.engine == "cloud-tts" and r.action == "blocked"
    assert scan_text(r.text, SECRETS) == [] and "[" not in r.text
    assert "the number on file" in r.text


def test_raw_phi_from_llm_is_caught(guard):
    r = _session(guard).for_tts("Calling 555 210 4491 now.", "cloud-tts")
    assert r.engine == "local-kokoro"


def test_clean_text_goes_to_cloud(guard):
    r = _session(guard).for_tts("You are booked for Tuesday at ten.", "cloud-tts")
    assert r.engine == "cloud-tts" and r.action == "clean"


def test_policy_refuses_stt_without_phi_allowed():
    pol = make_policy(engines=[{"name": "cloud-stt", "kind": "stt"}, {"name": "local-kokoro", "kind": "tts", "phi_allowed": True}])
    assert any("stt engine 'cloud-stt'" in p for p in pol.check_consistency())
    assert make_policy().check_consistency() == []
