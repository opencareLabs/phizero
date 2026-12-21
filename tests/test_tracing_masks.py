"""Langfuse and LangSmith traces leave with no PHI. Both SDKs run offline: Langfuse exports to an
in-memory OpenTelemetry exporter, LangSmith posts to a fake HTTP session."""

import itertools
import json

import pytest

from phizero.leakscan import Secret, scan_text
from phizero.tracing_masks import MASK_FAILED, langfuse_mask, langfuse_mask_otel_spans, langsmith_anonymizer

_KEYS = itertools.count()
SECRETS = [Secret("Quentaro", "NAME"), Secret("5552104491", "PHONE"), Secret("44729183", "MRN")]
LINE = "turn heard: this is Marisol Quentaro, call me on 555 210 4491, MRN 44729183"


def _seed(guard):
    s = guard.session("trace")
    s.note_agent_turn("Who am I speaking with?")
    s.mask("This is Marisol Quentaro.")


def _langfuse(**kw):
    langfuse = pytest.importorskip("langfuse")
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exp = InMemorySpanExporter()
    # one client per public key lives in the process: a new key gives this test its own exporter
    lf = langfuse.Langfuse(public_key=f"pk-lf-test-{next(_KEYS)}", secret_key="sk-lf-test", base_url="http://127.0.0.1:9",
                           span_exporter=exp, **kw)
    with lf.start_as_current_observation(name="llm", as_type="generation", input={"messages": [{"role": "user", "content": LINE}]},
                                         metadata={"caller": "Marisol Quentaro"}) as obs:
        obs.update(output=f"Thanks, I booked {LINE}")
    lf.flush()
    spans = exp.get_finished_spans()
    assert spans, "Langfuse exported no span"
    out = json.dumps([dict(s.attributes) for s in spans], default=str)
    lf.shutdown()
    return out


def test_langfuse_without_phizero_leaks():
    assert len(scan_text(_langfuse(), SECRETS)) == 3


def test_langfuse_mask(guard):
    _seed(guard)
    out = _langfuse(mask=langfuse_mask(guard))
    assert scan_text(out, SECRETS) == [] and '\\"role\\": \\"user\\"' in out and "[NAME]" in out
    assert guard.ledger.count("langfuse", "scrubbed") >= 2


def test_langfuse_mask_otel_spans(guard):
    pytest.importorskip("langfuse")
    _seed(guard)
    out = _langfuse(mask_otel_spans=langfuse_mask_otel_spans(guard))
    assert scan_text(out, SECRETS) == []


class _FakeSession:
    """Stands in for requests.Session: keeps every request body, answers 200."""

    def __init__(self):
        self.bodies: list[str] = []
        self.headers = {}

    def request(self, method, url, *a, **kw):
        import requests

        body = kw.get("data") or kw.get("json") or b""
        self.bodies.append(body.decode("utf-8", "replace") if isinstance(body, bytes) else json.dumps(body, default=str))
        r = requests.Response()
        r.status_code, r._content, r.url = 200, b"{}", url
        return r

    def close(self):
        pass

    def mount(self, *a, **k):
        pass


def _langsmith(**kw):
    langsmith = pytest.importorskip("langsmith")
    sess = _FakeSession()
    c = langsmith.Client(api_key="lsv2-test", api_url="http://127.0.0.1:9", session=sess, auto_batch_tracing=False, **kw)
    c.create_run("book", {"transcript": LINE}, "llm", outputs={"reply": f"Booked {LINE}"},
                 extra={"metadata": {"caller": "Marisol Quentaro"}}, error=f"ValueError: no slot for {LINE}")
    return "\n".join(sess.bodies)


def test_langsmith_without_phizero_leaks():
    assert len(scan_text(_langsmith(), SECRETS)) == 3


def test_langsmith_anonymizer(guard):
    _seed(guard)
    out = _langsmith(anonymizer=langsmith_anonymizer(guard))
    assert "transcript" in out and "ValueError" in out
    assert scan_text(out, SECRETS) == []


def test_tokens_keep_their_shape_and_failures_hide_everything(guard):
    assert langsmith_anonymizer(guard)({"x": "Booked [NAME_1]"}) == {"x": "Booked [NAME_1]"}

    class Broken:
        class ledger:  # noqa: N801
            @staticmethod
            def add(*a, **k):
                pass

        def scrub(self, text):
            raise RuntimeError("detector down")

    assert langsmith_anonymizer(Broken())({"x": LINE}) == {"x": MASK_FAILED}
    assert langfuse_mask(Broken())(data=LINE) == MASK_FAILED
