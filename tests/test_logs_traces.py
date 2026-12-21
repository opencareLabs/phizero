"""Part 6: logs and traces never hold PHI in plain text."""

import io
import logging

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from phizero.leakscan import Secret, scan_text
from phizero.logs import PHIScrubFilter, PHIScrubSpanProcessor, scrub_loguru

SECRETS = [Secret("Quentaro", "NAME"), Secret("5552104491", "PHONE"), Secret("44729183", "MRN")]
LINE = "turn heard: this is Marisol Quentaro, call me on 555 210 4491, MRN 44729183"


def _seed(guard):
    s = guard.session("log")
    s.note_agent_turn("Who am I speaking with?")
    s.mask("This is Marisol Quentaro.")
    return s


def _logger(guard=None):
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    if guard:
        h.addFilter(PHIScrubFilter(guard))
    lg = logging.getLogger(f"t{id(buf)}")
    lg.handlers, lg.propagate = [h], False
    lg.setLevel(logging.INFO)
    return lg, buf


def test_stdlib_logging(guard):
    _seed(guard)
    lg, buf = _logger()
    lg.info("%s", LINE)
    assert len(scan_text(buf.getvalue(), SECRETS)) == 3  # without the filter
    lg, buf = _logger(guard)
    lg.info("%s", LINE)
    try:
        raise ValueError(f"tool failed for {LINE}")
    except ValueError:
        lg.exception("error")
    assert scan_text(buf.getvalue(), SECRETS) == []
    assert "[NAME]" in buf.getvalue()


def test_loguru(guard):
    from loguru import logger
    _seed(guard)
    buf = io.StringIO()
    hid = logger.add(buf, format="{message}")
    try:
        logger.info(LINE)
        assert len(scan_text(buf.getvalue(), SECRETS)) == 3
        buf.truncate(0)
        scrub_loguru(guard)
        logger.info(LINE)
        assert scan_text(buf.getvalue(), SECRETS) == []
    finally:
        logger.configure(patcher=None)
        logger.remove(hid)


def _trace(processor):
    exp = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(processor(exp))
    with tp.get_tracer("t").start_as_current_span("llm call") as sp:
        sp.set_attribute("gen_ai.prompt", LINE)
        sp.add_event("stt", {"text": LINE})
    return "".join(str(s.to_json()) for s in exp.get_finished_spans())


def test_otel_spans(guard):
    _seed(guard)
    assert len(scan_text(_trace(lambda e: SimpleSpanProcessor(e)), SECRETS)) == 3
    out = _trace(lambda e: PHIScrubSpanProcessor(SimpleSpanProcessor(e), guard))
    assert scan_text(out, SECRETS) == [] and "[PHONE]" in out


def _events(guard, **kw):
    exp = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(PHIScrubSpanProcessor(SimpleSpanProcessor(exp), guard, **kw))
    with tp.get_tracer("t").start_as_current_span("turn") as sp:
        sp.add_event("caller Marisol Quentaro said hi", {"text": "Caller: Marisol Quentaro"})
        sp.add_event("tts.routed")
        sp.add_event("exception", {"exception.message": "boom"})
        sp.add_event("Quentaro")  # a known name, alone
    return exp.get_finished_spans()[0]


def test_event_names_off_the_allow_list_are_renamed(guard):
    guard.session("t").remember("NAME", "Marisol Quentaro")
    span = _events(guard, event_names=["tts.routed"])
    assert [e.name for e in span.events] == ["phizero.event", "tts.routed", "exception", "phizero.event"]
    out = str(span.to_json())
    assert scan_text(out, [Secret("Marisol Quentaro")]) == [] and "Caller:" in out


def test_event_names_off_the_allow_list_can_be_dropped(guard):
    guard.session("t").remember("NAME", "Marisol Quentaro")
    before = guard.ledger.count("trace", "blocked")
    span = _events(guard, event_names=["tts.routed"], unknown_events="drop")
    assert [e.name for e in span.events] == ["tts.routed", "exception"]
    assert scan_text(str(span.to_json()), [Secret("Marisol Quentaro")]) == []
    assert guard.ledger.count("trace", "blocked") == before + 2


