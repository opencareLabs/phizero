"""v0.3: first-mention garbled names and over-masking.

The garbled strings are what Whisper base.en really heard for the fake name
"Ilsabet Duvernoy" (DEMO-LARGE-MODEL.md).
"""

from phizero.evals import fake_patients
from phizero.leakscan import Secret, scan_text_detail

SECRETS = [Secret("Ilsabet", "NAME"), Secret("Duvernoy", "NAME")]
LIST = [p.name for p in fake_patients(10)]  # today's appointment list (fake)


# ---- first mention, no name question, nothing in the vault ----

def test_first_mention_garble_is_missed_without_help(guard):
    """The v0.2 gap, kept as a baseline: nothing to match against."""
    out = guard.session("f0").mask("Hi, Il-Sabot here, about my refill.", previous_turn="")
    assert scan_text_detail(out, SECRETS) != {}, out


def test_appointment_list_catches_first_mention(guard):
    guard.watch("NAME", LIST)
    for heard in ["Hi, Il-Sabot here, about my refill.", "Hello, this is Adouvernuy, I need my pills."]:
        s = guard.session("f1-" + heard)
        out = s.mask(heard, previous_turn="")
        assert scan_text_detail(out, SECRETS) == {}, out
        assert s.unmask(out).count("Ilsabet Duvernoy") == 1  # the token stands for the listed name


def test_appointment_list_adds_no_masks_to_clean_turns(guard):
    clean = ["Thanks for calling Riverside Family Clinic.", "Hello, I need a refill of my lisinopril.",
             "Can you read me my lab results?", "Yes, Tuesday works.", "Hi, I would like to bulk an appointment.",
             "The one on Main Street, same as last time.", "Let me transfer you to a nurse."]
    plain = {t: guard.session("f2-empty").mask(t, previous_turn="") for t in clean}
    guard.watch("NAME", LIST)
    s = guard.session("f2")
    for t in clean:
        assert s.mask(t, previous_turn="") == plain[t], t


def test_record_watch_for_one_session(guard):
    s = guard.session("f3")
    s.watch("NAME", ["Ilsabet Duvernoy"])  # e.g. the record looked up from caller ID
    out = s.mask("Yes, it's Il- Adouvernuy.", previous_turn="")
    assert scan_text_detail(out, SECRETS) == {}, out
    assert guard.session("f3-other").mask("Yes, it's Il- Adouvernuy.", previous_turn="") != out


def test_final_check_and_logs_see_the_list(guard):
    guard.watch("NAME", LIST)
    s = guard.session("f4")
    assert s._raw_labels("Il-Sabot wants a visit.") == ["NAME"]
    assert scan_text_detail(guard.scrub("heard: Il-Sabot wants a visit"), SECRETS) == {}


def test_unsure_stt_words_are_masked(guard):
    """Words the STT itself was unsure of (low word confidence) and that look like a name."""
    s = guard.session("f5")
    s.note_unsure(["Adouvernuy", "refill", "lisinopril"])
    out = s.mask("Hi, this is Adouvernuy, calling about a refill of lisinopril.", previous_turn="")
    assert "Adouvernuy" not in out and "[NAME_1]" in out
    assert "refill" in out and "lisinopril" in out  # everyday or lower-case words stay


# ---- over-masking ----

def test_call_id_timestamp_is_not_masked(guard):
    for line in ["call booking-p0-t0-1765723456789 heard: Hi, I would like to book.",
                 "call intake-p2-t0-1765723499999 said: Welcome.",
                 "call booking-lk-1797275794 user: Hi, I would like to book an appointment."]:  # LiveKit room name
        assert guard.scrub(line) == line
    # a real member ID is still masked, alone or after the question
    assert "ZX860913909" not in guard.scrub("member ID ZX860913909 on file")
    assert "860913909" not in guard.session("o0").mask("It is ZX-860913909.", previous_turn="And your member ID?")


def test_source_files_and_traceback_lines_are_not_masked(guard):
    """LiveKit test: its JSON log lines lost file names ([URL]) and line numbers ([ID_NUMBER])."""
    line = 'Traceback: File "/usr/local/lib/python3.12/site-packages/pydantic/main.py", line 1026, in __getattr__ (lk_agent.py)'
    assert guard.scrub(line) == line
    assert "evil.example.com" not in guard.scrub("posted to https://evil.example.com/x")


def test_real_numbers_still_masked(guard):
    assert "5552104491" not in guard.scrub("call me back on 5552104491")
    assert "555-210-4491" not in guard.scrub("my number is 555-210-4491")
    s = guard.session("o1")
    s.remember("PHONE", "5552104491")
    assert "5552104491" not in guard.scrub("sms-to-5552104491 queued")  # a known value is masked anywhere


def test_name_span_does_not_swallow_neighbours(guard):
    s = guard.session("o2")
    assert s.tool_result("book_appointment", "Booked Marisol Quentaro on Tuesday at 10am.") == \
        "Booked [NAME_1] on Tuesday at 10am."
    assert s.tool_result("book_appointment", {"status": "Booked Marisol Quentaro on Tuesday"}) == \
        {"status": "Booked [NAME_1] on Tuesday"}


def test_address_answer_masked_whole_when_split(guard):
    """v0.3 real-model demo try: the LLM got "21 Larks [NAME_3] [ADDRESS_1]" for 21 Larkspur Lane, Dayton."""
    q = "What is your home address?"
    for heard in ["21 Larks-pur Lane, Dayton.", "21 Larks Pur Lane, Dayton.", "21, Larks, Purr Lane in Dayton."]:
        out = guard.session("a-" + heard).mask(heard, previous_turn=q)
        assert "21" not in out and "Larks" not in out, (heard, out)
    out = guard.session("a2").mask("It's 21 Larkspur Lane, and I moved last week.", previous_turn=q)
    assert "last week" in out
    out = guard.session("a3").mask("21 Larkspur Lane, Daytun.", previous_turn=q)
    assert "Daytun" not in out, out


def test_name_that_is_an_everyday_word_is_kept_whole(guard):
    s = guard.session("o3")
    out = s.mask("Rose Quentaro called on Tuesday.", previous_turn="")
    assert out == "[NAME_1] called on Tuesday.", out
