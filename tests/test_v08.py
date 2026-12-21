"""v0.8: card, PIN and secret rules, never speak a token, read-back gate, memory hop, vendor map inputs.

The shared rule cases are in spec/cases/cards-secrets.yaml (both packages run them). These are the
Python-only checks: policy settings, the read-back eval counts, tools, memory and a multi-step tool loop.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from phizero import PHIBlocked, PHIGuard
from phizero.evals import readback_evals
from phizero.leakscan import Secret, scan_text
from phizero.policy import Policy

from .conftest import BASE, make_policy

SPEC = Path(__file__).resolve().parents[1] / "spec"


def test_mask_events_name_the_engine(guard):
    s = guard.session("v08-engine")
    s.mask("My name is Marisol Quentaro.", previous_turn="", engine="cloud-llm")
    ev = [e for e in guard.ledger.events if e.action == "masked"][-1]
    assert ev.engine == "cloud-llm"
    assert ev.labels  # labels only, never values


def test_observability_and_memory_kinds_are_accepted():
    pol = make_policy(engines=BASE["engines"] + [
        {"name": "sentry", "kind": "observability", "vendor": "sentry"},
        {"name": "vector-db", "kind": "memory"},
    ])
    assert pol.engine("sentry").kind == "observability"
    assert pol.engine("vector-db").kind == "memory"


def test_new_settings_are_off_by_default_and_checked():
    pol = make_policy()
    assert pol.read_back.enabled is False and pol.read_back.labels == ["DOB", "ADDRESS", "MRN", "MEMBER_ID"]
    assert pol.memory.allow_labels == [] and pol.tools["book_appointment"].id_args == []
    with pytest.raises(ValueError):
        make_policy(memory={"allow_labels": ["SECRET"]})
    with pytest.raises(ValueError):
        make_policy(read_back={"enabled": True, "partial_chars": 9})
    with pytest.raises(ValueError):
        Policy.model_validate({**BASE, "read_back": {"enable": True}})  # a typo cannot switch it off


# ---- A1: a secret is never put back and never spoken ----

def test_secret_goes_only_to_a_tool_that_names_it(detector):
    g = PHIGuard(make_policy(tools={"verify_pin": {"allow_phi": ["SECRET"]}, "send_sms": {"allow_phi": []}}),
                 detector=detector)
    s = g.session("pin")
    s.note_agent_turn("What's your PIN?")
    masked = s.mask("It's 4990.")
    assert "4990" not in masked and "[SECRET_1]" in masked
    assert s.unmask(masked) == masked  # never put back into text
    assert s.tool_args("verify_pin", {"pin": "[SECRET_1]"}) == {"pin": "4990"}
    assert s.tool_args("send_sms", {"body": "[SECRET_1]"}) == {"body": "[SECRET_1]"}
    for engine in ("cloud-tts", "local-kokoro"):
        r = s.for_tts("Your PIN [SECRET_1] is saved.", engine)
        assert "4990" not in r.text and "that code" in r.text


# ---- A3: never speak a token the call did not issue ----

def test_unknown_tokens_are_logged_by_label_not_value(guard):
    s = guard.session("tok")
    s.mask("My name is Marisol Quentaro.", previous_turn="")
    r = s.for_tts("Bye [NAME_7] and NAME_1 and [PHONE].", "cloud-tts")
    assert r.text == "Bye that detail and that detail and that detail."
    ev = [e for e in guard.ledger.events if e.action == "unknown_token"][-1]
    assert ev.labels == {"NAME": 2, "PHONE": 1}
    assert s.for_tts("Use [STEP_2], [OPTION_1] or [Name_1].", "cloud-tts").text == "Use [STEP_2], [OPTION_1] or [Name_1]."


# ---- N1: the read-back gate, with the fake-caller scripts ----

def _factory(detector, **over):
    return lambda: PHIGuard(make_policy(**over), detector=detector)


def test_readback_evals_gate_on_and_off(detector):
    scripts = yaml.safe_load((SPEC / "readback-evals.yaml").read_text(encoding="utf-8"))
    scripts["engine"] = "local-kokoro"  # this test policy's local TTS
    on = readback_evals(_factory(detector), scripts, gate=True)
    off = readback_evals(_factory(detector), scripts, gate=False)
    assert on["wrong"] == [] and on["leaks"] == 0 and on["over_blocks"] == 0, on
    assert on["replies"] == 12 and on["held"] == 5 and on["partial"] == 3 and on["passed"] == 4
    assert off["leaks"] == 8 and off["over_blocks"] == 0, off  # without the gate every record value is read out


def test_gate_is_off_by_default(guard):
    s = guard.session("rb-off")
    t = s.remember("DOB", "March 3rd, 1958")
    assert "1958" in s.for_tts(f"Your date of birth is {t}.", "local-kokoro").text


def test_gate_never_reads_back_in_full_even_after_verify(detector):
    g = PHIGuard(make_policy(read_back={"enabled": True, "partial_after_verified": False}), detector=detector)
    s = g.session("rb")
    t = s.remember("MRN", "MRN 44729183")
    s.set_verified()
    r = s.for_tts(f"Your record is {t}.", "local-kokoro")
    assert "4472" not in r.text and "83" not in r.text and r.text == "Your record is your record number."


# ---- N7: tool ID arguments must come from this call ----

def test_tool_id_args_must_be_issued_in_this_call(detector):
    g = PHIGuard(make_policy(tools={"lookup": {"allow_phi": ["MRN"], "id_args": ["patient_id", "mrn"]}}),
                 detector=detector)
    s = g.session("ids")
    s.note_agent_turn("What is your medical record number?")
    tok = s.mask("Four four seven, two nine one, eight three.").strip(" .")
    assert s.tool_args("lookup", {"mrn": tok}) == {"mrn": "Four four seven, two nine one, eight three"}
    res = s.tool_result("find", {"patient_id": "P-9"})  # an ID a tool returned in this call
    assert s.tool_args("lookup", {"patient_id": res["patient_id"]}) == {"patient_id": "P-9"}
    for bad in ("55190237", "P-10", "[MRN_9]"):  # typed by the model, e.g. from text in a record
        with pytest.raises(PHIBlocked):
            s.tool_args("lookup", {"mrn": bad})
    assert g.ledger.events[-1].action == "blocked" and "not issued" in g.ledger.events[-1].reason
    other = g.session("ids-2")  # a token from another call is not issued here
    with pytest.raises(PHIBlocked):
        other.tool_args("lookup", {"mrn": tok})


# ---- N3: the memory hop ----

def test_for_memory_masks_and_tokens_stop_resolving_after_the_call(detector):
    g = PHIGuard(make_policy(memory={"allow_labels": ["NAME"]}), detector=detector)
    s = g.session("mem")
    note = "Marisol Quentaro called about MRN 44729183, born March 3rd, 1958; PIN 4990."
    m = s.for_memory(note)
    assert "Marisol Quentaro" in m  # allow-listed: the caller is known next call
    for v in ("44729183", "1958", "4990"):
        assert v not in m
    assert "44729183" in s.unmask(m)  # during the call the tokens resolve
    g.end_session("mem")
    after = g.session("mem").unmask(m)
    assert "44729183" not in after and "[MRN_1]" in after
    assert [e.hop for e in g.ledger.events if e.action == "masked"][-1] == "memory"


def test_for_memory_without_a_session_is_one_way(guard):
    out = guard.for_memory("Caller Marisol Quentaro, MRN 44729183.")
    assert "Quentaro" not in out and "44729183" not in out and "[MRN]" in out


# ---- B1e + N2: a multi-step tool loop; the model (and its prompt cache) only see tokens ----

def test_multi_step_tool_loop_keeps_phi_out_of_every_llm_message(detector):
    g = PHIGuard(make_policy(tools={"lookup_patient": {"allow_phi": ["NAME", "DOB"]},
                                    "book_appointment": {"allow_phi": ["MRN"], "id_args": ["mrn"]},
                                    "send_sms": {"allow_phi": []}}), detector=detector)
    s = g.session("loop")
    secrets = [Secret("Quentaro", "NAME"), Secret("44729183", "MRN"), Secret("5552104491", "PHONE"),
               Secret("1958", "DOB")]
    to_llm: list[str] = ["You are a clinic agent."]  # every text the model is sent, in order (its cache prefix)
    s.note_agent_turn("Who am I speaking with, and your date of birth?")
    to_llm.append(s.mask("Marisol Quentaro, March 3rd, 1958."))
    name, dob = [t for t in ("[NAME_1]", "[DOB_1]") if t in to_llm[-1]]
    # step 1: the model calls lookup with tokens; the tool gets real values it may have
    got = s.tool_args("lookup_patient", {"name": name, "dob": dob})
    assert got == {"name": "Marisol Quentaro", "dob": "March 3rd, 1958"}
    res = s.tool_result("lookup_patient", {"mrn": "MRN 44729183", "phone": "555 210 4491", "status": "active"})
    to_llm.append(str(res))
    # step 2: the model passes the MRN token it got from step 1 to the next tool
    got = s.tool_args("book_appointment", {"mrn": res["mrn"], "when": "Tuesday 10:00"})
    assert got["mrn"] == "MRN 44729183"
    to_llm.append(str(s.tool_result("book_appointment", {"confirmation": "B-77", "for": "Marisol Quentaro"})))
    # step 3: a tool without PHI rights gets tokens only; raw PHI it is handed is blocked
    assert s.tool_args("send_sms", {"to": res["phone"]}) == {"to": res["phone"]}
    with pytest.raises(PHIBlocked):
        s.tool_args("send_sms", {"to": "555 210 4491"})
    reply = f"You're booked, {name}. Confirmation B-77."
    to_llm.append(reply)
    assert scan_text("\n".join(to_llm), secrets) == []
    assert s.for_tts(reply, "local-kokoro").text == "You're booked, Marisol Quentaro. Confirmation B-77."
