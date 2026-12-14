"""Logs and traces never get PHI in plain text.

* PHIScrubFilter: a stdlib logging filter (put it on handlers).
* scrub_loguru: the same for loguru, which Pipecat uses.
* PHIScrubSpanProcessor: an OpenTelemetry span processor that scrubs span
  names, attributes, events and status before the next processor exports them.
"""

from __future__ import annotations

import logging
import traceback
from typing import Any

from .guard import PHIGuard


class PHIScrubFilter(logging.Filter):
    def __init__(self, guard: PHIGuard):
        super().__init__()
        self.guard = guard

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if record.exc_info:
            msg += "\n" + "".join(traceback.format_exception(*record.exc_info))
            record.exc_info = None
        if record.exc_text:
            msg += "\n" + record.exc_text
            record.exc_text = None
        if record.stack_info:
            msg += "\n" + record.stack_info
            record.stack_info = None
        record.msg, record.args = self.guard.scrub(msg), None
        self.guard.ledger.add("log", "scrubbed")
        return True


def install_log_filter(guard: PHIGuard, logger: logging.Logger | None = None) -> PHIScrubFilter:
    """Add the filter to every handler of the logger (root by default)."""
    f = PHIScrubFilter(guard)
    lg = logger or logging.getLogger()
    for h in lg.handlers:
        h.addFilter(f)
    return f


def scrub_loguru(guard: PHIGuard) -> None:
    """Scrub every loguru message (Pipecat logs through loguru)."""
    from loguru import logger

    def patch(record: dict) -> None:
        record["message"] = guard.scrub(record["message"])
        if record.get("exception"):
            record["exception"] = None
        guard.ledger.add("log", "scrubbed")

    logger.configure(patcher=patch)


def _scrub_value(guard: PHIGuard, v: Any) -> Any:
    if isinstance(v, str):
        return guard.scrub(v)
    if isinstance(v, (list, tuple)):
        return type(v)(_scrub_value(guard, x) for x in v)
    return v


class PHIScrubSpanProcessor:
    """Wraps another SpanProcessor (e.g. BatchSpanProcessor). Spans reach it scrubbed."""

    def __init__(self, next_processor, guard: PHIGuard):
        self.next = next_processor
        self.guard = guard

    def on_start(self, span, parent_context=None) -> None:
        self.next.on_start(span, parent_context=parent_context)

    def _on_ending(self, span) -> None:
        if hasattr(self.next, "_on_ending"):
            self.next._on_ending(span)

    def on_end(self, span) -> None:
        from opentelemetry.sdk.trace import Event, ReadableSpan
        from opentelemetry.trace import Status

        g = self.guard
        attrs = {k: _scrub_value(g, v) for k, v in (span.attributes or {}).items()}
        events = [Event(g.scrub(e.name), {k: _scrub_value(g, v) for k, v in (e.attributes or {}).items()}, e.timestamp)
                  for e in span.events]
        status = span.status
        if status.description:
            status = Status(status.status_code, g.scrub(status.description))
        clean = ReadableSpan(
            name=g.scrub(span.name), context=span.context, parent=span.parent, resource=span.resource,
            attributes=attrs, events=events, links=span.links, kind=span.kind, status=status,
            start_time=span.start_time, end_time=span.end_time, instrumentation_scope=span.instrumentation_scope,
        )
        g.ledger.add("trace", "scrubbed")
        self.next.on_end(clean)

    def shutdown(self) -> None:
        self.next.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self.next.force_flush(timeout_millis)
