"""Ready-made PHI mask functions for LLM tracing tools: Langfuse and LangSmith.

Both tools trace whole agent state (inputs, outputs, metadata, errors), not only the model call.
Each function masks values with ``guard.scrub`` (known values from the vault, sound-alike names,
the detector) and keeps keys, roles, ids and the ``[NAME_1]`` token shape, so a trace still reads.

    from langfuse import Langfuse
    lf = Langfuse(mask=langfuse_mask(guard), mask_otel_spans=langfuse_mask_otel_spans(guard))

    from langsmith import Client
    ls = Client(anonymizer=langsmith_anonymizer(guard))   # inputs, outputs, metadata and error text

Limits (from the tools' own APIs, langfuse 5.3 and langsmith 0.18, read 2026-12-21):
* Langfuse ``mask_otel_spans`` can change span attributes only, not span names or events. Put
  ``phizero.logs.PHIScrubSpanProcessor`` in front of other OpenTelemetry exporters for those.
* A mask that fails returns a fixed placeholder, never the raw data.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .guard import PHIGuard
from .sentry import _Scrubber

MASK_FAILED = "[PHIZERO_MASK_FAILED]"


def _mask_tree(guard: PHIGuard, data: Any, hop: str, engine: str | None) -> Any:
    try:
        s = _Scrubber(guard)
        out = s.tree(data)
        s.record(hop, engine)
        return out
    except Exception:
        guard.ledger.add(hop, "blocked", engine=engine, reason="scrub failed; value replaced")
        return MASK_FAILED


def langfuse_mask(guard: PHIGuard, engine: str | None = "langfuse") -> Callable[..., Any]:
    """For ``Langfuse(mask=...)``: called on every observation's input, output and metadata."""
    def mask(*, data: Any, **kwargs: Any) -> Any:
        return _mask_tree(guard, data, "langfuse", engine)
    return mask


def langfuse_mask_otel_spans(guard: PHIGuard, engine: str | None = "langfuse") -> Callable[..., Any]:
    """For ``Langfuse(mask_otel_spans=...)``: scrubs the string attributes of every exported span,
    including spans from third-party OpenTelemetry instrumentations (gen_ai.*, llm.*, http.*)."""
    from langfuse.types import MaskOtelSpansResult, OtelSpanPatch

    def mask_otel_spans(*, params) -> MaskOtelSpansResult:
        patches = {}
        for ident, span in params.spans.items():
            try:
                s = _Scrubber(guard)
                changed = {}
                for k, v in s.attrs(dict(span.attributes)).items():
                    if v != span.attributes.get(k):
                        changed[k] = tuple(v) if isinstance(v, list) else v
                s.record("langfuse", engine)
                if changed:
                    patches[ident] = OtelSpanPatch(set_attributes=changed)
            except Exception:
                guard.ledger.add("langfuse", "blocked", engine=engine, reason="scrub failed; attributes dropped")
                patches[ident] = OtelSpanPatch(delete_attributes=tuple(span.attributes))
        return MaskOtelSpansResult(span_patches=patches)
    return mask_otel_spans


def langsmith_anonymizer(guard: PHIGuard, engine: str | None = "langsmith") -> Callable[[dict], dict]:
    """For ``langsmith.Client(anonymizer=...)``: LangSmith runs it on run inputs, outputs, metadata
    and the error string (exception text and traceback)."""
    def anonymizer(data: dict) -> dict:
        out = _mask_tree(guard, data, "langsmith", engine)
        return out if isinstance(out, dict) else {k: MASK_FAILED for k in data}
    return anonymizer


__all__ = ["langfuse_mask", "langfuse_mask_otel_spans", "langsmith_anonymizer", "MASK_FAILED"]
