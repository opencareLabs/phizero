"""Part 7: eval results leave as scores only; free text is blocked."""

import json

import pytest

from phizero.evals import fake_patients
from phizero.export import ExportBlocked, ScoresOnlyGate
from phizero.leakscan import scan_files


def _results(p):
    return {"scenario": "booking", "run_id": "booking-0-1797241664996", "pass_rate": 1.0, "verdict": "pass",
            "turn_ms": [1721, 1802], "notes": f"caller {p.name} confirmed {p.dob_spoken}"}


def test_without_gate_free_text_leaks(tmp_path):
    p = fake_patients(1)[0]
    f = tmp_path / "scores.json"
    f.write_text(json.dumps(_results(p)))
    assert scan_files([f], p.secrets())["secrets_found"] >= 2


def test_gate_blocks_free_text(guard, tmp_path):
    p = fake_patients(1)[0]
    gate = ScoresOnlyGate(guard.policy.export, guard)
    with pytest.raises(ExportBlocked) as e:
        gate.export(_results(p), tmp_path / "scores.json")
    assert e.value.violations == ["$.notes"]
    assert not (tmp_path / "scores.json").exists()


def test_gate_passes_scores(guard, tmp_path):
    p = fake_patients(1)[0]
    r = _results(p)
    r.pop("notes")
    out = ScoresOnlyGate(guard.policy.export, guard).export(r, tmp_path / "scores.json")
    assert scan_files([out], p.secrets())["secrets_found"] == 0


def test_gate_blocks_phi_shaped_like_an_id(guard):
    p = fake_patients(1)[0]
    s = guard.session("id")
    s.note_agent_turn("What is your insurance member ID?")
    s.mask(f"It is {p.member_id}.")
    s.note_agent_turn("Who am I speaking with?")
    s.mask(f"This is {p.name}.")
    gate = ScoresOnlyGate(guard.policy.export, guard)
    assert gate.violations({"member": p.member_id}) == ["$.member"]
    assert gate.violations({f"caller_{p.last}": 1}) == ["$.<key>"]
