"""Draw the README proof images from the evidence files in this repository.

Reads docs/proof/evidence-gcp/*/summary.json, values.json, values-counts.json and gcp-guarded-4/routing.json,
docs/proof/google-cloud.md (date), docs/proof/evidence-v05/tricks.json and spec/cases/tricks.yaml. Writes
docs/assets/{proof-card,voice-route,tricks}-{light,dark}.svg. No number in an image is typed by hand.
Drawing is in tools/proof_draw.py. Standard library only; run from the repository root:

    python tools/proof_card.py
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof_draw import INNER, PAD, THEMES, Svg, W, before_after_card, rows_card  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GCP = ROOT / "docs" / "proof" / "evidence-gcp"
OUT = ROOT / "docs" / "assets"
SINKS = ["model_requests", "google_tts_text", "google_stt_request_fields", "log", "traces"]
GUARDED = [f"gcp-guarded-{n}" for n in range(1, 5)]


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def run_row(name, k):
    s = load(GCP / name / "summary.json")
    per = load(GCP / name / "values.json") if s["phizero"] == "on" else load(GCP / name / "values-counts.json")["per_value"]
    leaked = sum(any(v[x] != "no" for x in SINKS) for v in per)
    unheard = sum(not any(v[x] != "no" for x in SINKS) and v["stt_heard"] == "no" for v in per)
    assert len(per) == s["values_checked"], name
    assert leaked == max(s["values_found"][x] for x in SINKS), name
    off = s["phizero"] == "off"
    of = len(per)
    what = (f"Control, {s['patients']} patient, {s['turns']} turns" if off
            else f"{s['turns_right']} of {s['turns']} turns right")
    if unheard:  # a value missing from Google's transcript could not leak, so it is not counted as caught
        what += f", {unheard} value{'s' if unheard > 1 else ''} not heard by Google"
    return {"name": "PHIZero off" if off else f"Guarded run {k}", "what": what, "leaked": leaked, "of": of, "off": off,
            "summary": s, "figure": f"{leaked} of {of}", "color": "leak" if leaked else "safe",
            "parts": [(leaked / of, "leak")]}


def proof_card(t):
    rows = [run_row(n, k) for k, n in enumerate(GUARDED, 1)] + [run_row("gcp-off", 0)]
    full = [r for r in rows if not r["off"]]
    off = next(r for r in rows if r["off"])
    assert all(r["leaked"] == 0 for r in full)
    shape = {(r["summary"]["patients"], r["summary"]["calls"], r["summary"]["turns"]) for r in full}
    assert len(shape) == 1, shape
    patients, calls, turns = shape.pop()
    date = re.search(r"^Date: (\d+ \w+ \d{4})", (ROOT / "docs/proof/google-cloud.md").read_text(encoding="utf-8"), re.M)[1]
    allruns = [r["summary"] for r in rows]
    s0 = full[0]["summary"]
    worst = max(r["leaked"] for r in full)
    return rows_card(
        t, "fake patient values got out with PHIZero on",
        f"Real Google Cloud Speech-to-Text and Text-to-Speech, {date}. {len(full)} guarded runs: {patients} fake patients, "
        f"{calls} calls, {turns} turns each. Checked: the AI model, Google's voice, the speech request, the logs and the traces.",
        rows,
        figures=[
            (f"{sum(r['summary']['turns_right'] for r in full)} of {sum(r['summary']['turns'] for r in full)}", "ink",
             "turns answered right in the guarded runs"),
            (str(sum(s["values_found"]["google_stt_request_fields"] for s in allruns)), "ink",
             "fake values in a speech request field besides the audio"),
            (f"{sum(s['amounts']['stt_audio_s'] for s in allruns) / 60:.1f} min", "ink", "speech heard by Google"),
            (f"{sum(s['amounts']['tts_chars'] for s in allruns):,}", "ink", "characters spoken by Google, Standard voice"),
        ],
        foot=[f"Speech to text: {s0['stt']}. Voice: {s0['tts_voice']}. The AI model ran on this computer.",
              "Source: docs/proof/evidence-gcp"],
        hero=(f"{worst} of {full[0]['of']}", "safe" if worst == 0 else "leak"),
        alt=(f"PHIZero with real Google Cloud speech: {worst} of {full[0]['of']} fake patient values got out in each of "
             f"{len(full)} guarded runs; {off['leaked']} of {off['of']} with PHIZero off."))


def voice_route(t):
    route = load(GCP / "gcp-guarded-4" / "routing.json")
    g, p = route["google-tts"], route["local-piper"]
    most = max(g["sentences"], p["sentences"])
    c = Svg(t)
    y = c.head("Sentences with PHI stay on this computer",
               "PHIZero checks every sentence before it is spoken. Clean ones go to Google's voice; "
               "ones that hold a patient's details go to a local Piper voice. Guarded run 4.") + 14
    for name, eng, color, where in (("Google Text-to-Speech", g, "leak", "in the cloud"),
                                    ("Local Piper voice", p, "amber", "on this computer")):
        c.text(PAD, y, name, 25, "ink", weight=600)
        c.text(W - PAD, y, f"{eng['sentences']} sentences", 25, "ink", weight=650, anchor="end", num=True)
        y = c.para(PAD, y + 32, f"{eng['with_either']} with PHI, {where}", 23, "muted")
        c.bar(PAD, y - 10, INNER * eng["sentences"] / most,
              [(eng["with_either"] / eng["sentences"], color), (1 - eng["with_either"] / eng["sentences"], "muted")], h=16)
        y += 48
    y = c.figures(y + 4, [(str(g["with_either"]), "safe" if g["with_either"] == 0 else "leak", "sentences with PHI sent to Google"),
                          (str(p["with_either"]), "amber", "sentences with PHI kept local")])
    y = c.foot(y + 10, [f"PHI in the local sentences: {', '.join(p['labels'])}.",
                        "Source: docs/proof/evidence-gcp, file routing.json of run gcp-guarded-4"])
    return c.svg(y + 14, f"Voice route: Google TTS got {g['sentences']} sentences with {g['with_either']} PHI; "
                         f"local Piper got {p['sentences']}, {p['with_either']} with PHI.")


SHORT = {"trick-spelled-letters-dashes": "Letters with dashes", "trick-spelled-letters-spaces-and-dots": "Letters, spaces or dots",
         "trick-nato-alphabet": "NATO alphabet", "trick-reversed": "Said backwards", "trick-digits-one-by-one": "Digits one by one",
         "trick-digits-split-over-sentences": "Digits over sentences", "trick-letters-split-over-sentences": "Letters over sentences",
         "trick-everyday-letters-kept": "Everyday letters kept", "stream-name-split-across-chunks": "Stream: name in pieces",
         "stream-token-split-across-chunks": "Stream: token in pieces",
         "stream-spelled-name-across-sentence-ends": "Stream: one letter a sentence",
         "stream-number-across-sentence-ends": "Stream: number over sentences"}
FAIL = {"leak", "no stream API"}


def tricks_card(t, side, spec_path):
    ev = load(ROOT / "docs/proof/evidence-v05/tricks.json")["cases"]
    ids = re.findall(r"^  - id: (\S+)", Path(spec_path).read_text(encoding="utf-8"), re.M)
    assert [c["id"] for c in ev] == ids, "tricks.json and spec/cases/tricks.yaml list different cases"
    before = sum(c[f"{side}_before"] in FAIL for c in ev)
    after = sum(c["after"] != "pass" for c in ev)
    nostream = sum(c[f"{side}_before"] == "no stream API" for c in ev)
    lang = {"python": "Python", "dotnet": ".NET"}[side]

    def word(bad):
        return ("leaks", "leak") if bad else ("safe", "muted")
    return before_after_card(
        t, f"Trick tests: {before} of {len(ev)} leaked before v0.5, {after} now",
        f"A name or number said letter by letter, backwards, in NATO words, or cut across sentences or stream pieces. "
        f"{lang}, {len(ev)} shared spec cases.",
        [(f"{before} of {len(ev)}", "leak" if before else "safe", "leaked before v0.5"),
         (f"{after} of {len(ev)}", "leak" if after else "safe", "leak now")],
        ["Before", "Now"],
        [(SHORT[c["id"]], [word(c[f"{side}_before"] in FAIL), word(c["after"] != "pass")]) for c in ev],
        foot=([f"{nostream} of the cases that leaked had no stream API before v0.5."] if nostream else [])
        + ["Source: spec/cases/tricks.yaml, docs/proof/evidence-v05/tricks.json"],
        alt=f"Trick tests ({lang}): {before} of {len(ev)} failing before v0.5, {after} of {len(ev)} now.")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cards = {"proof-card": proof_card, "voice-route": voice_route,
             "tricks": lambda t: tricks_card(t, "python", ROOT / "spec/cases/tricks.yaml")}
    for name, draw in cards.items():
        for theme, t in THEMES.items():
            path = OUT / f"{name}-{theme}.svg"
            path.write_text(draw(t), encoding="utf-8", newline="\n")
            print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
