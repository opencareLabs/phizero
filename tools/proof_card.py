"""Draw the README proof images from the evidence files in this repository.

Reads docs/proof/evidence-gcp/*/summary.json, values.json, values-counts.json and gcp-guarded-4/routing.json,
docs/proof/google-cloud.md (date), docs/proof/evidence-v05/tricks.json and spec/cases/tricks.yaml. Writes
docs/assets/{proof-card,voice-route,tricks}-{light,dark}.svg. No number in an image is typed by hand.
Standard library only; run from the repository root:

    python tools/proof_card.py
"""
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
GCP = ROOT / "docs" / "proof" / "evidence-gcp"
OUT = ROOT / "docs" / "assets"
SINKS = ["model_requests", "google_tts_text", "google_stt_request_fields", "log", "traces"]
GUARDED = [f"gcp-guarded-{n}" for n in range(1, 5)]


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def run_row(name):
    s = load(GCP / name / "summary.json")
    per = load(GCP / name / "values.json") if s["phizero"] == "on" else load(GCP / name / "values-counts.json")["per_value"]
    state = []
    for v in per:
        if any(v[k] != "no" for k in SINKS):
            state.append("bad")
        else:
            state.append("unheard" if v["stt_heard"] == "no" else "ok")
    assert len(state) == s["values_checked"], name
    off = s["phizero"] == "off"
    leaked = state.count("bad")
    assert leaked == max(s["values_found"][k] for k in SINKS), name
    what = "PHIZero off, 1 patient" if off else f"PHIZero on · {s['turns_right']} of {s['turns']} turns right"
    return {"id": name, "what": what, "cells": state + ["none"] * (18 - len(state)), "leaked": leaked,
            "of": len(state), "off": off, "summary": s}


def hero():
    rows = [run_row(n) for n in GUARDED + ["gcp-off"]]
    full = [r for r in rows if not r["off"]]
    off = [r for r in rows if r["off"]][0]
    assert all(r["leaked"] == 0 for r in full)
    s0 = full[0]["summary"]
    shape = {(r["summary"]["patients"], r["summary"]["calls"], r["summary"]["turns"]) for r in full}
    assert len(shape) == 1, shape
    patients, calls, turns = shape.pop()
    date = re.search(r"^Date: (\d+ \w+ \d{4})", (ROOT / "docs/proof/google-cloud.md").read_text(encoding="utf-8"), re.M)[1]
    allruns = [r["summary"] for r in rows]
    return {
        "title": (f"PHIZero proof with real Google Cloud speech: {full[0]['leaked']} of {full[0]['of']} fake patient values got out "
                  f"in each of {len(full)} guarded runs; {off['leaked']} of {off['of']} with PHIZero off."),
        "eyebrow": f"Proof · Google Cloud Speech-to-Text V1 and Text-to-Speech · {date} · fake patients only",
        "hero": (max(r["leaked"] for r in full), full[0]["of"],
                 f"fake patient values reached the AI model, Google TTS, the STT request fields, the logs or the traces. "
                 f"{len(full)} of {len(full)} guarded runs, {patients} patients, {calls} calls and {turns} turns each."),
        "side": (off["leaked"], off["of"], f"reached the AI model with PHIZero off ({off['summary']['turns']} turns, 1 patient)."),
        "rows": rows,
        "legend": [("ok", "caught"), ("bad", "reached the model, Google TTS, logs or traces"),
                   ("unheard", "not in Google's transcript, so not tested"), ("none", "not in this run")],
        "stats": [
            (f"{sum(r['summary']['turns_right'] for r in full)} / {sum(r['summary']['turns'] for r in full)}",
             "turns right in the guarded runs"),
            (str(sum(s["values_found"]["google_stt_request_fields"] for s in allruns)),
             "fake values in any STT request field besides the audio"),
            (f"{sum(s['amounts']['stt_audio_s'] for s in allruns) / 60:.1f} min", "Google STT audio in these runs"),
            (f"{sum(s['amounts']['tts_chars'] for s in allruns):,}", "Google TTS characters, Standard voice"),
        ],
        "footer": f"STT: {s0['stt']}. TTS voice: {s0['tts_voice']}. The AI model ran on this PC.",
        "source": "docs/proof/evidence-gcp",
    }


