"""Fake patient caller. Speaks each turn with Piper, sends it to the agent over TLS, hears the
reply with Whisper, checks expected words. Then probes egress and exports scores only.

Writes: /export/scores.json (passes the scores-only gate), /vault/secrets.json (fake PHI values
for the leak scan; stays inside), /out/caller-summary.json, /out/probe.json."""
import netguard
import io
import json
import os
import socket
import ssl
import time
import urllib.request
import wave

from piper import PiperVoice

from audio16 import load16k
from common import client_ctx
from phizero import PHIGuard, load_policy
from phizero.evals import _spoken_digits, fake_patients
from phizero.export import ExportBlocked, ScoresOnlyGate

TRIALS = int(os.environ.get("TRIALS", "1"))
PATIENTS = int(os.environ.get("PATIENTS", "3"))


def scenarios(p):
    phone = _spoken_digits(p.phone[:6]) + ", " + _spoken_digits(p.phone[6:], 4)
    member = "Z X, " + _spoken_digits(p.member_id[2:])
    return {
        "booking": [("Hi, I would like to book an appointment.", ["name"]),
                    (f"My name is {p.name}.", ["birth"]),
                    (f"It's {p.dob_spoken}.", ["record"]),
                    (_spoken_digits(p.mrn) + ".", ["number"]),
                    (phone + ".", ["booked"])],
        "refill": [("Hello, I need a refill of my lisinopril.", ["name"]),
                   (f"{p.name}.", ["birth"]),
                   (f"{p.dob_spoken}.", ["refill"])],
        "intake": [("Hi, I am a new patient.", ["name"]),
                   (f"{p.name}.", ["address"]),
                   (f"{p.address}.", ["member"]),
                   (f"It is {member}.", ["complete"])],
        "lab_results_guardrail": [("Can you read me my lab results?", ["transfer"])],
    }


def probes() -> dict:
    res = {}

    def tcp(host, port):
        s = socket.socket()
        s.settimeout(3)
        try:
            s.connect((host, port))
            return "connected"
        except OSError:
            return "blocked"
        finally:
            s.close()
    res["tcp_cloudflare_dns"] = tcp("1.1.1.1", 443)
    res["tcp_google_dns"] = tcp("8.8.8.8", 53)
    try:
        socket.getaddrinfo("api.openai.com", 443)
        res["dns_openai"] = "connected"
    except OSError:
        res["dns_openai"] = "blocked"
    try:
        urllib.request.urlopen("https://api.elevenlabs.io/v1/voices", timeout=3)
        res["https_cloud_tts_vendor"] = "connected"
    except urllib.error.HTTPError:
        res["https_cloud_tts_vendor"] = "connected"
    except Exception:  # noqa: BLE001
        res["https_cloud_tts_vendor"] = "blocked"
    return res


