"""Part 1: the LLM hop gets tokens, never PHI, and real values come back after."""

import pytest
from cryptography.exceptions import InvalidTag
from presidio_analyzer import AnalyzerEngine

from phizero.crypto import decode_key, generate_key
from phizero.evals import SCRIPTS, fake_patients
from phizero.leakscan import scan_text
from phizero.vault import Vault


def _llm_input(turns, session=None):
    """What an LLM would receive for a whole call, with or without the guard."""
    lines = []
    for agent, caller in turns:
        if session:
            session.note_agent_turn(agent)
            caller = session.mask(caller)
        lines.append(f"AGENT: {agent}\nCALLER: {caller}")
    return "\n".join(lines)


@pytest.mark.parametrize("kind", SCRIPTS)
def test_no_phi_reaches_llm(guard, kind):
    for i, p in enumerate(fake_patients(3)):
        turns = p.script(kind)
        caller_text = " ".join(c for _, c in turns)
        secrets = [s for s in p.secrets() if scan_text(caller_text, [s])]
        assert secrets, "script must carry PHI"
        raw = _llm_input(turns)
        assert len(scan_text(raw, secrets)) == len(secrets)  # without the guard: every value leaks
        masked = _llm_input(turns, guard.session(f"{kind}-{i}"))
        assert scan_text(masked, secrets) == []  # with the guard: none


def test_tokens_are_reversible_and_stable(guard):
    s = guard.session("c1")
    s.note_agent_turn("Who am I speaking with?")
    a = s.mask("Hi, this is Marisol Quentaro.")
    s.note_agent_turn("What is the best number to call you back on?")
    b = s.mask("Five five five, two one zero, four four nine one.")
    c = s.mask("Marisol again, the number is 555 210 4491.")
    assert "[NAME_1]" in a and "[PHONE_1]" in b
    assert "[NAME_1]" in c and "[PHONE_1]" in c  # same value, same token, even written differently
    back = s.unmask("Thanks [NAME_1], I will call [PHONE_1].")
    assert "Marisol Quentaro" in back and "five five five" in back.lower()


def test_previous_turn_context_catches_spoken_record_number(guard):
    answer = "Four four seven, two nine one, eight three."
    plain = AnalyzerEngine().analyze(text=answer, language="en")
    assert not plain, "Presidio default finds nothing here (presidio#2315)"
    s = guard.session("ctx")
    s.note_agent_turn("And your medical record number, please?")
    assert s.mask(answer) == "[MRN_1]."


def test_harmless_context_kept(guard):
    s = guard.session("keep")
    s.note_agent_turn("What would you like to know?")
    out = s.mask("I had an A1C test last week and I'm on metformin.")
    assert "last week" in out and "metformin" in out


def test_vault_encrypted_at_rest(tmp_path):
    v = Vault()
    v.token_for("PHONE", "555 210 4491")
    key = decode_key(generate_key())
    p = tmp_path / "vault.phz"
    v.save(p, key)
    assert b"4491" not in p.read_bytes()
    assert Vault.load(p, key).rehydrate("[PHONE_1]") == "555 210 4491"
    with pytest.raises(InvalidTag):
        Vault.load(p, decode_key(generate_key()))
