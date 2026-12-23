"""v0.2: names that speech-to-text garbles.

The strings below are what Whisper base.en really heard for the fake name
"Ilsabet Duvernoy" in the large-model demo runs (DEMO-LARGE-MODEL.md).
"""

import io
import logging
import re

from phizero.evals import SCRIPTS, fake_patients
from phizero.fuzzy import COMMON, similar
from phizero.leakscan import Secret, scan_text, scan_text_detail
from phizero.logs import PHIScrubFilter

NAME_Q = "Welcome. What is your full name?"
SECRETS = [Secret("Ilsabet", "NAME"), Secret("Duvernoy", "NAME")]
RUN1 = "Il-Sabot, Duvernoy."                    # large run 1: first name garbled, reached the AI
RUN3 = "Il- Adouvernuy one two three four."      # large run 3: whole name garbled, stayed in the log


def test_leak_scan_counts_garbled_names():
    assert scan_text_detail("heard: Duvernoy", SECRETS) == {1: "exact"}
    assert scan_text_detail("heard: Il-Sabot", SECRETS) == {0: "fuzzy"}
    assert scan_text_detail("heard: Il- Adouvernuy", SECRETS) == {1: "fuzzy"}
    assert scan_text("heard: Il-Sabot, Il- Adouvernuy", SECRETS) == [0, 1]


def test_leak_scan_counts_number_fragments():
    # v0.7 live call 3: a record number split across two phone turns; one piece reached the model as "1.9.0H."
    mrn = [Secret("01815908", "MRN")]
    assert scan_text_detail("1.5.9H.", mrn) == {0: "fragment"}
    assert scan_text_detail("zero one eight", mrn) == {0: "fragment"}
    assert scan_text_detail("0 1 8 - 1 5 9 - 0 8", mrn) == {0: "exact"}
    assert scan_text("it's [MRN_1], call at 10 or 11", mrn) == []  # 2-digit runs and other numbers are not pieces
    assert scan_text("room 427", mrn) == []
    # v0.7: a 2-digit tail said on its own is a piece too; 2 digits inside a time, an ID or a decimal are not
    assert scan_text_detail("zero eight.", mrn) == {0: "fragment"}
    assert scan_text_detail("heard: 08.", mrn) == {0: "fragment"}
    assert scan_text("at 12:08, span a6ce59, took 9.0 s", mrn) == []
    assert scan_text('{"chars": 18, "span_id": "0x2a018bf0"}', mrn) == []  # a JSON number, an ID
    # v0.8.1 Langfuse run: SDK versions in trace metadata are not pieces; the same digits said alone still are
    phone = [Secret("5553016613", "PHONE")]
    assert scan_text('{"scope.version": "5.3.0", "telemetry.sdk.version": "1.45.3"}', phone) == []
    assert scan_text_detail('{"content": "5.3.0"}', phone) == {0: "fragment"}
    # ... nor are digits at the edge of a trace or span id; the same digits said alone still are
    assert scan_text('{"trace_id": "530c0e5f8a2b7d41", "span_id": "9e1f2a3b4c5d6613"}', phone) == []
    assert scan_text_detail("the code is 530", phone) == {0: "fragment"}
    # times and dates in log lines and spans are not pieces (v0.7 Pipecat rerun: "19:21:48.219" vs 555 194 8219)
    phone = [Secret("5551948219", "PHONE")]
    assert scan_text('2026-12-20 19:21:48.219 | DEBUG | x, "start_time": "2026-12-20T13:51:33.194821Z"', phone) == []
    assert scan_text('"gen_ai.usage.input_tokens": 194, "turn": 821', phone) == []  # JSON numbers are counters


def test_known_name_catches_garbled_repeat(guard):
    s = guard.session("g1")
    s.mask("My name is Ilsabet Duvernoy.", previous_turn="Can I have your full name?")
    for heard in ["Il-Sabot, can I book a visit?", "Yes, it's Il- Adouvernuy again.", "This is Douvernoy calling back."]:
        out = s.mask(heard, previous_turn="")
        assert scan_text_detail(out, SECRETS) == {}, out
        assert "[NAME_1]" in out
    assert "Il-" not in s.mask("Il- Adouvernuy.", previous_turn="")


