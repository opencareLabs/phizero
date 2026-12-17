"""Draw the README proof card from the demo run data in docs/.

Reads docs/v03-demo-runs.json, docs/livekit-audio-test.json, docs/overmask-v03.json and
docs/demo-report.md. Writes docs/assets/proof-card-light.svg and docs/assets/proof-card-dark.svg.
No number in the card is typed by hand. Standard library only; run from the repository root:

    python tools/proof_card.py
"""
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = DOCS / "assets"

THEMES = {
    "light": {"bg": "#FBF8F2", "edge": "#E2DACB", "ink": "#122220", "muted": "#566B67", "rule": "#DDD5C6",
              "ok": "#0E8F5C", "bad": "#C8372D", "empty": "#B9B1A2"},
    "dark": {"bg": "#0F1E1C", "edge": "#2D4542", "ink": "#F1EADC", "muted": "#9DB3AF", "rule": "#2D4542",
             "ok": "#2BD08F", "bad": "#FF6B5E", "empty": "#4A625E"},
}
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace"


def load(name):
    return json.loads((DOCS / name).read_text(encoding="utf-8-sig"))


def row(rid, what, planted, found, off):
    state = ["bad" if i in found else "ok" for i in range(planted)]
    return {"id": rid, "what": what, "cells": state + ["none"] * (18 - planted), "leaked": len(found), "of": planted, "off": off}


def gather():
    runs = load("v03-demo-runs.json")
    lk = load("livekit-audio-test.json")
    om = load("overmask-v03.json")["known"]
    version = re.search(r"PHIZero (\d+\.\d+\.\d+)", (DOCS / "demo-report.md").read_text(encoding="utf-8-sig"))[1]
    rows, guarded = [], []
    for name, r in runs.items():
        scan = r["scan"]
        found = {f["index"] for x in scan["files"] for f in x["found"]}
        assert len(found) == scan["secrets_found"], name
        off = r["verdict"] == "FAIL"
        rows.append(row(name, "local Whisper · " + ("PHIZero off" if off else "PHIZero on"), scan["secrets_checked"], found, off))
        if not off:
            guarded.append(r)
    lk_found = sum(v["found"] for k, v in lk.items() if isinstance(v, dict) and "found" in v)
    rows.insert(len(guarded), row("livekit-audio", "LiveKit, WebRTC audio · PHIZero on", lk["phi_values_planted"], set(range(lk_found)), False))
    full = [r for r in rows if not r["off"] and r["of"] == 18]
    off = [r for r in rows if r["off"]]
    assert all(r["leaked"] == 0 for r in rows if not r["off"]) and len(off) == 1
    shape = {(g["calls"], g["turns"]) for g in guarded}
    assert len(shape) == 1, shape
    calls, turns = shape.pop()
    unguarded = next(r for r in runs.values() if r["verdict"] == "FAIL")
    attempts = max(g["outbound_attempts_outside_network"] for g in guarded)
    got_out = max(g["external_connections_succeeded"] for g in guarded)
    return {
        "eyebrow": f"Proof · PHIZero {version} demo · real local model · no route out · fake patients only",
        "hero": (max(r["leaked"] for r in full), full[0]["of"],
                 ["fake patient values found in what left the agent:", "model requests and replies, cloud TTS, logs,",
                  f"traces, export. {len(full)} of {len(full)} guarded runs, {calls} calls and {turns} turns each."]),
        "side": (off[0]["leaked"], off[0]["of"],
                 ["found with PHIZero off", f"(same demo, {unguarded['calls']} calls, {unguarded['turns']} turns)"]),
        "rows": rows,
        "stats": [
            (f"{sum(g['verdict'] == 'PASS' for g in guarded)} / {len(guarded)}", ["proof reports PASS,", "guarded runs"]),
            (f"{got_out} / {attempts}", ["outside connection tries", "that got out, each run"]),
            (f"{lk['caller']['turns_ok']} / {lk['caller']['turns']}", ["turns right over LiveKit,", "real WebRTC audio"]),
            (f"{om['non_phi_words_lost']} / {om['non_phi_words']}", ["everyday words lost", "in tool results"]),
        ],
        "footer": (f"Model: {guarded[0]['llm_mode'].split(':', 1)[1]}, local llama.cpp on CPU, in Docker on an internal network. "
                   f"Careless export: {guarded[0]['careless_export']}."),
        "source": "Source: docs/v03-demo-runs.json, docs/livekit-audio-test.json, docs/overmask-v03.json",
        "col2": "SPEECH · GUARD",
        "legend_ok": "caught: not found in anything that left the agent",
        "hero_where": "each of the guarded demo runs",
    }


