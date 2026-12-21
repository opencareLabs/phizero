"""`phizero map`: vendor, hop, BAA/DPA flag and PHI count per engine from a run."""

import argparse
import json

from phizero import Policy
from phizero.ledger import Ledger
from phizero.vendor_map import add_parser, build

from .conftest import BASE

ENGINES = BASE["engines"] + [
    {"name": "sentry", "kind": "observability", "endpoint": "https://o1.ingest.sentry.io", "vendor": "sentry"},
    {"name": "langfuse", "kind": "observability", "endpoint": "https://us.cloud.langfuse.com", "vendor": "langfuse",
     "settings": {"baa_or_dpa": True}},
    {"name": "cloud-stt", "kind": "stt", "phi_allowed": True, "endpoint": "https://stt.example.com", "vendor": "deepgram",
     "settings": {"baa_or_dpa": True, "mip_opt_out": True}},
    {"name": "self-tts", "kind": "tts", "phi_allowed": True, "endpoint": "http://10.0.0.5:8880", "settings": {"self_hosted": True}},
]


def _pol():
    return Policy.model_validate({**BASE, "engines": ENGINES})


def _rows(m):
    return {r["engine"]: r for r in m["rows"]}


def test_map_counts_and_flags(guard):
    s = guard.session("c1")
    s.note_agent_turn("Who am I speaking with?")
    s.mask("This is Marisol Quentaro.", engine="cloud-llm")
    s.for_tts("Thanks [NAME_1], you are booked.", "cloud-tts")  # routed to local-kokoro
    guard.ledger.add("sentry:event", "scrubbed", engine="sentry", labels=["NAME", "PHONE"])
    guard.ledger.add("trace", "rehydrated", engine="sentry", labels=["NAME"])  # a real value reached Sentry
    guard.ledger.add("log", "scrubbed")  # no engine: listed apart
    m = build(_pol(), guard.ledger)
    r = _rows(m)
    assert r["cloud-llm"]["phi_masked"] >= 1 and r["cloud-llm"]["phi_sent"] == 0 and r["cloud-llm"]["status"] == "ok"
    assert r["local-kokoro"]["phi_sent"] >= 1 and r["local-kokoro"]["remote"] is False and r["local-kokoro"]["status"] == "ok"
    assert r["sentry"]["status"] == "FAIL" and r["sentry"]["phi_sent_labels"] == {"NAME": 1} and r["sentry"]["phi_masked"] == 2
    assert r["langfuse"]["status"] == "not watched" and r["cloud-stt"]["status"] == "not watched"
    assert r["self-tts"]["remote"] is False
    assert m["unattributed"] == [{"hop": "log", "action": "scrubbed", "events": 1}]
    assert m["result"] == "FAIL" and m["map_version"] == 1


def test_baa_covers_a_vendor_that_got_phi():
    led = Ledger()
    led.add("tts", "rehydrated", engine="langfuse", labels=["NAME"])
    led.add("stt", "rehydrated", engine="ghost-engine", labels=["DOB"])  # not in the policy
    r = _rows(build(_pol(), led))
    assert r["langfuse"]["status"] == "ok"
    assert r["ghost-engine"]["status"] == "FAIL" and r["ghost-engine"]["vendor"] == "?"


def test_leak_scan_counts_as_phi_sent(tmp_path):
    (tmp_path / "sentry-export.json").write_text('{"message": "caller Marisol Quentaro"}', encoding="utf-8")
    (tmp_path / "secrets.json").write_text(json.dumps([{"value": "Marisol Quentaro", "label": "NAME"}]), encoding="utf-8")
    pol_file = tmp_path / "p.yaml"
    pol_file.write_text(json.dumps({**BASE, "engines": ENGINES}), encoding="utf-8")  # JSON is YAML
    ap = argparse.ArgumentParser()
    add_parser(ap.add_subparsers(dest="cmd"))
    out = tmp_path / "map.json"
    args = ap.parse_args(["map", "--policy", str(pol_file), "--scan", f"sentry={tmp_path / 'sentry-export.json'}",
                          "--secrets", str(tmp_path / "secrets.json"), "--json", str(out)])
    assert args.fn(args) == 1
    r = _rows(json.loads(out.read_text(encoding="utf-8")))
    assert r["sentry"]["leaks_found"] == 1 and r["sentry"]["status"] == "FAIL" and r["sentry"]["watched"] is True
    assert "Quentaro" not in out.read_text(encoding="utf-8")  # counts only