def test_seeded_record_catches_first_mention(guard):
    s = guard.session("g2")
    tok = s.remember("NAME", "Ilsabet Duvernoy")  # e.g. from the clinic's own record lookup
    out = s.mask("Hi, Il-Sabot here, about my refill.", previous_turn="")
    assert tok in out and scan_text_detail(out, SECRETS) == {}


def test_answer_to_name_question_masks_garbled_name(guard):
    for heard in (RUN1, RUN3):
        s = guard.session("g3-" + heard)
        out = s.mask(heard, previous_turn=NAME_Q)
        assert scan_text_detail(out, SECRETS) == {}, out


def test_partial_name_grows_over_garbled_neighbour(guard):
    """LiveKit check: a long answer, so the short-answer rule does not apply."""
    s = guard.session("g3c")
    out = s.mask("This is Il-Sabot, Duvernoy, I need a refill of my lisinopril.",
                 previous_turn="Thanks for calling. Who am I speaking with?")
    assert scan_text_detail(out, SECRETS) == {}, out
    assert out.startswith("This is [NAME_1]") and "lisinopril" in out


def test_name_answer_does_not_swallow_everyday_words(guard):
    """Demo v0.2 preview run: Whisper heard "My name Marisol Quentaro." (no "is"). The word
    "name" must not become part of the name, or every later "name" gets masked."""
    s = guard.session("g3b")
    assert s.mask("My name Marisol Quentaro.", previous_turn="Sure. Can I have your full name?") == "My name [NAME_1]."
    assert s.mask("Can I have your full name?", previous_turn="") == "Can I have your full name?"
    s.remember("NAME", "Mark Ellison")
    assert s.mask("Thanks, mark it down for Mark.", previous_turn="").endswith("for [NAME_2].")


def test_log_filter_runs_the_full_check(guard):
    s = guard.session("g4")
    for heard in (RUN1, RUN3):  # the demo masks a turn, then logs it
        s.note_agent_turn(NAME_Q)
        s.mask(heard)
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.addFilter(PHIScrubFilter(guard))
    lg = logging.getLogger("g4-log")
    lg.handlers, lg.propagate = [h], False
    lg.setLevel(logging.INFO)
    for line in (RUN1, RUN3, "Il-Sabot called about Il- Adouvernuy."):
        lg.info("call intake-p2-t0 heard: %s", line)
    out = buf.getvalue()
    assert scan_text_detail(out, SECRETS) == {}, out
    # nothing the final pre-LLM check can find is left in a scrubbed line
    for line in out.splitlines():
        assert s._raw_labels(line) == [], line


def test_final_check_learns_what_it_finds(guard):
    s = guard.session("g5")
    try:
        s.assert_clean("Il- Adouvernuy wants a visit.", "cloud-llm")
    except Exception:  # noqa: BLE001
        pass
    # whatever the final check found is now known, so a later log line is scrubbed too
    assert "Adouvernuy" not in guard.scrub("trace: Il- Adouvernuy")


def test_common_words_never_fuzzy_match():
    for word, name in [("branch", "brannoch"), ("clean", "caelan"), ("lies", "liesl"), ("brunch", "brannoch")]:
        assert word in COMMON
        assert not similar(word, name)
    assert similar("ilsabot", "ilsabet") and similar("adouvernuy", "duvernoy")


def test_no_false_masks_in_clean_turns(guard):
    """Knowing 3 callers adds no mask to turns without PHI (same output as an empty vault)."""
    s, empty = guard.session("g6"), guard.session("g6-empty")
    for p in fake_patients(3):
        s.remember("NAME", p.name)
        s.remember("ADDRESS", p.address)
    clean = ["Thanks for calling Riverside Family Clinic.", "A follow up for my blood pressure.",
             "Yes, Tuesday works.", "The one on Main Street, same as last time.",
             "I've had headaches for two weeks.", "Hello, I need a refill of my listen-up rule.",
             "Can you read me my lab results?", "Let me transfer you to a nurse.",
             "Hi, I would like to bulk an appointment.", "Which pharmacy should we send it to?"]
    for p in fake_patients(3):
        for kind in SCRIPTS:
            clean += [a for a, _ in p.script(kind)]
    def shape(t):  # token numbers differ between the two vaults
        return re.sub(r"_\d+\]", "]", t)

    for t in clean:
        assert shape(s.mask(t, previous_turn="")) == shape(empty.mask(t, previous_turn="")), t
