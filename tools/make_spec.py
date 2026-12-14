"""Write spec/fake-patients.yaml and spec/cases/patients.yaml (golden call scripts).

The fake patients come from phizero.evals (every value invented). The golden cases mask each
caller answer of each call script with the agent's question as context; `expect` is the
masked text both name-finder models (en_core_web_lg, en_core_web_md) agree on. Where they
differ, the case keeps only the leak check and the labels both found.

    python tools/make_spec.py
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from phizero import PHIGuard, Policy
from phizero.detect import Detector
from phizero.evals import SCRIPTS, fake_patients
from phizero.policy import Detection

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "spec"
TOKEN = re.compile(r"\[([A-Z][A-Z_]*)_\d+\]")


def patients_doc() -> dict:
    out = []
    for p in fake_patients(10):
        out.append({"first": p.first, "last": p.last, "name": p.name, "dob_spoken": p.dob_spoken, "mrn": p.mrn,
                    "phone": p.phone, "street_no": p.street_no, "street": p.street, "town": p.town,
                    "address": p.address, "member_id": p.member_id,
                    "secrets": [{"value": s.value, "label": s.label} for s in p.secrets()]})
    return {"about": "Fake patients. Every name and number is invented (phizero.evals.fake_patients, seed 7).",
            "patients": out}


def run(model: str) -> dict[str, list[str]]:
    guard = PHIGuard(Policy(), detector=Detector(Detection(spacy_model=model)))
    res = {}
    for i, p in enumerate(fake_patients(3)):
        for kind in SCRIPTS:
            s = guard.session(f"{kind}-{i}")
            outs = []
            for agent, caller in p.script(kind):
                s.note_agent_turn(agent)
                outs.append(s.mask(caller))
            res[f"{kind}-{i}"] = outs
    return res


def golden() -> dict:
    lg, md = run("en_core_web_lg"), run("en_core_web_md")
    cases = []
    for i, p in enumerate(fake_patients(3)):
        for kind in SCRIPTS:
            key = f"{kind}-{i}"
            steps = []
            for (agent, caller), a, b in zip(p.script(kind), lg[key], md[key], strict=True):
                steps.append({"agent_turn": agent})
                step = {"mask": caller}
                if a == b:
                    step["expect"] = a
                else:
                    la, lb = TOKEN.findall(a), TOKEN.findall(b)
                    if la == lb:
                        step["labels"] = la
                step["no_leak"] = [s.value for s in p.secrets()]
                steps.append(step)
            cases.append({"id": f"patient-{i}-{kind}", "about": f"{p.name} (fake), {kind} call script", "steps": steps})
    return {"about": "Golden call scripts: each caller answer masked with the agent question as context.",
            "cases": cases}


def dump(doc: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(doc, sort_keys=False, width=200, allow_unicode=True), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    dump(patients_doc(), SPEC / "fake-patients.yaml")
    dump(golden(), SPEC / "cases" / "patients.yaml")
    print("wrote", SPEC / "fake-patients.yaml", SPEC / "cases" / "patients.yaml")
