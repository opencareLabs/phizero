"""Part 9 (vendor settings), part 8 (proof report) and the CLI."""

import json
from pathlib import Path

import yaml

from phizero import cli
from phizero.policy import Engine
from phizero.vendors import check_engine

EXAMPLE = Path(__file__).parents[1] / "examples" / "policy.yaml"


def _f(**kw):
    return {(f.setting, f.severity) for f in check_engine(Engine(name="e", **kw))}


def test_vendor_traps():
    assert ("enable_logging", "fail") in _f(kind="tts", vendor="elevenlabs")  # vendor default keeps logs
    assert _f(kind="tts", vendor="elevenlabs", settings={"enable_logging": False}) == set()
    assert ("data_logging", "fail") in _f(kind="stt", vendor="google_stt", settings={"data_logging": True})
    assert ("batch_output_storage", "warn") in _f(kind="stt", vendor="azure_speech")
    assert ("mip_opt_out", "fail") in _f(kind="stt", vendor="deepgram")
    assert ("baa_or_dpa", "fail") in _f(kind="stt", vendor="google_stt", phi_allowed=True, endpoint="https://speech.googleapis.com")
    assert ("enable_audio_logging", "fail") in _f(kind="stt", vendor="azure_speech", settings={"enable_audio_logging": True})
    # a PHI-allowed service you run yourself on your closed network needs no BAA/DPA entry
    assert _f(kind="tts", phi_allowed=True, endpoint="https://localtts:8443/tts", settings={"self_hosted": True}) == set()


def test_check_cli(tmp_path, capsys):
    assert cli.main(["check", str(EXAMPLE)]) == 0
    bad = yaml.safe_load(EXAMPLE.read_text())
    bad["engines"].append({"name": "eleven", "kind": "tts", "vendor": "elevenlabs", "endpoint": "ws://api.elevenlabs.io"})
    p = tmp_path / "bad.yaml"
    p.write_text(yaml.safe_dump(bad))
    assert cli.main(["check", str(p), "--json", str(tmp_path / "c.json")]) == 1
    out = capsys.readouterr().out
    assert "FAIL hop eleven" in out and "enable_logging" in out
    assert json.loads((tmp_path / "c.json").read_text())["hops"]


def test_report_cli(guard, tmp_path):
    s = guard.session("r")
    s.note_agent_turn("Who am I speaking with?")
    s.mask("This is Marisol Quentaro.")
    guard.ledger.write_jsonl(tmp_path / "events.jsonl")
    (tmp_path / "export").mkdir()
    (tmp_path / "export" / "scores.json").write_text('{"pass_rate": 1.0}')
    (tmp_path / "secrets.json").write_text(json.dumps([{"value": "Quentaro", "label": "NAME"}]))
    rc = cli.main(["report", "--policy", str(EXAMPLE), "--ledger", str(tmp_path / "events.jsonl"),
                   "--scan", str(tmp_path / "export"), "--secrets", str(tmp_path / "secrets.json"), "--out", str(tmp_path / "rep")])
    assert rc == 0
    rep = json.loads((tmp_path / "rep" / "phizero-report.json").read_text())
    assert rep["verdict"] == "PASS" and rep["leak_scan"]["secrets_found"] == 0
    assert rep["masked_before_llm"] == {"NAME": 1}
    md = (tmp_path / "rep" / "phizero-report.md").read_text()
    assert "Quentaro" not in md and "0 of 1" in md
    # a leaked export flips the verdict
    (tmp_path / "export" / "notes.txt").write_text("caller Quentaro")
    assert cli.main(["report", "--policy", str(EXAMPLE), "--scan", str(tmp_path / "export"),
                     "--secrets", str(tmp_path / "secrets.json"), "--out", str(tmp_path / "rep2")]) == 1
