"""Run every shared case in spec/cases/ (the .NET tests in opencareLabs/phizero-dotnet run the same files)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from phizero import PHIGuard, load_policy
from phizero.evals import fake_patients
from phizero.leakscan import Secret, scan_text_detail

SPEC = Path(__file__).resolve().parents[1] / "spec"
PATIENTS = yaml.safe_load((SPEC / "fake-patients.yaml").read_text(encoding="utf-8"))["patients"]
TOKEN = re.compile(r"\[([A-Z][A-Z_]*)(?:_\d+)?\]")
CASES = [c for f in sorted((SPEC / "cases").glob("*.yaml"))
         for c in yaml.safe_load(f.read_text(encoding="utf-8"))["cases"]]


def test_spec_patients_match_evals():
    for p, q in zip(PATIENTS, fake_patients(10), strict=True):
        assert (p["name"], p["mrn"], p["phone"], p["address"], p["member_id"], p["dob_spoken"]) == \
            (q.name, q.mrn, q.phone, q.address, q.member_id, q.dob_spoken)


def check(step: dict, out: str) -> None:
    if "expect" in step:
        assert out == step["expect"]
    if "labels" in step:
        assert TOKEN.findall(out) == step["labels"], out
    for s in step.get("present", []):
        assert s in out, (s, out)
    for s in step.get("absent", []):
        assert s not in out, (s, out)
    if "starts_with" in step:
        assert out.startswith(step["starts_with"]), out
    if "no_leak" in step:
        assert scan_text_detail(out, [Secret(v) for v in step["no_leak"]]) == {}, out


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_spec_case(case, detector):
    guard = PHIGuard(load_policy(SPEC / "test-policy.yaml"), detector=detector)
    s = guard.session("s")
    last = ""
    for step in case["steps"]:
        prev = step.get("previous_turn")  # missing: the last agent turn; "": no context
        if "agent_turn" in step:
            s.note_agent_turn(step["agent_turn"])
        elif "remember" in step:
            s.remember(step["remember"]["label"], step["remember"]["value"])
        elif "remember_patients" in step:
            for p in PATIENTS[:step["remember_patients"]]:
                s.remember("NAME", p["name"])
                s.remember("ADDRESS", p["address"])
        elif "watch" in step:
            s.watch(step["watch"]["label"], step["watch"]["values"])
        elif "guard_watch_patients" in step:
            guard.watch("NAME", [p["name"] for p in PATIENTS[:step["guard_watch_patients"]]])
        elif "unsure" in step:
            s.note_unsure(step["unsure"])
        elif "mask" in step:
            last = s.mask(step["mask"], previous_turn=prev)
            check(step, last)
        elif "scrub" in step:
            check(step, guard.scrub(step["scrub"]))
        elif "tool_result" in step:
            check(step, s.tool_result(step["tool"], step["tool_result"]))
        elif "unmask" in step:
            check(step, s.unmask(step["unmask"]))
        elif "unmask_last" in step:
            back = s.unmask(last)
            for value, n in step["count"].items():
                assert back.count(value) == n, back
        elif "for_tts" in step:
            r = s.for_tts(step["for_tts"], step["engine"])
            assert (r.engine, r.action) == (step["route"]["engine"], step["route"]["action"])
            check(step, r.text)
        elif "tts_stream" in step:
            st = s.tts_stream(step["engine"])
            routes = [r for chunk in step["tts_stream"] for r in st.push(chunk)] + st.end()
            check(step, "".join(r.text for r in routes if r.engine == step["sent_to"]))
        else:
            raise ValueError(f"unknown step {step}")