def svg(d, t):
    w, pad = 1200, 56
    out = []
    add = out.append

    def text(x, y, s, size, color, family=SANS, weight=400, anchor="start", spacing=0):
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        add(f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" fill="{color}" '
            f'text-anchor="{anchor}"{ls}>{escape(s)}</text>')

    rows = d["rows"]
    grid_top, row_h, gap = 380, 46, 16
    last_row = grid_top + (len(rows) - 1) * row_h + gap
    legend_y = last_row + 62
    rule2 = legend_y + 30
    stats_y = rule2 + 64
    footer_y = stats_y + 88
    h = footer_y + 56

    text(pad, 72, d["eyebrow"].upper(), 16, t["muted"], weight=600, spacing=1.6)
    # hero: the guarded result
    n, of, lines = d["hero"]
    add(f'<text x="{pad - 4}" y="196" font-family="{SANS}" font-size="120" font-weight="700" letter-spacing="-3" fill="{t["ink"]}">'
        f'<tspan fill="{t["ok"]}">{n}</tspan> of {of}</text>')
    for i, line in enumerate(lines):
        text(pad, 240 + i * 30, line, 22, t["ink"])
    # side: the control
    n, of, lines = d["side"]
    sx = 760
    add(f'<text x="{sx}" y="160" font-family="{SANS}" font-size="72" font-weight="700" letter-spacing="-1.5" fill="{t["bad"]}">{n} of {of}</text>')
    text(sx, 200, lines[0], 20, t["ink"])
    text(sx, 228, lines[1], 18, t["muted"])
    add(f'<line x1="{pad}" y1="312" x2="{w - pad}" y2="312" stroke="{t["rule"]}" stroke-width="1"/>')

    # value grid: one square per fake value, three patients of six values each
    cx, cell, step, group = 620, 18, 23, 151
    text(pad, 350, "RUN", 14, t["muted"], weight=600, spacing=1.4)
    text(240, 350, d["col2"], 14, t["muted"], weight=600, spacing=1.4)
    for p in range(3):
        text(cx + p * group, 350, f"PATIENT {p}", 14, t["muted"], weight=600, spacing=1.4)
    text(w - pad, 350, "REACHED", 14, t["muted"], weight=600, anchor="end", spacing=1.4)
    for i, r in enumerate(rows):
        y = grid_top + i * row_h + (gap if r["off"] else 0)
        text(pad, y + 14, r["id"], 18, t["ink"], family=MONO)
        text(240, y + 14, r["what"], 18, t["bad"] if r["off"] else t["muted"])
        for k, state in enumerate(r["cells"]):
            x = cx + (k // 6) * group + (k % 6) * step
            if state == "none":
                add(f'<rect x="{x + 0.75}" y="{y + 0.75}" width="{cell - 1.5}" height="{cell - 1.5}" rx="4" fill="none" '
                    f'stroke="{t["empty"]}" stroke-width="1.5" stroke-dasharray="3 3"/>')
            else:
                add(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="4" fill="{t[state]}"/>')
        text(w - pad, y + 15, f"{r['leaked']} / {r['of']}", 22, t["bad"] if r["leaked"] else t["ok"], weight=700, anchor="end")
    # legend
    lx = pad
    for state, label in (("ok", d["legend_ok"]),
                         ("bad", "reached the AI model"), ("none", "not in this run")):
        if state == "none":
            add(f'<rect x="{lx + 0.75}" y="{legend_y - 13.25}" width="12.5" height="12.5" rx="3" fill="none" stroke="{t["empty"]}" '
                f'stroke-width="1.5" stroke-dasharray="3 3"/>')
        else:
            add(f'<rect x="{lx}" y="{legend_y - 14}" width="14" height="14" rx="3" fill="{t[state]}"/>')
        text(lx + 22, legend_y, label, 16, t["muted"])
        lx += 22 + len(label) * 8.2 + 34
    add(f'<line x1="{pad}" y1="{rule2}" x2="{w - pad}" y2="{rule2}" stroke="{t["rule"]}" stroke-width="1"/>')
    # stats
    col = (w - 2 * pad) / len(d["stats"])
    for i, (big, label) in enumerate(d["stats"]):
        x = pad + i * col
        text(x, stats_y, big, 46, t["ink"], weight=700, spacing=-1)
        for j, line in enumerate(label):
            text(x, stats_y + 32 + j * 22, line, 17, t["muted"])
    text(pad, footer_y, d["footer"], 17, t["ink"])
    text(pad, footer_y + 26, d["source"], 15, t["muted"])

    alt = (f"PHIZero proof card. {d['hero'][0]} of {d['hero'][1]} fake patient values reached the AI model, cloud TTS, logs or traces "
           f"in {d['hero_where']}; {d['side'][0]} of {d['side'][1]} reached the model with PHIZero off.")
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
            f'aria-labelledby="t">\n<title id="t">{escape(alt)}</title>\n'
            f'<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="20" fill="{t["bg"]}" stroke="{t["edge"]}"/>')
    return head + "\n" + "\n".join(out) + "\n</svg>\n"


def main():
    d = gather()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, theme in THEMES.items():
        path = OUT / f"proof-card-{name}.svg"
        path.write_text(svg(d, theme), encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
