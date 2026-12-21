"""Make the README proof images from the evidence files in this repository. No number in an image is typed by hand.

Reads docs/proof/evidence-gcp-v08/*/summary.json and gcp-v1-guarded-1/routing.json (Google Cloud with Speech-to-Text
V1, free tier, and voice route; v0.8, not run again), docs/proof/evidence-v081/pipecat-phone/*/summary.json (phone test),
docs/proof/evidence-v081/tricks.json and spec/cases/tricks.yaml (trick tests), docs/proof/evidence-v081/shared-vault-python.json
(shared vault), docs/proof/evidence-v081/benchmark-*.json (VoiceSafeKit SpokenPII held-out set, default and keep-dates)
and readback-set-python.json (read-back gate, 200 replies). Writes docs/assets/{proof-card,voice-route,phone-test,tricks,shared-vault,benchmark,read-back}.png. Drawing is in tools/proof_cards.py (needs
Pillow and Edge or Chrome). Run from the repository root:

    python tools/proof_card.py
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof_cards import card, render  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GCP = ROOT / "docs" / "proof" / "evidence-gcp-v08"  # Speech-to-Text V1 (free tier), v0.8
V08 = ROOT / "docs" / "proof" / "evidence-v08"
V081 = ROOT / "docs" / "proof" / "evidence-v081"  # phone test, tricks, vault, benchmark, read-back set: rerun on v0.8.1
OUT = ROOT / "docs" / "assets"
GUARDED = ["gcp-v1-guarded-1"]


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def google():
    on = [load(GCP / n / "summary.json") for n in GUARDED]
    off = load(GCP / "gcp-v1-off" / "summary.json")
    of = {s["values_checked"] for s in on}
    assert len(of) == 1
    of = of.pop()
    assert all(s.get("local_tts") == "local-kokoro" and s["stt"].startswith("speech_v1") for s in on + [off]), "not a v0.8 V1 run"
    sinks = [("bot", "AI model", "model_requests"), ("mic", "Speech request", "google_stt_request_fields"),
             ("scroll-text", "Logs", "log"), ("activity", "Traces", "traces"), ("volume-2", "Voice", "google_tts_text")]
    worst = [max(s["values_found"][k] for s in on) for _, _, k in sinks]
    offn = [off["values_found"][k] for _, _, k in sinks]
    return card(f"Patient values that got through to Google (of {of})", [(i, t) for i, t, _ in sinks],
                [("PHIZero<br>v0.8", True, [("ok" if n == 0 else "bad", n) for n in worst]),
                 (f"Off<br>(of {off['values_checked']})", False, [("bad" if n else "zero", n) for n in offn])],
                label_w=150)


def voice_route():
    r = load(GCP / "gcp-v1-guarded-1" / "routing.json")
    g, k = r["google-tts"], r["local-kokoro"]
    return card("Where spoken sentences went (v0.8)",
                [("cloud", "Google voice"), ("laptop", "Local Kokoro")],
                [("Clean", True, [("plain", g["sentences"] - g["with_either"]), ("plain", k["sentences"] - k["with_either"])]),
                 ("Has PHI", False, [("bad" if g["with_either"] else "ok", g["with_either"]), ("local", k["with_either"])])],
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
    ev = load(V081 / "tricks.json")["cases"]
    if spec_path:
        ids = re.findall(r"^  - id: (\S+)", Path(spec_path).read_text(encoding="utf-8"), re.M)
        assert [c["id"] for c in ev] == ids, "tricks.json and spec/cases/tricks.yaml list different cases"
    assert {c["id"] for c in ev} == set(TRICK_KIND)

    def lane(bad):
        return [sum(bad(c) for c in ev if TRICK_KIND[c["id"]] == k) for _, k in KINDS]
    before = lane(lambda c: c[f"{side}_before"] in FAIL)
    now = lane(lambda c: c[f"{side}_v081"] != "pass")
    return card(f"Trick tests that leaked, by kind ({len(ev)} tests)", KINDS,
                [("v0.8.1", True, [("ok" if n == 0 else "bad", n) for n in now]),
                 ("Before<br>v0.5", False, [("bad" if n else "zero", n) for n in before])])


def shared_vault(name, since):
    """tools/vault_proof.py (or the .NET tools/vault-proof): two copies, one Redis-compatible server."""
    v = load(V081 / name)
    c, s = v["call"], v["server_content"]
    masks, sealed = c["values_in_masked_text"] == 0, s["plain_values_found"] == 0 and s["leak_scan_found"] == 0
    unmasks = c["values_put_back_by_b"] == c["values"]
    n = v["concurrent"]
    return card("One shared vault, many app copies",
                [("server", "App copy A"), ("database", "Store"), ("server", "App copy B")],
                [("v0.8.1", True, [("ok" if masks else "bad", "masks"), ("ok" if sealed else "bad", "sealed"),
                                 ("ok" if unmasks else "bad", "unmasks")]),
                 (f"Before<br>{since}", False, [("plain", "masks"), ("zero", "none"), ("bad", "can't")])],
                label_w=140, big=(f"{n['tokens_matched']}/{n['values']}", f"tokens matched on {v['copies']} copies"))


def phone():
    """The Pipecat phone-style test (examples/pipecat-clinic-bot/phone_test.py), PHIZero on and off."""
    ev = V081 / "pipecat-phone"
    on, off = load(ev / "guarded" / "summary.json"), load(ev / "off" / "summary.json")
    sinks = [("bot", "AI model", "phi_to_llm"), ("volume-2", "Cloud voice", "phi_to_cloud_tts"),
             ("scroll-text", "Logs", "phi_to_logs"), ("activity", "Traces", "phi_to_traces")]
    return card(f"Phone test: details that got through (of {on['phi_values']})", [(i, t) for i, t, _ in sinks],
                [("PHIZero<br>v0.8.1", True, [("ok" if on[k] == 0 else "bad", on[k]) for _, _, k in sinks]),
                 (f"Off<br>(of {off['phi_values']})", False, [("bad" if off[k] else "zero", off[k]) for _, _, k in sinks])],
                label_w=150)


def benchmark(mine, label, keep=None):
    """VoiceSafeKit's SpokenPII-ASR held-out set (MIT), scored with VoiceSafeKit's own scorer (tools/spokenpii_bench.py).
    keep: the same run with the keep-dates-and-places setting on. VoiceSafeKit's own row is their published result
    for 0.7.1 on the same file (their README, commit f89d28f)."""
    def row(r):
        return [("ok" if r["pii_protected"] == r["pii_lines"] else "plain", f"{r['pii_protected']}/{r['pii_lines']}"),
                ("local" if r["false_alarms"] else "ok", f"{r['false_alarms']}/{r['no_pii_lines']}")]
    m = load(V081 / mine)
    lanes = [(label, True, row(m))]
    if keep:
        lanes.append(("Keep dates<br>and places", True, row(load(V081 / keep))))
    vsk = [tuple(x) for x in re.findall(r"\((\d+)/(\d+)\)", load(V081 / "voicesafekit-published.json")["row"])]
    lanes.append(("VoiceSafeKit<br>0.7.1", False, [("plain", "/".join(vsk[0])), ("plain", "/".join(vsk[1]))]))
    return card("SpokenPII held-out set (148 lines)", [("shield-check", "PII hidden"), ("message-square-text", "False alarms")],
                lanes, label_w=230)


def read_back(name):
    """The read-back gate (spec/readback-set.yaml): fake callers ask what is on file; about half the replies are safe
    to read back. An over-block (a safe reply held) is amber, not red: nothing leaked."""
    runs = {r["gate"]: r for r in load(V081 / name)["runs"]}
    on, off = runs[True], runs[False]
    return card("Record values read out to a caller not verified",
                [("volume-2", "Read out"), ("shield-check", "Over-blocks")],
                [("Gate on", True, [("ok" if on["leaks"] == 0 else "bad", on["leaks"]), ("ok" if on["over_blocks"] == 0 else "local", on["over_blocks"])]),
                 ("Gate off", False, [("bad" if off["leaks"] else "zero", off["leaks"]), ("zero", off["over_blocks"])])],
                label_w=200, big=(str(on["replies"]), f"fake-caller replies, {on['scripts']} scripts"))


def langfuse():
    """tools/langfuse_local.py: self-hosted Langfuse in Docker, what it stored with the PHIZero mask on and off."""
    on, off = (load(V081 / "langfuse-local" / f"stored-{m}.json") for m in ("on", "off"))
    assert on["traces_stored"] == on["traces_sent"] and off["traces_stored"] == off["traces_sent"]
    stops = [("activity", "API", "phi_in_api"), ("database", "ClickHouse", "phi_in_clickhouse"),
             ("server", "Event files", "phi_in_minio_all_events")]
    return card(f"What Langfuse stored (of {on['phi_values']} values)", [(i, t) for i, t, _ in stops],
                [("PHIZero<br>v0.8.1", True, [("ok" if on[k] == 0 else "bad", on[k]) for _, _, k in stops]),
                 ("Off", False, [("bad" if off[k] else "zero", off[k]) for _, _, k in stops])], label_w=170)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    render(google(), OUT / "proof-card.png")
    render(voice_route(), OUT / "voice-route.png")
    render(phone(), OUT / "phone-test.png")
    render(tricks("python", ROOT / "spec/cases/tricks.yaml"), OUT / "tricks.png")
    render(shared_vault("shared-vault-python.json", "v0.6"), OUT / "shared-vault.png")
    render(benchmark("benchmark-python.json", "PHIZero<br>v0.8.1", "benchmark-python-keep-dates-places.json"), OUT / "benchmark.png")
    render(read_back("readback-set-python.json"), OUT / "read-back.png")
    render(langfuse(), OUT / "langfuse.png")


if __name__ == "__main__":
    main()
