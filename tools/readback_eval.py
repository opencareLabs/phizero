"""Read-back gate eval (v0.8): run spec/readback-evals.yaml with the gate on and off and write counts only.

    python tools/readback_eval.py docs/proof/evidence-v08/readback-python.json
    python tools/readback_eval.py docs/proof/evidence-v081/readback-set-python.json spec/readback-set.yaml   # v0.8.1, ~200 replies

Fake callers ask what is on file; the agent's replies go to Session.for_tts. Counts per run: replies, held
("I can't read that out"), partial, passed, leaks (a record value read out in full where it should not be) and
over-blocks (a reply that should pass and was held). The .NET package runs the same scripts (Evals.ReadBack).
"""
import datetime
import json
import subprocess
import sys
from pathlib import Path

import yaml

from phizero import PHIGuard, load_policy
from phizero.detect import Detector
from phizero.evals import readback_evals
from phizero.policy import Detection

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "spec"


def main(out: str, scripts_file: str = "spec/readback-evals.yaml") -> None:
    det = Detector(Detection(spacy_model="en_core_web_lg"))
    scripts = yaml.safe_load((ROOT / scripts_file).read_text(encoding="utf-8"))

    def factory():
        return PHIGuard(load_policy(SPEC / "test-policy.yaml"), detector=det)

    runs = [readback_evals(factory, scripts, gate=g) for g in (True, False)]
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    doc = {"about": __doc__.strip().splitlines()[0], "date_utc": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "phizero": "python", "commit": commit, "scripts_file": scripts_file, "runs": runs}
    Path(out).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    for r in runs:
        print({k: v for k, v in r.items() if k != "wrong"}, "wrong:", r["wrong"])


if __name__ == "__main__":
    main(*sys.argv[1:3])
