"""Make the README proof images from the evidence files in this repository. No number in an image is typed by hand.

Reads docs/proof/evidence-gcp/*/summary.json and gcp-guarded-4/routing.json (Google Cloud and voice route),
docs/proof/evidence-v06/pipecat-phone/*/summary.json (phone test),
docs/proof/evidence-v05/tricks.json and spec/cases/tricks.yaml (trick tests). Writes
docs/assets/{proof-card,voice-route,phone-test,tricks}.png. Drawing is in tools/proof_cards.py (needs Pillow and Edge or
Chrome). Run from the repository root:

    python tools/proof_card.py
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof_cards import card, render  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GCP = ROOT / "docs" / "proof" / "evidence-gcp"
OUT = ROOT / "docs" / "assets"
GUARDED = [f"gcp-guarded-{n}" for n in range(1, 5)]


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def google():
    on = [load(GCP / n / "summary.json") for n in GUARDED]
    off = load(GCP / "gcp-off" / "summary.json")
    of = {s["values_checked"] for s in on}
    assert len(of) == 1
    of = of.pop()
    sinks = [("bot", "AI model", "model_requests"), ("mic", "Speech request", "google_stt_request_fields"),
             ("scroll-text", "Logs", "log"), ("activity", "Traces", "traces"), ("volume-2", "Voice", "google_tts_text")]
    worst = [max(s["values_found"][k] for s in on) for _, _, k in sinks]
    offn = [off["values_found"][k] for _, _, k in sinks]
    return card(f"Patient values that got through to Google (of {of})", [(i, t) for i, t, _ in sinks],
                [(f"PHIZero<br>{len(on)} runs", True, [("ok", n) for n in worst]),
                 (f"Off<br>(of {off['values_checked']})", False, [("bad" if n else "zero", n) for n in offn])],
                label_w=150)


def voice_route():
    r = load(GCP / "gcp-guarded-4" / "routing.json")
    g, p = r["google-tts"], r["local-piper"]
    return card("Where spoken sentences went",
                [("cloud", "Google voice"), ("laptop", "Local voice")],
                [("Clean", True, [("plain", g["sentences"] - g["with_either"]), ("plain", p["sentences"] - p["with_either"])]),
                 ("Has PHI", False, [("bad" if g["with_either"] else "ok", g["with_either"]), ("local", p["with_either"])])],
                label_w=220)


TRICK_KIND = {"trick-spelled-letters-dashes": "Spelled", "trick-spelled-letters-spaces-and-dots": "Spelled",
              "trick-nato-alphabet": "Spelled", "trick-letters-split-over-sentences": "Spelled",
              "trick-everyday-letters-kept": "Spelled", "trick-reversed": "Reversed",
              "trick-digits-one-by-one": "Digits", "trick-digits-split-over-sentences": "Digits",
              "stream-name-split-across-chunks": "Stream", "stream-token-split-across-chunks": "Stream",
              "stream-spelled-name-across-sentence-ends": "Stream", "stream-number-across-sentence-ends": "Stream"}
KINDS = [("spell-check", "Spelled"), ("undo-2", "Reversed"), ("hash", "Digits"), ("audio-waveform", "Stream")]
FAIL = {"leak", "no stream API"}


def tricks(side, spec_path=None):
    ev = load(ROOT / "docs/proof/evidence-v05/tricks.json")["cases"]
    if spec_path:
        ids = re.findall(r"^  - id: (\S+)", Path(spec_path).read_text(encoding="utf-8"), re.M)
        assert [c["id"] for c in ev] == ids, "tricks.json and spec/cases/tricks.yaml list different cases"
    assert {c["id"] for c in ev} == set(TRICK_KIND)

    def lane(bad):
        return [sum(bad(c) for c in ev if TRICK_KIND[c["id"]] == k) for _, k in KINDS]
    before = lane(lambda c: c[f"{side}_before"] in FAIL)
    now = lane(lambda c: c["after"] != "pass")
    return card(f"Trick tests that leaked, by kind ({len(ev)} tests)", KINDS,
                [("v0.5", True, [("ok" if n == 0 else "bad", n) for n in now]),
                 ("Before<br>v0.5", False, [("bad" if n else "zero", n) for n in before])])


def phone():
    """The Pipecat phone-style test (examples/pipecat-clinic-bot/phone_test.py), PHIZero on and off."""
    ev = ROOT / "docs" / "proof" / "evidence-v06" / "pipecat-phone"
    on, off = load(ev / "guarded" / "summary.json"), load(ev / "off" / "summary.json")
    sinks = [("bot", "AI model", "phi_to_llm"), ("volume-2", "Cloud voice", "phi_to_cloud_tts"),
             ("scroll-text", "Logs", "phi_to_logs"), ("activity", "Traces", "phi_to_traces")]
    return card(f"Phone test: details that got through (of {on['phi_values']})", [(i, t) for i, t, _ in sinks],
                [("PHIZero", True, [("ok" if on[k] == 0 else "bad", on[k]) for _, _, k in sinks]),
                 (f"Off<br>(of {off['phi_values']})", False, [("bad" if off[k] else "zero", off[k]) for _, _, k in sinks])],
                label_w=150)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    render(google(), OUT / "proof-card.png")
    render(voice_route(), OUT / "voice-route.png")
    render(phone(), OUT / "phone-test.png")
    render(tricks("python", ROOT / "spec/cases/tricks.yaml"), OUT / "tricks.png")


if __name__ == "__main__":
    main()
