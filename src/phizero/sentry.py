"""Sentry (sentry-sdk 3.x) without PHI in crash reports, spans, breadcrumbs or logs.

    import sentry_sdk
    from phizero.sentry import sentry_options
    sentry_sdk.init(dsn=..., **sentry_options(guard))

sentry_options() gives:

* ``data_collection``: a safe preset. sentry-sdk 3.0 collects stack frame variables, HTTP bodies, query
  strings and generative AI inputs and outputs by default; the preset turns those off.
* ``before_send`` (error events), ``before_send_span`` (spans; sentry-sdk 3.0 removed
  ``before_send_transaction``), ``before_breadcrumb`` and ``before_send_log``: each masks values with
  ``guard.scrub`` (known values from the vault, sound-alike names, the detector). Frame names, file
  names, line numbers, exception types, ids and keys are kept, so a report still points at the bug.
  A token the model already saw (``[NAME_1]``) keeps its shape.

A hook that fails does not let the raw item through: the event, breadcrumb or log is dropped, and a
span (which Sentry does not let a hook drop) is sent with its name and attributes replaced.
Option names checked against sentry-sdk 3.1.0 and https://docs.sentry.io/platforms/python/configuration/options/
(read 2026-12-21).
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from .guard import PHIGuard

# What sentry-sdk 3.x collects on its own, turned down to what a crash report needs.
SAFE_DATA_COLLECTION: dict[str, Any] = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "allowlist", "terms": ["content-type", "content-length", "user-agent", "accept"]}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "graphql": {"document": True, "variables": False},
    "gen_ai": {"inputs": False, "outputs": False},  # AI integrations: no prompts or replies
    "mcp": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
    "frame_context_lines": 5,  # source lines around each frame; scrubbed too (code can hold a literal value)
}

# Values under these keys are kept as they are: they locate the bug or identify the item, and are
# written by the SDK or the code, not by a caller.
KEEP_KEYS = frozenset({
    "filename", "abs_path", "function", "module", "lineno", "colno", "in_app", "package", "platform",
    "instruction_addr", "symbol", "image_addr",
    "type", "mechanism", "event_id", "timestamp", "start_timestamp", "end_timestamp", "level", "logger",
    "release", "environment", "dist", "sdk", "modules", "trace_id", "span_id", "parent_span_id",
    "segment_id", "op", "origin", "status", "is_segment", "severity_text", "severity_number",
    "time_unix_nano", "category", "thread_id", "server_name",
})
# Attribute names the SDK writes about itself or the code (kept); every other attribute value is scrubbed.
_KEEP_ATTR = re.compile(r"^(?:sentry\.(?:sdk|release|environment|origin|op|platform|trace_lifecycle|segment\.(?:id|name\.source))\b|"
                        r"code\.|thread\.|process\.(?:runtime\.|pid$)|os\.|server\.address$|telemetry\.)")
_ID = re.compile(r"^(?=.*[a-f])[0-9a-f]{16}$|^(?=.*[a-f])[0-9a-f]{32}$|^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_PLACE = re.compile(r"\[([A-Z][A-Z_]*)\]")
REDACTED_SPAN_NAME = "phizero.redacted"


class _Scrubber:
    def __init__(self, guard: PHIGuard):
        self.guard = guard
        self.labels: Counter = Counter()

    def text(self, s: str) -> str:
        if len(s) < 3 or _ID.match(s):
            return s
        out = self.guard.scrub(s)
        if out != s:
            self.labels.update(Counter(_PLACE.findall(out)) - Counter(_PLACE.findall(s)))
        return out

    def tree(self, v: Any, key: str | None = None) -> Any:
        if key in KEEP_KEYS:
            return v
        if isinstance(v, str):
            return self.text(v)
        if isinstance(v, dict):
            if key == "vars":  # frame variables (if the app turned them on): every value is text that may hold PHI
                return {k: self.text(x if isinstance(x, str) else repr(x)) for k, x in v.items()}
            return {k: self.tree(x, k) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [self.tree(x) for x in v]
        return v

    def attrs(self, attrs: dict[str, Any] | None) -> dict[str, Any]:
        out = {}
        for k, v in (attrs or {}).items():
            if _KEEP_ATTR.match(k) or not isinstance(v, (str, list, tuple)):
                out[k] = v
            elif isinstance(v, str):
                out[k] = self.text(v)
            else:
                out[k] = [self.text(x) if isinstance(x, str) else x for x in v]
        return out

    def record(self, hop: str, engine: str | None) -> None:
        self.guard.ledger.add(hop, "scrubbed", engine=engine, labels=list(self.labels.elements()))


def make_before_send(guard: PHIGuard, engine: str | None = "sentry") -> Callable[[dict, dict], dict | None]:
    """Error and message events: every value is scrubbed except KEEP_KEYS (frame names, files, lines, ids)."""
    def before_send(event: dict, hint: dict) -> dict | None:
        try:
            s = _Scrubber(guard)
            out = s.tree(event)
            s.record("sentry:event", engine)
            return out
        except Exception:
            guard.ledger.add("sentry:event", "blocked", engine=engine, reason="scrub failed; event dropped")
            return None
    return before_send


def make_before_send_span(guard: PHIGuard, engine: str | None = "sentry") -> Callable[[dict, dict], dict]:
    """Spans: name and attribute values scrubbed (gen_ai.*, http.*, db.* and the rest); SDK and code attributes kept.
    Sentry keeps only the name and attributes a hook returns; the status is an enum (ok / error)."""
    def before_send_span(span: dict, hint: dict) -> dict:
        try:
            s = _Scrubber(guard)
            out = dict(span)
            out["name"] = s.text(span.get("name") or "")
            out["attributes"] = s.attrs(span.get("attributes"))
            s.record("sentry:span", engine)
            return out
        except Exception:
            guard.ledger.add("sentry:span", "blocked", engine=engine, reason="scrub failed; span emptied")
            return {**span, "name": REDACTED_SPAN_NAME, "attributes": {}}
    return before_send_span


def make_before_breadcrumb(guard: PHIGuard, engine: str | None = "sentry") -> Callable[[dict, dict], dict | None]:
    """Breadcrumbs (log lines, HTTP calls, clicks): message and data scrubbed; category, type and level kept."""
    def before_breadcrumb(crumb: dict, hint: dict) -> dict | None:
        try:
            s = _Scrubber(guard)
            out = s.tree(crumb)
            s.record("sentry:breadcrumb", engine)
            return out
        except Exception:
            guard.ledger.add("sentry:breadcrumb", "blocked", engine=engine, reason="scrub failed; breadcrumb dropped")
            return None
    return before_breadcrumb


def make_before_send_log(guard: PHIGuard, engine: str | None = "sentry") -> Callable[[dict, dict], dict | None]:
    """Sentry logs: body and attribute values scrubbed (sentry.message.template / .parameter.* too)."""
    def before_send_log(log: dict, hint: dict) -> dict | None:
        try:
            s = _Scrubber(guard)
            out = dict(log)
            out["body"] = s.text(log.get("body") or "")
            out["attributes"] = s.attrs(log.get("attributes"))
            s.record("sentry:log", engine)
            return out
        except Exception:
            guard.ledger.add("sentry:log", "blocked", engine=engine, reason="scrub failed; log dropped")
            return None
    return before_send_log


def sentry_options(guard: PHIGuard, engine: str | None = "sentry") -> dict[str, Any]:
    """Keyword arguments for ``sentry_sdk.init``: the safe preset and the four scrub hooks.
    ``engine`` is the policy engine name the ledger events carry (for ``phizero map``)."""
    return {
        "data_collection": copy.deepcopy(SAFE_DATA_COLLECTION),
        "before_send": make_before_send(guard, engine),
        "before_send_span": make_before_send_span(guard, engine),
        "before_breadcrumb": make_before_breadcrumb(guard, engine),
        "before_send_log": make_before_send_log(guard, engine),
    }


__all__ = ["SAFE_DATA_COLLECTION", "KEEP_KEYS", "sentry_options", "make_before_send", "make_before_send_span",
           "make_before_breadcrumb", "make_before_send_log"]