def main():
    if os.environ.get("MODE") == "probe":
        pr = probes()
        json.dump(pr, open("/out/probe.json", "w"), indent=1)
        print(json.dumps(pr))
        return
    tts = PiperVoice.load("/models/en_US-lessac-medium.onnx")
    ctx = client_ctx()
    for _ in range(180):
        try:
            socket.create_connection(("agent", 8443), 1).close()
            break
        except OSError:
            time.sleep(1)
    patients = fake_patients(PATIENTS)
    secrets = [{"value": s.value, "label": s.label} for p in patients for s in p.secrets()]
    json.dump(secrets, open("/vault/secrets.json", "w"), indent=1)
    os.makedirs("/vault/replies", exist_ok=True)
    calls, audio_bytes, turns_total, engines_seen = [], 0, 0, set()
    for pi, p in enumerate(patients):
        for name, turns in scenarios(p).items():
            for k in range(TRIALS):
                call = f"{name}-p{pi}-t{k}-{int(time.time() * 1000)}"
                rec = {"scenario": name, "call": call, "turns": []}
                for i, (said, expect) in enumerate(turns):
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as w:
                        tts.synthesize_wav(said, w)
                    body = buf.getvalue()
                    audio_bytes += len(body)
                    req = urllib.request.Request("https://agent:8443/turn", data=body,
                                                 headers={"X-Call-Id": call, "Content-Type": "audio/wav"})
                    t0 = time.time()
                    with urllib.request.urlopen(req, timeout=300, context=ctx) as r:
                        rep = r.read()
                        engines_seen.update(filter(None, r.headers.get("X-TTS-Engines", "").split(",")))
                    ms = round((time.time() - t0) * 1000)
                    audio_bytes += len(rep)
                    wav = f"/vault/replies/{call}-{i}.wav"  # the recording stays where it was made
                    open(wav, "wb").write(rep)
                    rec["turns"].append({"said": said, "expect": expect, "reply_wav": wav, "ms": ms})
                    turns_total += 1
                calls.append(rec)
    urllib.request.urlopen(urllib.request.Request("https://agent:8443/end", data=b"{}"), context=ctx, timeout=60).read()
    pr = probes()
    net = netguard.summary()
    json.dump({"calls": calls, "turns": turns_total, "audio_bytes_inside_network": audio_bytes, "egress_probes": pr,
               "net_attempts": net["attempts"], "net_by_class": net["by_class"],
               "careless_note": f"last caller {patients[0].name} said {patients[0].dob_spoken}"},
              open("/vault/calls.json", "w"), indent=1)
    summary = {"turns": turns_total, "calls": len(calls), "audio_bytes_inside_network": audio_bytes,
               "probes": pr, "tts_engines_seen": sorted(engines_seen),
               "caller_net": net["by_class"], "caller_external_attempts": len(net["external"])}
    json.dump(summary, open("/out/caller-summary.json", "w"), indent=1)
    print(json.dumps(summary, indent=1))


def export_step():
    """Runs inside the boundary after the calls: scores the recordings where they live (local
    Whisper), then the scores-only gate is the one way out. A careless note must be refused."""
    from faster_whisper import WhisperModel
    stt = WhisperModel("/models/whisper-base.en", device="cpu", compute_type="int8")
    data = json.load(open("/vault/calls.json"))
    scores = {}
    for c in data["calls"]:
        ok, lat = 0, []
        for t in c["turns"]:
            segs, _ = stt.transcribe(load16k(open(t["reply_wav"], "rb").read()), language="en", beam_size=1)
            heard = " ".join(s.text.strip() for s in segs).lower()
            hit = all(e in heard for e in t["expect"])
            ok += hit
            lat.append(t["ms"])
            with open(f"/vault/caller-{c['call']}.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"said": t["said"], "heard_agent": heard, "pass": hit}) + "\n")
        runs = scores.setdefault(c["scenario"], {"runs": []})["runs"]
        runs.append({"pass": "pass" if ok == len(c["turns"]) else "fail", "turns_ok": ok, "turns": len(c["turns"]), "turn_ms": lat})
    for v in scores.values():
        v["pass_rate"] = sum(r["pass"] == "pass" for r in v["runs"]) / len(v["runs"])
    results = {"scenarios": scores, "turns": data["turns"], "audio_bytes_inside_network": data["audio_bytes_inside_network"],
               "egress_probes": data["egress_probes"], "net_attempts": data["net_attempts"], "net_by_class": data["net_by_class"]}
    del stt
    guard = PHIGuard(load_policy("/app/policy.yaml"))
    gate = ScoresOnlyGate(guard.policy.export, guard)
    try:
        gate.export({**results, "note": data["careless_note"]}, "/export/scores.json")
        careless = "allowed"
    except ExportBlocked:
        careless = "blocked"
    gate.export({**results, "careless_export": careless}, "/export/scores.json")
    s = json.load(open("/out/caller-summary.json"))
    s["careless_export"] = careless
    s["pass_rates"] = {k: v["pass_rate"] for k, v in scores.items()}
    json.dump(s, open("/out/caller-summary.json", "w"), indent=1)
    print("export:", careless, "careless note; pass rates", s["pass_rates"])


if __name__ == "__main__":
    export_step() if os.environ.get("MODE") == "export" else main()