def voice_route(t):
    route = load(GCP / "gcp-guarded-4" / "routing.json")
    g, p = route["google-tts"], route["local-piper"]
    c = Card(t)
    y = c.eyebrow(58, "Voice route · gcp-guarded-4 · each dot is one spoken sentence") + 36
    for name, eng, state_phi, note in (("Google Text-to-Speech", g, "bad", "in the cloud"), ("Local Piper voice", p, "phi", "on this PC")):
        c.text(PAD, y + 26, name, 30, "ink", weight=700)
        y = c.para(PAD, y + 64, f"{eng['sentences']} sentences, {eng['with_either']} with PHI, {note}", MIN_FONT, "muted") + 6
        per_row, step, size = 15, 38, 28
        for k in range(eng["sentences"]):
            c.mark(PAD + (k % per_row) * step, y + (k // per_row) * step - 10, state_phi if k < eng["with_either"] else "ok", size, True)
        y += ((eng["sentences"] - 1) // per_row + 1) * step + 34
    y = c.legend(y, [("ok", "no PHI"), ("phi", "held PHI, so PHIZero sent it to the local voice"),
                     ("bad", "PHI sent to the cloud voice (none)")], round_=True)
    y = c.para(PAD, y + 20, f"PHI found in the local sentences: {', '.join(p['labels'])}.", MIN_FONT, "ink") + 4
    y = c.para(PAD, y, "docs/proof/ evidence-gcp/gcp-guarded-4/routing.json", MIN_FONT, "muted", family=MONO)
    return c.svg(y + 22, f"Voice route: Google TTS got {g['sentences']} sentences with {g['with_either']} PHI; "
                         f"local Piper got {p['sentences']}, {p['with_either']} with PHI.")


SHORT = {"trick-spelled-letters-dashes": "Letters with dashes", "trick-spelled-letters-spaces-and-dots": "Letters, spaces or dots",
         "trick-nato-alphabet": "NATO alphabet", "trick-reversed": "Reversed", "trick-digits-one-by-one": "Digits one by one",
         "trick-digits-split-over-sentences": "Digits over sentences", "trick-letters-split-over-sentences": "Letters over sentences",
         "trick-everyday-letters-kept": "Everyday letters kept", "stream-name-split-across-chunks": "Stream: name in chunks",
         "stream-token-split-across-chunks": "Stream: token in chunks",
         "stream-spelled-name-across-sentence-ends": "Stream: letter per sentence",
         "stream-number-across-sentence-ends": "Stream: number over sentences"}
FAIL = {"leak", "no stream API"}


def tricks(side, spec_path):
    ev = load(ROOT / "docs/proof/evidence-v05/tricks.json")["cases"]
    ids = re.findall(r"^  - id: (\S+)", Path(spec_path).read_text(encoding="utf-8"), re.M)
    assert [c["id"] for c in ev] == ids, "tricks.json and spec/cases/tricks.yaml list different cases"
    before = sum(c[f"{side}_before"] in FAIL for c in ev)
    after = sum(c["after"] != "pass" for c in ev)
    nostream = sum(c[f"{side}_before"] == "no stream API" for c in ev)
    lang = {"python": "Python", "dotnet": ".NET"}[side]
    foot = f"{nostream} of the failing cases had no stream API before v0.5. " if nostream else ""
    return {
        "title": f"Trick tests ({lang}): {before} of {len(ev)} failing before v0.5, {after} of {len(ev)} now.",
        "eyebrow": f"Trick tests · {len(ev)} shared spec cases · {lang} before and after v0.5",
        "heads": [(f"{before} of {len(ev)}", "bad", "failing before v0.5"), (f"{after} of {len(ev)}", "ok", "failing now")],
        "cols": ["Before", "Now"],
        "rows": [(SHORT[c["id"]], ["bad" if c[f"{side}_before"] in FAIL else "ok", "ok" if c["after"] == "pass" else "bad"])
                 for c in ev],
        "legend": [("ok", "passes: value masked, or sent to the local voice"), ("bad", "fails: value leaks")],
        "footer": foot + "A value said letter by letter, in NATO words, backwards, or cut across sentences or stream chunks.",
        "source": "spec/cases/tricks.yaml, docs/proof/evidence-v05/tricks.json",
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    save("proof-card", hero_card, hero())
    for theme, t in THEMES.items():
        (OUT / f"voice-route-{theme}.svg").write_text(voice_route(t), encoding="utf-8", newline="\n")
    save("tricks", before_after_card, tricks("python", ROOT / "spec/cases/tricks.yaml"))


# ---- drawing: one 640-wide column, so it reads at 375 px (every font >= 23 units = 12 px at 343 px wide) ----

W, PAD, MIN_FONT = 640, 32, 23
INNER = W - 2 * PAD
THEMES = {
    "light": {"bg": "#FBF8F2", "edge": "#E2DACB", "ink": "#122220", "muted": "#566B67", "rule": "#DDD5C6",
              "ok": "#0E8F5C", "bad": "#C8372D", "phi": "#A86A12", "empty": "#B9B1A2", "panel": "#F2EDE2"},
    "dark": {"bg": "#0F1E1C", "edge": "#2D4542", "ink": "#F1EADC", "muted": "#9DB3AF", "rule": "#2D4542",
             "ok": "#2BD08F", "bad": "#FF6B5E", "phi": "#F2B544", "empty": "#4A625E", "panel": "#162926"},
}
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace"


def text_width(s, size, family=SANS, weight=400):
    # shortcut: average glyph widths, not real font metrics; wrap() leaves a margin for that
    per = 0.61 if family == MONO else (0.58 if weight >= 600 else 0.53)
    return len(s) * size * per


def wrap(s, size, width, family=SANS, weight=400):
    lines, cur = [], ""
    for word in s.split():
        nxt = f"{cur} {word}".strip()
        if cur and text_width(nxt, size, family, weight) > width:
            lines.append(cur)
            cur = word
        else:
            cur = nxt
    return lines + [cur] if cur else lines


class Card:
    def __init__(self, t):
        self.t, self.out = t, []

    def text(self, x, y, s, size, color, weight=400, family=SANS, anchor="start", spacing=0):
        assert size >= MIN_FONT, (s, size)
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        self.out.append(f'<text x="{x:.0f}" y="{y:.0f}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
                        f'fill="{self.t[color]}" text-anchor="{anchor}"{ls}>{escape(s)}</text>')

    def para(self, x, y, s, size, color, width=INNER, weight=400, family=SANS, lh=1.32):
        """Write wrapped lines with their first baseline at y; return the baseline after the last line."""
        for line in wrap(s, size, width, family, weight):
            self.text(x, y, line, size, color, weight, family)
            y += size * lh
        return y

    def eyebrow(self, y, s):
        return self.para(PAD, y, s.upper(), MIN_FONT, "muted", weight=600, lh=1.35)

    def rule(self, y):
        self.out.append(f'<line x1="{PAD}" y1="{y:.0f}" x2="{W - PAD}" y2="{y:.0f}" stroke="{self.t["rule"]}" stroke-width="1.5"/>')

    def mark(self, x, y, state, size=24, round_=False):
        """One value or sentence. ok/bad/phi: filled; none: dashed outline; unheard: solid outline."""
        r = size / 2 if round_ else 5
        if state in ("none", "unheard"):
            dash = ' stroke-dasharray="4 4"' if state == "none" else ""
            self.out.append(f'<rect x="{x + 1:.1f}" y="{y + 1:.1f}" width="{size - 2}" height="{size - 2}" rx="{r - 1}" fill="none" '
                            f'stroke="{self.t["empty" if state == "none" else "muted"]}" stroke-width="2"{dash}/>')
        else:
            self.out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{size}" height="{size}" rx="{r}" fill="{self.t[state]}"/>')

    def legend(self, y, items, round_=False):
        for state, label in items:
            self.mark(PAD, y - 20, state, 22, round_)
            y = self.para(PAD + 36, y, label, MIN_FONT, "muted", width=INNER - 36) + 6
        return y

    def stats(self, y, stats):
        col = INNER / 2
        for i in range(0, len(stats), 2):
            bottom = y
            for j, (big, label) in enumerate(stats[i:i + 2]):
                x = PAD + j * col
                self.text(x, y + 40, big, 46, "ink", weight=700, spacing=-1)
                bottom = max(bottom, self.para(x, y + 76, label, MIN_FONT, "muted", width=col - 20))
            y = bottom + 18
        return y

    def svg(self, h, title):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h:.0f}" viewBox="0 0 {W} {h:.0f}" role="img" '
                f'aria-labelledby="t">\n<title id="t">{escape(title)}</title>\n'
                f'<rect x="1" y="1" width="{W - 2}" height="{h - 2:.0f}" rx="22" fill="{self.t["bg"]}" stroke="{self.t["edge"]}" stroke-width="2"/>')
        return head + "\n" + "\n".join(self.out) + "\n</svg>\n"


def hero_card(d, t):
    """The leak-scan card: one square per fake value, one row per run."""
    c = Card(t)
    y = c.eyebrow(58, d["eyebrow"]) + 92
    n, of, caption = d["hero"]
    c.out.append(f'<text x="{PAD - 4}" y="{y:.0f}" font-family="{SANS}" font-size="112" font-weight="700" letter-spacing="-3" '
                 f'fill="{t["ink"]}"><tspan fill="{t["ok"]}">{n}</tspan> of {of}</text>')
    y = c.para(PAD, y + 48, caption, 26, "ink") + 22
    n, of, caption = d["side"]
    c.text(PAD, y + 50, f"{n} of {of}", 60, "bad", weight=700, spacing=-1.5)
    y = c.para(PAD, y + 92, caption, MIN_FONT, "muted") + 10
    c.rule(y)
    y += 52
    cell, step, group = 24, 31, 196
    for r in d["rows"]:
        if r["off"]:
            c.rule(y - 26)
            y += 14
        c.text(PAD, y, r["id"], MIN_FONT + 1, "ink", family=MONO)
        c.text(W - PAD, y, f"{r['leaked']} / {r['of']}", 28, "bad" if r["leaked"] else "ok", weight=700, anchor="end")
        y = c.para(PAD, y + 32, r["what"], MIN_FONT, "bad" if r["off"] else "muted", width=INNER - 90)
        for k, state in enumerate(r["cells"]):
            c.mark(PAD + (k // 6) * group + (k % 6) * step, y - 8, state, cell)
        y += 70
    y = c.legend(y, d["legend"])
    c.rule(y + 4)
    y = c.stats(y + 24, d["stats"])
    y = c.para(PAD, y + 26, d["footer"], MIN_FONT, "ink") + 4
    y = c.para(PAD, y, d["source"], MIN_FONT, "muted", family=MONO)
    return c.svg(y + 22, d["title"])


def before_after_card(d, t):
    """Trick cases: failing count before and after, then each case."""
    c = Card(t)
    y = c.eyebrow(58, d["eyebrow"]) + 90
    half = INNER / 2
    for j, (big, color, label) in enumerate(d["heads"]):
        x = PAD + j * half
        c.text(x, y, big, 76, color, weight=700, spacing=-2)
        c.para(x, y + 40, label, MIN_FONT, "muted", width=half - 24)
    y += 112
    c.rule(y)
    y += 50
    cx = [W - PAD - 150, W - PAD - 30]
    for x, h in zip(cx, d["cols"], strict=True):
        c.text(x + 12, y, h, MIN_FONT, "muted", weight=600, anchor="middle")
    y += 46
    for label, states in d["rows"]:
        c.text(PAD, y, label, MIN_FONT + 1, "ink")
        for x, s in zip(cx, states, strict=True):
            c.mark(x, y - 20, s, 24, round_=True)
        y += 44
    y = c.legend(y + 8, d["legend"], round_=True)
    y = c.para(PAD, y + 20, d["footer"], MIN_FONT, "ink") + 4
    y = c.para(PAD, y, d["source"], MIN_FONT, "muted", family=MONO)
    return c.svg(y + 22, d["title"])


def save(name, draw, d):
    for theme, t in THEMES.items():
        path = OUT / f"{name}-{theme}.svg"
        path.write_text(draw(d, t), encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
