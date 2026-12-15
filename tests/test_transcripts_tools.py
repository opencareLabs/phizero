"""Part 3 (transcripts at rest) and part 5 (tool-call arguments)."""

import os
import time

import pytest

from phizero import PHIBlocked
from phizero.crypto import decode_key, generate_key
from phizero.leakscan import Secret, scan_text
from phizero.transcripts import TranscriptStore

SECRETS = [Secret("Quentaro", "NAME"), Secret("5552104491", "PHONE")]


def _seed(guard, sid="t1"):
    s = guard.session(sid)
    s.note_agent_turn("Who am I speaking with?")
    return s


def test_transcript_masked_and_sealed(guard, tmp_path):
    s = _seed(guard)
    plain = tmp_path / "naive.txt"
    plain.write_text("This is Marisol Quentaro, call 555 210 4491")
    assert len(scan_text(plain.read_text(), SECRETS)) == 2  # what a naive store keeps
    store = TranscriptStore(tmp_path / "tx", decode_key(generate_key()), retention_days=30)
    store.append(s, "caller", "This is Marisol Quentaro, call 555 210 4491")
    raw = (tmp_path / "tx" / "t1.phz").read_bytes().decode()
    assert scan_text(raw, SECRETS) == []
    back = store.read("t1")[0]["text"]
    assert scan_text(back, SECRETS) == [] and "[NAME_1]" in back  # masked even after decrypt


def test_transcript_needs_key(tmp_path):
    with pytest.raises(ValueError):
        TranscriptStore(tmp_path, None, 30)


def test_retention_purge(guard, tmp_path):
    store = TranscriptStore(tmp_path, decode_key(generate_key()), retention_days=7)
    store.append(_seed(guard, "old"), "caller", "hello")
    store.append(_seed(guard, "new"), "caller", "hello")
    old = tmp_path / "old.phz"
    t = time.time() - 8 * 86400
    os.utime(old, (t, t))
    assert store.purge() == 1
    assert not old.exists() and (tmp_path / "new.phz").exists()


def test_tool_gets_only_allowed_labels(guard):
    s = _seed(guard, "tool")
    s.mask("This is Marisol Quentaro.")
    s.note_agent_turn("Best number to call you back on?")
    s.mask("Five five five, two one zero, four four nine one.")
    args = {"patient": "[NAME_1]", "callback": "[PHONE_1]"}
    out = s.tool_args("book_appointment", args)  # allow_phi: NAME, DOB
    assert out == {"patient": "Marisol Quentaro", "callback": "[PHONE_1]"}


def test_tool_raw_phi_blocked(guard):
    s = _seed(guard, "tool2")
    s.mask("This is Marisol Quentaro.")
    with pytest.raises(PHIBlocked) as e:
        s.tool_args("send_sms", {"to": "555 210 4491", "body": "Hi Marisol Quentaro"})
    assert "NAME" in e.value.labels and "4491" not in str(e.value)
    assert guard.ledger.count("tool:send_sms", "blocked") == 1


def test_tool_result_masked(guard):
    s = _seed(guard, "tool3")
    s.mask("This is Marisol Quentaro.")
    res = s.tool_result("lookup", {"patient": "Marisol Quentaro", "slot": "Tuesday 10:00"})
    assert res["patient"] == "[NAME_1]"
