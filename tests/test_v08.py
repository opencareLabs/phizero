"""v0.8: card, PIN and secret rules, never speak a token, read-back gate, memory hop, vendor map inputs."""

from __future__ import annotations

from .conftest import make_policy


def test_mask_events_name_the_engine(guard):
    s = guard.session("v08-engine")
    s.mask("My name is Marisol Quentaro.", previous_turn="", engine="cloud-llm")
    ev = [e for e in guard.ledger.events if e.action == "masked"][-1]
    assert ev.engine == "cloud-llm"
    assert ev.labels  # labels only, never values


def test_observability_and_memory_kinds_are_accepted():
    pol = make_policy(engines=make_policy().model_dump()["engines"] + [
        {"name": "sentry", "kind": "observability", "vendor": "sentry"},
        {"name": "vector-db", "kind": "memory"},
    ])
    assert pol.engine("sentry").kind == "observability"
    assert pol.engine("vector-db").kind == "memory"
