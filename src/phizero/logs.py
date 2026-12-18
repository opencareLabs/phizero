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

_STD_ATTRS = set(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {"message", "asctime", "taskName"}


class PHIScrubFilter(logging.Filter):
    """Scrubs the message, exceptions, stack info, and every `extra=` field
    (LiveKit logs transcripts as extra={"lk.pii.user_input": ...}; JSON formatters print them)."""

    def __init__(self, guard: PHIGuard):
        super().__init__()
        self.guard = guard

    def filter(self, record: logging.LogRecord) -> bool:
        for k, v in list(vars(record).items()):
            if k not in _STD_ATTRS:
                setattr(record, k, _scrub_any(self.guard, v))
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
        if record.get("extra"):
            record["extra"].update(_scrub_any(guard, dict(record["extra"])))
        if record.get("exception"):
            record["exception"] = None
        guard.ledger.add("log", "scrubbed")

    logger.configure(patcher=patch)


def _scrub_any(guard: PHIGuard, v: Any) -> Any:
    if isinstance(v, str):
        return guard.scrub(v)
    if isinstance(v, dict):
        return {k: _scrub_any(guard, x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return type(v)(_scrub_any(guard, x) for x in v)
    return v


def _scrub_value(guard: PHIGuard, v: Any) -> Any:
    if isinstance(v, str):
        return guard.scrub(v)
    if isinstance(v, (list, tuple)):
        return type(v)(_scrub_value(guard, x) for x in v)
    return v


DEFAULT_EVENT_NAMES = frozenset({"exception", "phizero.event"})
REDACTED_EVENT_NAME = "phizero.event"


class PHIScrubSpanProcessor:
    """Wraps another SpanProcessor (e.g. BatchSpanProcessor). Spans reach it scrubbed.

    Span event NAMES: a name on the allow list (DEFAULT_EVENT_NAMES plus ``event_names``) is kept.
    Any other name is free text that may hold PHI, so it is not exported: with
    ``unknown_events="rename"`` (the default) the event is kept as ``phizero.event`` with its time and
    scrubbed attributes; with ``"drop"`` the event is left out. Same rule as phizero-dotnet's
    PHIScrubProcessor."""

    def __init__(self, next_processor, guard: PHIGuard, event_names=None, unknown_events: str = "rename"):
        if unknown_events not in ("rename", "drop"):
            raise ValueError("unknown_events must be 'rename' or 'drop'")
        self.next = next_processor
        self.guard = guard
        self.event_names = DEFAULT_EVENT_NAMES | set(event_names or ())
        self.unknown_events = unknown_events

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
        events = []
        for e in span.events:
            if e.name not in self.event_names:
                if self.unknown_events == "drop":
                    g.ledger.add("trace", "blocked", reason="span event name not on the allow list")
                    continue
                name = REDACTED_EVENT_NAME
            else:
                name = e.name
            events.append(Event(name, {k: _scrub_value(g, v) for k, v in (e.attributes or {}).items()}, e.timestamp))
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
