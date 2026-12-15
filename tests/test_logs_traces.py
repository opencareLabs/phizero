"""Part 6: logs and traces never hold PHI in plain text."""

import io
import logging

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
