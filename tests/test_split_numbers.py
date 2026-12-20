"""v0.7: a number said in pieces over several phone turns (live Twilio call 3: "0 1 8." then "1.9.0H.").

Each piece is too short for the detector. After the agent asks for a number, an ID or a date, every run of
3 or more digits in the caller's answer and in the turn after it is masked, for the model and for logs and
traces alike, and a piece the vault has learned stays masked in logs and traces later on.
"""

import io
import logging

from phizero.leakscan import Secret, scan_text
from phizero.logs import PHIScrubFilter

MRN = [Secret("01815908", "MRN")]


def test_pieces_after_a_number_ask_are_masked(guard):
    s = guard.session("split-1")
    s.note_agent_turn("And your medical record number, please?")
    first = s.mask("0 1 8.")
    s.note_agent_turn("Thank you. Go on.")
    second = s.mask("one five nine, zero eight.")
    assert "[" in first and "[" in second
    assert scan_text(first + "\n" + second, MRN) == []
    assert not any(c.isdigit() for c in (first + second).replace("_1", "").replace("_2", ""))


def test_logs_and_traces_get_the_masked_pieces(guard):
    s = guard.session("split-2")
    log = logging.getLogger("phizero.test.split")
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.addFilter(PHIScrubFilter(guard))
    log.addHandler(h)
    log.setLevel(logging.INFO)
    try:
        s.note_agent_turn("And your medical record number, please?")
        log.info("heard: %s", "0 1 8.")  # logged before the model mask, as a harness does
        s.mask("0 1 8.")
        s.note_agent_turn("Thank you. Go on.")
        log.info("heard: %s", "1 5 9 0 8.")
        s.mask("1 5 9 0 8.")
        s.note_agent_turn("What is your home address?")
        s.note_agent_turn("Is there anything else I can help with?")
    finally:
        log.removeHandler(h)
    # traces are scrubbed when the span ends, often turns later: the learned pieces stay masked
    late = guard.scrub("stt.text=0 1 8. | stt.text=1 5 9 0 8.")
    out = buf.getvalue() + late
    assert "0 1 8" not in out and "1 5 9" not in out, out
    assert scan_text(out, MRN) == []


def test_a_chain_of_pieces_stays_masked_while_the_agent_talks_of_other_things(guard):
    s = guard.session("split-4")
    s.note_agent_turn("And your medical record number, please?")
    said = [s.mask("zero one eight.")]
    s.note_agent_turn("Thank you.")
    said.append(s.mask("one five nine."))
    s.note_agent_turn("What is the reason for the visit?")
    said.append(s.mask("zero eight, sorry, 9 0 8."))
    assert scan_text("\n".join(said), [Secret("018159908", "MRN")]) == []


def test_two_digit_tail_is_masked_in_the_window_only(guard):
    s = guard.session("split-5")
    s.note_agent_turn("And your medical record number, please?")
    a = s.mask("zero one eight.")
    s.note_agent_turn("Thank you.")
    b = s.mask("one five nine.")
    s.note_agent_turn("Go on.")
    c = s.mask("zero eight.")
    assert scan_text("\n".join([a, b, c]), MRN) == []  # leak check at 2 digits
    assert "zero eight" not in c.lower()
    s.note_agent_turn("What is the reason for the visit?")
    s.mask("A follow up for my blood pressure.")  # no digits: the window closes
    s.note_agent_turn("Anything else?")
    assert s.mask("I take 20 milligrams") == "I take 20 milligrams"


def test_no_number_ask_no_digit_masking(guard):
    s = guard.session("split-3")
    s.note_agent_turn("What is your home address?")
    s.note_agent_turn("Is there anything else?")
    assert s.mask("I need 300 milligrams") == "I need 300 milligrams"