@pytest.mark.parametrize("name", ["", "exception ", "EXCEPTION", "tts.routed\n", "phizero.event2"])
def test_event_name_allow_list_is_exact(guard, name):
    exp = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(PHIScrubSpanProcessor(SimpleSpanProcessor(exp), guard, event_names=["tts.routed"],
                                                unknown_events="drop"))
    with tp.get_tracer("t").start_as_current_span("turn") as sp:
        sp.add_event(name)
    assert exp.get_finished_spans()[0].events == ()


def test_unknown_events_setting_is_checked(guard):
    with pytest.raises(ValueError, match="rename"):
        PHIScrubSpanProcessor(None, guard, unknown_events="keep")


# ---- v0.8: exception text and keypad / secret fields ----

def test_retry_error_text_with_the_spoken_sentence_is_scrubbed(guard):
    """livekit/agents#8716: a TTS retry error puts the sentence it tried to speak into the log body,
    which a filter on structured fields alone misses. PHIScrubFilter scrubs the message and the
    exception text."""
    _seed(guard)
    lg, buf = _logger(guard)
    sentence = "Marisol Quentaro, your MRN is 44729183 and we will call 555 210 4491."
    try:
        raise RuntimeError(f"failed to synthesize speech, retrying in 2.0s: text={sentence!r}")
    except RuntimeError:
        lg.warning("tts retry", exc_info=True, extra={"lk.attempt": 2})
    lg.error(f"APIStatusError 500 from tts: {{'input': {sentence!r}}}")
    assert scan_text(buf.getvalue(), SECRETS) == []
    assert "failed to synthesize speech" in buf.getvalue() and "most recent call last" in buf.getvalue()  # still useful


def test_otel_exception_message_and_status_are_scrubbed(guard):
    """opentelemetry-python-contrib#5426: secrets stay in exception.message and the status text."""
    _seed(guard)
    exp = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(PHIScrubSpanProcessor(SimpleSpanProcessor(exp), guard))
    with pytest.raises(ValueError), tp.get_tracer("t").start_as_current_span("tool call"):
        raise ValueError(f"lookup failed for {LINE}")
    span = exp.get_finished_spans()[0]
    out = str(span.to_json())
    assert scan_text(out, SECRETS) == []
    ev = [e for e in span.events if e.name == "exception"][0]
    assert "lookup failed for" in ev.attributes["exception.message"]
    assert "exception.stacktrace" in ev.attributes and "[NAME]" in span.status.description


def test_keypad_and_secret_fields_are_replaced_whole(guard):
    """N5: Twilio's gather form (Digits), LiveKit's lk.pii.dtmf_inputs, a password field."""
    lg, buf = _logger(guard)
    records = []
    keep = logging.Handler()
    keep.emit = records.append
    keep.addFilter(PHIScrubFilter(guard))
    lg.addHandler(keep)
    lg.info("gather done", extra={"Digits": "4990", "lk.pii.dtmf_inputs": "1 2 3 4", "form": {"password": "hunter2",
            "CallSid": "CA1f00"}, "pin_tries": 2})
    lg.info("webhook body Digits=1234&From=%2B15552104491&CallSid=CA1f00")
    rec = records[0]
    assert rec.Digits == "[SECRET]" and getattr(rec, "lk.pii.dtmf_inputs") == "[SECRET]"
    assert rec.form == {"password": "[SECRET]", "CallSid": "CA1f00"} and rec.pin_tries == 2
    out = buf.getvalue()
    for v in ("1234",):
        assert v not in out, (v, out)
    assert "CallSid=CA1f00" in out


def test_keypad_span_attributes_are_replaced(guard):
    exp = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(PHIScrubSpanProcessor(SimpleSpanProcessor(exp), guard))
    with tp.get_tracer("t").start_as_current_span("gather") as sp:
        sp.set_attribute("twilio.Digits", "4990")
        sp.set_attribute("dtmf", "123")
        sp.set_attribute("call.sid", "CA1f00")
    attrs = exp.get_finished_spans()[0].attributes
    assert attrs["twilio.Digits"] == "[SECRET]" and attrs["dtmf"] == "[SECRET]" and attrs["call.sid"] == "CA1f00"
