"""Sentry (sentry-sdk 3.x): crash reports, spans, breadcrumbs and logs leave with no PHI.
A fake transport keeps every envelope in memory; no Sentry account or network is used."""

import pytest

sentry_sdk = pytest.importorskip("sentry_sdk")
from sentry_sdk.transport import Transport  # noqa: E402

from phizero.leakscan import Secret, scan_text  # noqa: E402
from phizero.sentry import SAFE_DATA_COLLECTION, make_before_send, make_before_send_span, sentry_options  # noqa: E402

SECRETS = [Secret("Quentaro", "NAME"), Secret("5552104491", "PHONE"), Secret("44729183", "MRN")]
LINE = "turn heard: this is Marisol Quentaro, call me on 555 210 4491, MRN 44729183"
DSN = "https://public@o0.ingest.example.invalid/1"


class FakeTransport(Transport):
    def __init__(self, options=None):
        super().__init__(options)
        self.sent: list[str] = []

    def capture_envelope(self, envelope):
        self.sent.append(envelope.serialize().decode("utf-8", "replace"))

    def text(self) -> str:
        return "\n".join(self.sent)


@pytest.fixture
def sentry():
    started = []

    def start(**opts):
        t = FakeTransport()
        sentry_sdk.init(dsn=DSN, transport=t, default_integrations=False, auto_enabling_integrations=False, **opts)
        started.append(t)
        return t

    yield start
    sentry_sdk.get_client().close()
    sentry_sdk.init()


def _seed(guard):
    s = guard.session("sentry")
    s.note_agent_turn("Who am I speaking with?")
    s.mask("This is Marisol Quentaro.")
    return s


def _crash(line: str) -> None:
    transcript = line  # a local variable: sentry-sdk 3.x sends frame variables by default
    raise ValueError(f"booking failed for {transcript}")


def _capture_crash():
    try:
        _crash(LINE)
    except ValueError:
        sentry_sdk.capture_exception()
    sentry_sdk.flush()


def test_without_phizero_the_crash_report_leaks(sentry, guard):
    t = sentry()
    _capture_crash()
    assert len(scan_text(t.text(), SECRETS)) == 3


def test_crash_report_is_scrubbed_and_still_points_at_the_bug(sentry, guard):
    _seed(guard)
    t = sentry(**sentry_options(guard))
    _capture_crash()
    out = t.text()
    assert scan_text(out, SECRETS) == []
    assert "ValueError" in out and '"function":"_crash"' in out.replace(" ", "") and "test_sentry.py" in out
    assert '"lineno"' in out and "[NAME]" in out
    assert guard.ledger.count("sentry:event", "scrubbed") == 1


def test_frame_variables_turned_on_by_the_app_are_scrubbed(sentry, guard):
    _seed(guard)
    opts = sentry_options(guard)
    opts["data_collection"]["stack_frame_variables"] = True
    t = sentry(**opts)
    _capture_crash()
    out = t.text()
    assert '"transcript"' in out  # the variable name is kept
    assert scan_text(out, SECRETS) == []


def test_breadcrumbs_and_messages(sentry, guard):
    _seed(guard)
    t = sentry(**sentry_options(guard))
    sentry_sdk.add_breadcrumb(message=LINE, category="stt", data={"text": LINE, "turn": 3})
    sentry_sdk.set_tag("caller", "Marisol Quentaro")
    sentry_sdk.capture_message(f"low confidence on {LINE}")
    sentry_sdk.flush()
    out = t.text()
    assert scan_text(out, SECRETS) == []
    assert '"category":"stt"' in out.replace(" ", "") and '"turn":3' in out.replace(" ", "")


def test_spans_and_ai_attributes(sentry, guard):
    _seed(guard)
    t = sentry(traces_sample_rate=1.0, **sentry_options(guard))
    with sentry_sdk.start_span(name=f"llm call for {LINE}") as sp:
        sp.set_attribute("gen_ai.request.messages", f'[{{"role":"user","content":"{LINE}"}}]')
        sp.set_attribute("gen_ai.usage.input_tokens", 42)
        sp.set_attribute("code.function.name", "book_appointment")
    sentry_sdk.flush()
    out = t.text()
    assert "gen_ai.request.messages" in out and "book_appointment" in out
    assert scan_text(out, SECRETS) == []


def test_sentry_logs(sentry, guard):
    _seed(guard)
    t = sentry(**sentry_options(guard))
    sentry_sdk.logger.info("caller said {text}", text=LINE)
    sentry_sdk.flush()
    out = t.text()
    assert out, "the log was not sent"
    assert scan_text(out, SECRETS) == []


def test_preset_turns_off_ai_prompt_recording(sentry, guard):
    sentry(**sentry_options(guard))
    dc = sentry_sdk.get_client().options["data_collection"]
    assert dc["gen_ai"] == {"inputs": False, "outputs": False} and dc["mcp"] == {"inputs": False, "outputs": False}
    assert dc["stack_frame_variables"] is False and dc["http_bodies"] == [] and dc["user_info"] is False
    assert SAFE_DATA_COLLECTION["gen_ai"]["inputs"] is False  # the copy handed out did not change the preset


def test_tokens_keep_their_shape(guard):
    out = make_before_send(guard)({"message": "Booked [NAME_1] for [DOB_1]"}, {})
    assert out["message"] == "Booked [NAME_1] for [DOB_1]"


class _Broken:
    class ledger:  # noqa: N801
        events = []

        @classmethod
        def add(cls, *a, **k):
            cls.events.append((a, k))

    def scrub(self, text):
        raise RuntimeError("detector down")


def test_a_failing_scrub_never_lets_the_raw_item_through():
    g = _Broken()
    assert make_before_send(g)({"message": LINE}, {}) is None
    span = make_before_send_span(g)({"name": LINE, "attributes": {"x": LINE}, "span_id": "a" * 16}, {})
    assert span["name"] == "phizero.redacted" and span["attributes"] == {} and span["span_id"] == "a" * 16
