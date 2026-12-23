<p align="center">
  <img src="docs/assets/phizero-banner.svg" alt="PHIZero: zero PHI leaks across STT, AI, TTS and evals" width="100%">
</p>

<p align="center">
  <a href="https://github.com/opencareLabs/phizero/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/opencareLabs/phizero/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/opencareLabs/phizero"><img alt="OpenSSF Scorecard" src="https://api.scorecard.dev/projects/github.com/opencareLabs/phizero/badge"></a>
  <a href="https://www.bestpractices.dev/projects/18215"><img alt="OpenSSF Best Practices" src="https://www.bestpractices.dev/projects/18215/badge"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue"></a>
  <a href="pyproject.toml"><img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776AB"></a>
  <a href="#quick-start"><img alt="Not on PyPI yet: install from source" src="https://img.shields.io/badge/PyPI-not%20yet%2C%20install%20from%20source-lightgrey"></a>
</p>

PHIZero keeps patient data (PHI / ePHI) out of every hop of a healthcare voice
or AI pipeline: speech-to-text, the AI model, tool calls, text-to-speech, logs,
traces and eval exports. Then it writes a report that shows what reached each hop.

This is the Python library (3.11+). It reads one rules file,
[`spec/rules.yaml`](spec/rules.yaml), and passes the shared test cases in
[`spec/cases/`](spec/cases/). It is not tied to one country: the same policy
file records US (BAA) and EU/UK (DPA) facts.

**.NET version:** [opencareLabs/phizero-dotnet](https://github.com/opencareLabs/phizero-dotnet)
(.NET 10, `IChatClient`, Semantic Kernel, `ILogger`, OpenTelemetry). It reads the
same `spec/` from this repository at a pinned commit and passes the same cases.

> [!IMPORTANT]
> **Not a compliance certification. Not legal advice.** PHIZero lowers what
> leaks and reports what it saw. It does not make a system HIPAA or GDPR
> compliant. You stay responsible for your BAA/DPA, your vendors' settings and
> your own risk review. Alpha software: the last tagged release is v0.3.0, and
> `main` (this README) is v0.8.1. This repository holds fake data only; use fake
> data to try it.

## Contents

[Proof card](#proof-card) ·
[How it works](#how-it-works) ·
[Proof from the demo runs](#proof-from-the-demo-runs) ·
[Quick start](#quick-start) ·
[Features](#features) ·
[Pipecat](#pipecat) ·
[Shared vault](#shared-vault-for-several-app-copies) ·
[LiveKit](#livekit-agents) ·
[Configuration](#configuration) ·
[What it does not do](#what-it-does-not-do) ·
[Compliance](#compliance) ·
[Roadmap](#roadmap) ·
[Contributing](#contributing)

## Proof card

<img src="docs/assets/proof-card.png" alt="Patient values that got through to Google on v0.8 with Speech-to-Text V1, stop by stop: with PHIZero v0.8 0 of 18 at the AI model, speech request, logs, traces and voice; with PHIZero off 4, 0, 4, 4 and 1 of 6." width="760">

| Run on v0.8 (Google Speech-to-Text V1 and Text-to-Speech, free tier, Kokoro voice; not run again on v0.8.1) | Patients, turns | Turns right | Patient values that got out |
|---|---|---|---|
| PHIZero on | 3 patients, 39 turns | 39 of 39 | **0 of 18** |
| PHIZero off (control) | 1 patient, 13 turns | 13 of 13 | AI model 4 of 6 (5 with a sound-alike), speech request 0, logs 4 (5), traces 4 (5), Google voice 1 |

Fake patients only, a local model (Qwen3-4B, llama.cpp, CPU), 21 Dec 2026, on the v0.8 branch (3431d81). Google heard
14 of the 18 values exactly and 4 more as sound-alikes. With PHIZero on, the voice guard also replaced 3 tokens the
model wrote before the call had issued them (it said "that detail", not "name three"; new in v0.8). Speech-to-Text
V1 and Standard voices are in Google's free tier: 52 recognize calls, 2,344 voice characters. Raw evidence:
[docs/proof/evidence-gcp-v08/](docs/proof/evidence-gcp-v08/). This Google run is carried from v0.8: v0.8.1 changes
the shared rules for spoken emails and SSNs, which the Google call scripts do not say, so it was not run again.

Carried from v0.7, not run again (Speech-to-Text V2 has no free tier): the V2 live-streaming run, PHIZero on 0 of
18 at all five stops over 39 turns; off 6, 0, 6, 6 and 1 of 6; first interim result after 0.87 s on average
([evidence-gcp-v07/](docs/proof/evidence-gcp-v07/)).

<img src="docs/proof/media/google-stt-v2-what-the-ai-saw.png" alt="Google speech to text on v0.7 (carried from v0.7), what the AI saw: Google heard Marisol, 1960 and 018 159; the AI got [NAME], [DOB] and [MRN]; 0 leaks." width="760">

The picture above and the clips below are from the v0.7 V2 run. Listen (fake patient, Kokoro voice): [the caller's
audio sent to Google](docs/proof/media/stt-v2-input-caller.mp3), and one reply split by PHIZero: [the sentence with
the name, spoken by local Kokoro](docs/proof/media/reply-local-kokoro.mp3) and [the clean sentence, spoken by the
Google voice](docs/proof/media/reply-cloud-google.mp3).

<img src="docs/assets/voice-route.png" alt="Where spoken sentences went in the v0.8 guarded run: Google voice 52 clean and 0 with PHI; local Kokoro voice 0 clean and 16 with PHI." width="760">

| Guarded run (v0.8) | Google voice | Local Kokoro voice |
|---|---|---|
| Sentences | 52 | 16 |
| With PHI | **0** | 16 (NAME) |

<img src="docs/assets/read-back.png" alt="Read-back gate on v0.8.1, 200 fake-caller replies in 195 scripts: record values read out to a caller not verified, gate on 0 with 5 over-blocks, gate off 100." width="760">

| Read-back gate (v0.8.1, `read_back.enabled: true`), 200 replies | Gate on | Gate off |
|---|---|---|
| Record values (DOB, address, MRN, member ID) read out in full to a caller who is not verified | **0 of 100** | 100 of 100 |
| Replies held ("your date of birth" instead of the value) | 80 | 0 |
| Replies shortened after `set_verified()` ("ending in 5 8") | 25 | 0 |
| Over-blocks: replies that should pass (times, clinician names, what the caller said) and were held | 5 of 100 | 0 of 100 |

The set has 200 fake replies, about half safe to read back (an appointment time with the doctor's name, a visit
date, a value the caller just said) and half not (record values, a prompt injection asking for the full record
number). It is made by [`tools/make_readback_set.py`](tools/make_readback_set.py) into
[`spec/readback-set.yaml`](spec/readback-set.yaml), so the .NET package runs the same 200 replies and gets the same
counts. The 5 over-blocks are all one kind: a visit date from a tool with its year ("July 17th, 2027"), which the
detector tags as a date of birth, so the gate holds it. Run: `python tools/readback_eval.py
docs/proof/evidence-v081/readback-set-python.json spec/readback-set.yaml`, evidence:
[docs/proof/evidence-v081/readback-set-python.json](docs/proof/evidence-v081/readback-set-python.json).

<img src="docs/assets/benchmark.png" alt="SpokenPII held-out set, 148 lines: PHIZero v0.8.1 hid 108 of 108 with 8 of 40 false alarms; with keep dates and places 108 of 108 and 4 of 40; VoiceSafeKit 0.7.1 107 of 108 and 1 of 40." width="760">

| SpokenPII-ASR held-out set (148 lines) | PII hidden | False alarms on lines with no PII |
|---|---|---|
| PHIZero v0.8.1 (Python, `en_core_web_lg`), Safe Harbor default | **108 of 108** | 8 of 40 |
| PHIZero v0.8.1 (Python), `keep_dates_places: true` | **108 of 108** | 4 of 40 |
| PHIZero v0.8.1 (.NET), Safe Harbor default | **108 of 108** | 8 of 40 |
| PHIZero v0.8.1 (.NET), `keep_dates_places: true` | **108 of 108** | 5 of 40 |
| VoiceSafeKit 0.7.1 (their published result) | 107 of 108 | 1 of 40 |

SpokenPII by VoiceSafeKit (MIT, © 2026 Mohamad Kanso), commit f89d28f: 148 synthetic lines read by a TTS voice and
written by speech-to-text, scored with VoiceSafeKit's own scorer (`benchmarks/asr.py`), fetched at that commit and
checked by SHA-256, not stored here. v0.8.1 puts spoken emails ("john underscore doe at example dot com") and SSNs
after "SSN" or "social security" into the shared rules (`spec/rules.yaml`), so both packages now hide all 108 (v0.8:
Python 107, .NET 104). By default the false alarms are dates, times, places, a person's name and a step count;
PHIZero hides dates and places on purpose (HIPAA Safe Harbor), where VoiceSafeKit keeps them. With
`detection.keep_dates_places: true` (for a clinic using expert determination) dates and places stay and the false
alarms drop to 4 (Python) and 5 (.NET); the 108 lines with PII are still all hidden. Run:
`python tools/spokenpii_bench.py run --out bench/` (add `--keep-dates-places` for the second row). Evidence:
[docs/proof/evidence-v081/](docs/proof/evidence-v081/) (`benchmark-*.json`, `voicesafekit-published.json`).

<img src="docs/assets/tricks.png" alt="Trick tests in Python by kind: before v0.5, 3 spelled, 1 reversed and 4 stream tests leaked; on v0.8.1, 0 of 12." width="760">

| Kind | Test | Before v0.5 | v0.8.1 |
|---|---|---|---|
| Spelled | Letters with dashes | **leak** | pass |
| Spelled | Letters, spaces or dots | **leak** | pass |
| Spelled | NATO alphabet | caught | pass |
| Reversed | Said backwards | **leak** | pass |
| Digits | Digits one by one | caught | pass |
| Digits | Digits over sentences | caught | pass |
| Spelled | Letters over sentences | **leak** | pass |
| Spelled | Everyday letters kept | kept | pass |
| Stream | Name in stream pieces | **no stream API** | pass |
| Stream | Token in stream pieces | **no stream API** | pass |
| Stream | One letter a sentence | **no stream API** | pass |
| Stream | Number over sentences | **no stream API** | pass |

The v0.8.1 column is a run of `pytest tests/test_spec.py -k "trick or stream"` on the v0.8.1 branch (21 Dec 2026); the
"before" column is carried from the v0.5 evidence:
[docs/proof/evidence-v081/tricks.json](docs/proof/evidence-v081/tricks.json).

<img src="docs/assets/shared-vault.png" alt="One shared vault for app copies A and B, run on v0.8.1: masks, seals and unmasks across copies; 40 of 40 tokens matched on 2 copies." width="760">

| Shared vault, v0.8.1 run on Valkey 8 | Before v0.6 | v0.8.1 (`RedisVaultStore`) |
|---|---|---|
| Where tokens live | in each app copy | one shared store, any Redis-compatible server |
| Copy B puts back copy A's values | no | yes: 5 of 5 values from a fake call |
| Same tokens when both copies ask at once | no | 40 of 40 |
| Fake values or session ids on the server | in memory | 0 (sealed with AES-256-GCM; keys are HMAC-SHA-256 hashes) |
| Keys with a time to live / left after the call ends | none / process exit | 6 of 6 / 0 |
| A wrong key or a moved sealed value opens anything | n/a | no (0 entries, 0 opened) |

From [`tools/vault_proof.py`](tools/vault_proof.py) on the v0.8.1 branch, two connections to one Valkey 8.1 server:
[docs/proof/evidence-v081/shared-vault-python.json](docs/proof/evidence-v081/shared-vault-python.json).

<img src="docs/assets/phone-test.png" alt="Phone-style Pipecat test on v0.8.1, stop by stop: with PHIZero 0 of 18 details at the AI model, cloud voice, logs and traces; with PHIZero off 4, 0, 4 and 4 of 6." width="760">

| Phone-style test (v0.8.1, one PC) | PHIZero on, 3 patients | PHIZero off, 1 patient |
|---|---|---|
| Details in what the AI model got | **0 of 18** | 4 of 6 |
| Details sent to the cloud voice | **0 of 18** | 0 of 6 |
| Details in the Pipecat logs (DEBUG) | **0 of 18** | 4 of 6 |
| Details in the traces (OpenTelemetry) | **0 of 18** | 4 of 6 |
| Turns answered | 30 of 30 (6 calls) | 10 of 10 |

A fake caller sends 8 kHz mu-law audio in the Twilio Media Streams format over a local WebSocket. Pipecat's Twilio
serializer, Silero VAD, Whisper base.en, Qwen3-4B in Ollama and Kokoro answer, all on the PC CPU; the cloud voice is a
stand-in that records what it gets. The leak scan also counts a piece of a value (3+ digits, or 2 said on their own).
With PHIZero off the count depends on what speech-to-text heard and the model repeated in that run (6 of 6 on v0.8,
4 of 6 on v0.8.1, same script and model). A real phone call over Twilio was run with the .NET version on v0.7:
[phizero-dotnet README](https://github.com/opencareLabs/phizero-dotnet#proof-with-real-cloud-services). Report:
[docs/proof/pipecat-phone-ollama.md](docs/proof/pipecat-phone-ollama.md), raw evidence:
[docs/proof/evidence-v081/pipecat-phone/](docs/proof/evidence-v081/pipecat-phone/).

<img src="docs/assets/langfuse.png" alt="What a self-hosted Langfuse stored on v0.8.1, of 18 fake values: with the PHIZero mask 0 in its API, ClickHouse tables and event files; with no mask 18 in each." width="760">

| Self-hosted Langfuse 4.101.0 in Docker (v0.8.1) | PHIZero mask on | No mask |
|---|---|---|
| Traces / observations stored | 6 / 36 | 6 / 36 |
| Fake values in Langfuse's public API (v2 observations) | **0 of 18** | 18 of 18 |
| Fake values in its ClickHouse event tables (every row) | **0 of 18** | 18 of 18 |
| Fake values in its raw event files (MinIO) | **0 of 18** | 18 of 18 |

A real Langfuse server, not a fake sender: the app traces the caller's raw lines as input, a reply that repeats them
as output and the caller's name as metadata, through `Langfuse(mask=langfuse_mask(guard),
mask_otel_spans=langfuse_mask_otel_spans(guard))`. Then [`tools/langfuse_local.py`](tools/langfuse_local.py) reads
what Langfuse kept three ways. Fake patients only, on this PC; the containers and their volumes were removed after.
Evidence: [docs/proof/evidence-v081/langfuse-local/](docs/proof/evidence-v081/langfuse-local/). Sentry and LangSmith
are still tested with fake senders only ([`tests/test_sentry.py`](tests/test_sentry.py),
[`tests/test_tracing_masks.py`](tests/test_tracing_masks.py)).

The images are drawn from [docs/proof/evidence-gcp-v08/](docs/proof/evidence-gcp-v08/) and
[docs/proof/evidence-v081/](docs/proof/evidence-v081/) by [`tools/proof_card.py`](tools/proof_card.py) (drawing in
[`tools/proof_cards.py`](tools/proof_cards.py)); no number in them is typed by hand. The local demo runs are in
[Proof from the demo runs](#proof-from-the-demo-runs).

**PHIZero and the Azure de-identification service alone** (run on v0.8.1, 21 Dec 2026, Azure Speech F0 and Azure
de-identification): fake values that reached the AI model in the call, Azure alone 9 of 18, PHIZero 0 of 18; spec
cases where a value got through, Azure alone 33 of 95, PHIZero 0 of 97. Other kinds of detail (doctor, age over 89,
employer, plate, IP address ...): Azure alone hid 9 of 10, PHIZero 10 of 10. Azure still tags things PHIZero leaves,
such as a job title ("forklift driver"). Details, the call numbers and where Azure is better: the
[.NET proof](https://github.com/opencareLabs/phizero-dotnet/blob/main/docs/proof/phizero-vs-azure-deid.md).

**Azure:** the Azure cloud test (Azure Speech and Azure de-identification) runs on the .NET version:
[phizero-dotnet proof](https://github.com/opencareLabs/phizero-dotnet/blob/main/docs/proof/azure-and-fish-audio.md).
### Try it yourself

| Way | What you need | Cost |
|---|---|---|
| Local demo, no cloud | Docker; `demo\run.ps1` (see [`demo/`](demo/)) | $0 |
| Your own app | `pip install -e .`, then the [Quick start](#quick-start) | $0 |
| Real Google Cloud | `gcloud auth application-default login`, then [`tools/gcp-live/run.ps1`](tools/gcp-live/run.ps1); steps in [Reproduce](docs/proof/google-cloud.md#reproduce) | free tier: 60 STT min and 4 M Standard TTS characters a month |
| Real Azure services | The .NET harness and its steps: [reproduce](https://github.com/opencareLabs/phizero-dotnet/blob/main/docs/proof/azure-and-fish-audio.md#reproduce) | Azure Speech F0 is free; de-id has a free monthly allowance |
| Another STT or TTS vendor | Add it as an engine in your policy ([Configuration](#configuration)), with `phi_allowed: true` only for STT under a signed BAA/DPA | the vendor's price |

## How it works

Speech engines must hear real words, so audio cannot be masked. PHIZero puts a
different guard on each hop instead.

```mermaid
flowchart TD
  IN["Caller audio or text"] --> STT["STT"]
  STT --> TR["Transcript"]
  TR --> AI["AI model, any vendor"]
  AI -->|"tool calls"| TOOLS["Tools"]
  TOOLS -->|"reply, unmasked"| TTS["TTS"]
  TTS --> EV["Evals"]
  EV --> LS[("Logs, traces, transcript store")]

  G0{{"Transit check: TLS 1.2+, no http/ws/plain RTP"}} -.- IN
  G1{{"Engine allow-list: local or BAA/DPA only"}} -.- STT
  G2{{"Mask: Marisol becomes NAME_1, tokens only"}} -.- AI
  G3{{"Per-tool allow-list, results masked"}} -.- TOOLS
  G4{{"Sentence with PHI goes to local TTS"}} -.- TTS
  G5{{"Scores-only export gate"}} -.- EV
  G6{{"Scrub logs and traces, seal transcripts AES-256-GCM, N-day delete"}} -.- LS

  classDef guard fill:#18B377,stroke:#0E7A50,color:#ffffff
  class G0,G1,G2,G3,G4,G5,G6 guard
```

Each green hexagon is the PHIZero guard on that step. At the end of a run,
the proof report lists every hop, its lock, and how many known values were
found (0 of N). The STT engine itself hears real words, so it must be local or
a vendor under a signed BAA/DPA; the policy check fails any other STT engine.

## Proof from the demo runs

These are the local demo runs of earlier versions (v0.1 to v0.3); they were not run again on v0.8.1. The v0.8.1 proof is
in the [Proof card](#proof-card) and the tests table below.

All numbers below come from the reports in this repo. Every run used fake
patients only, on one PC, in Docker on an `--internal` network with no route
out, with a real open model (Qwen3-4B-Instruct-2507, Q4_K_M, llama.cpp on CPU).
Each guarded run: 3 fake patients, 12 calls, 39 turns. The leak scan counts the
known fake values, exact and sound-alike. "Before" is PHIZero off, unless the
row names an older version or mode.

| Check | Before | With PHIZero | Source |
|---|---|---|---|
| PHI values that reached the AI model | 6 of 6 | **0 of 18**, in 5 of 5 runs | [V0.3-REPORT.md](V0.3-REPORT.md) |
| Caller's name said back by the model and sent to cloud TTS | 1 ("Thank you Marisol") | **0** | [V0.3-REPORT.md](V0.3-REPORT.md) |
| PHI in agent logs / traces (Python) | 6 / 6 | **0 / 0** | [V0.3-REPORT.md](V0.3-REPORT.md) |
| Outside connections that got out | 0 of 5 | **0 of 5** | [V0.3-REPORT.md](V0.3-REPORT.md) |
| LiveKit over real WebRTC audio, local server | not run | **0 of 6**, 13 of 13 turns right | [V0.3-REPORT.md](V0.3-REPORT.md) |
| Garbled first-mention name words left, with an appointment list | 13 to 15 of 140 (rules only) | **0 of 140** | [V0.3-REPORT.md](V0.3-REPORT.md) |
| Everyday words lost in tool results (over-masking) | 46 of 310 (v0.2) | **0 of 310** (v0.3) | [V0.3-REPORT.md](V0.3-REPORT.md) |
| Proof report verdict | FAIL | **PASS** | both reports |

| Tests (v0.8.1) | Count | Source |
|---|---|---|
| pytest | 308 passed, 2 skipped on this PC (the skips need the Kokoro model files or a Redis server) | [CI](https://github.com/opencareLabs/phizero/actions/workflows/ci.yml) |
| Shared cases in `spec/cases/` | 97, also run by the .NET tests (7 new in v0.8.1: emails said aloud, SSNs after "SSN" or "social security", and what must stay: "at" a place, "social" words with no number) | [`spec/cases/`](spec/cases/) |
| v0.8.1 tests | 12 in `test_v081.py`: the keep-dates-and-places setting (off by default, keeps dates and places, still masks the rest, from a policy file) and the 200-reply read-back set gate on and off; plus leak-scan checks that SDK versions and trace-id digits are not pieces of a value | [`tests/test_v081.py`](tests/test_v081.py), [`tests/test_garbled_names.py`](tests/test_garbled_names.py) |
| v0.8 guard tests | 12: secrets, unknown tokens, the read-back scripts gate on and off, tool ID arguments, the memory hop, a multi-step tool loop | [`tests/test_v08.py`](tests/test_v08.py) |
| Sentry, Langfuse, LangSmith, `phizero map` | 18, each leak test with a control that shows the same data leaks without PHIZero | [`tests/test_sentry.py`](tests/test_sentry.py), [`tests/test_tracing_masks.py`](tests/test_tracing_masks.py), [`tests/test_vendor_map.py`](tests/test_vendor_map.py) |
| Exception text and keypad fields | 4: a TTS retry error with the sentence (livekit/agents#8716), OTel `exception.message`, `Digits` / `dtmf*` / password fields | [`tests/test_logs_traces.py`](tests/test_logs_traces.py) |
| Numbers said in pieces | 4 tests: a split record number never reaches the model, logs or traces raw | [`tests/test_split_numbers.py`](tests/test_split_numbers.py) |
| Atheris fuzzing | the `atheris` CI job, every pull request; no crash | [`fuzz.yml`](.github/workflows/fuzz.yml) |
| Hypothesis properties | 7, in every pytest run | [`tests/test_fuzz_properties.py`](tests/test_fuzz_properties.py) |
| Kokoro first audio, PC CPU (median of 15, v0.6) | 0.91 s (v0.5 way in the same run: 2.8 s) | [docs/local-tts.md](docs/local-tts.md) |

.NET demo numbers are in [opencareLabs/phizero-dotnet](https://github.com/opencareLabs/phizero-dotnet#proof-from-the-demo-runs).
Real Google Cloud: Speech-to-Text V1 on v0.8 (0 of 18 values out, [evidence](docs/proof/evidence-gcp-v08/)), V2 live
streaming on v0.7 (0 of 18, [evidence](docs/proof/evidence-gcp-v07/)) and V1 on v0.6 (0 of 18 in 4 runs,
[docs/proof/google-cloud.md](docs/proof/google-cloud.md)).
Earlier history: [BUILD-REPORT.md](BUILD-REPORT.md) (v0.1),
[V0.2-REPORT.md](V0.2-REPORT.md) (v0.2). Raw run data is in [`docs/`](docs/).

## Quick start

PHIZero is not on PyPI yet. Install from a clone.

```bash
git clone https://github.com/opencareLabs/phizero
cd phizero
```

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[kokoro]"      # local Kokoro voice; more extras: -e ".[kokoro,pipecat,livekit,otel]"
python -m spacy download en_core_web_lg
phizero check examples/policy.yaml            # transit + vendor check, prints RESULT: PASS
phizero check examples/policy.yaml --probe    # also real TLS handshakes
```

```python
from phizero import PHIGuard, load_policy

guard = PHIGuard(load_policy("examples/policy.yaml"))
s = guard.session("call-42")

s.note_agent_turn("And your medical record number, please?")
s.mask("Four four seven, two nine one, eight three.")   # -> "[MRN_1]."

s.note_agent_turn("Who am I speaking with?")
s.mask("My name is Marisol Quentaro.")                    # -> "My name is [NAME_1]."

route = s.for_tts("Thanks [NAME_1], see you Tuesday.", "cloud-tts")
route.engine   # -> "local-kokoro": the sentence carries PHI, so it skips the cloud TTS
```

### Local voice (Kokoro by default)

Sentences that carry PHI are spoken on your machine. The default local engine is
`local-kokoro`: [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache-2.0) on
CPU through onnxruntime, in [`phizero.kokoro`](src/phizero/kokoro.py). It has no espeak-ng
and no other GPL code. Piper (`local-piper`) still works: name it in `engines` and `local_tts`.

```python
import wave
from phizero.kokoro import KokoroVoice

voice = KokoroVoice.load("models/kokoro")          # 4 model files + a voice; see docs/local-tts.md
with wave.open("reply.wav", "wb") as w:
    voice.synthesize_wav(route.text, w)            # same call as Piper's PiperVoice
```

Model files, checksums, the Piper fallback and speed on a PC CPU: [docs/local-tts.md](docs/local-tts.md).

For .NET, see the quick start in
[opencareLabs/phizero-dotnet](https://github.com/opencareLabs/phizero-dotnet#quick-start).

## Features

| Hop | What PHIZero does |
|---|---|
| AI model | Finds PHI and swaps it for stable tokens (`[PHONE_1]`). Real values go back after the model. Uses the agent's last question as context, so "four four seven, two nine one" after "your record number?" is a record number. |
| STT / TTS | A policy lists which engines may get PHI. A sentence with PHI headed for a cloud TTS that may not have it goes to a local engine, or is spoken as "the number on file". |
| Tools | Each tool gets real values only for the labels it is allowed. Raw PHI to any other tool is blocked. Tool results are masked before they go back to the model. |
| Transcripts | Masked, sealed with your key (AES-256-GCM), deleted after N days. |
| Transit | Refuses `http://`, `ws://`, plain RTP/SIP. Checks TLS 1.2+ with a real handshake. mTLS can be required. |
| Logs, traces | A `logging` filter, a loguru patcher and an OpenTelemetry span processor. All scrub PHI before it is written. A span event name that is not on the allow list is renamed to `phizero.event` or dropped (`unknown_events="drop"`). |
| Evals | Fake patient calls. Only numbers, booleans, enums and IDs may leave. Free text is blocked. |
| Vendors | Flags known traps: Google STT data logging, Azure batch output storage, ElevenLabs `enable_logging`, OpenAI 30-day retention, Deepgram's model improvement program. |
| Garbled names | Sound-alike matching against names PHIZero knows: heard once, added with `remember`, or on a watch list (`guard.watch("NAME", todays_appointments)`). |
| More kinds (v0.6) | Ages over 89 ("ninety-three years old", "aged 91", "in her late nineties"), employers ("I work at ..."), vehicle plates ("my plate is K J five one, Z R W"). Each needs the words around it, so no country's format is built in. v0.7: employers in lower case ("i work at home depot") are caught, and the age of a thing ("the building is 100 years old") is no longer masked. Cases: [`spec/cases/details.yaml`](spec/cases/details.yaml). |
| Numbers said in pieces (v0.7) | After the agent asks for a number, an ID, a date of birth or a phone, every run of 2+ digits (written or spoken) in the answer and the next turn is masked, and the window stays open while the caller keeps giving pieces ("zero one eight" ... "one five nine" ... "zero eight"). Logs and traces get the same masking. Outside the window nothing changes ("300 milligrams"). |
| Google Speech-to-Text V2 (v0.7) | The Google Cloud test can stream the caller's audio to V2 `StreamingRecognize` in real time (`tools/gcp-live/run.ps1 -Stt v2-stream`). |
| Cards and secrets (v0.8) | A card number said in words next to a card word is `CARD`; a card expiry ("oh four twenty eight", "04/28") is `EXPIRY` only after a card question or a card word, so the same words as a time stay. After "PIN" a PIN is a `SECRET`, also in the money form speech-to-text writes ("PIN $4,990"); a price is left alone. After "password is", "API key:", "verification code is", the rest of the sentence is a `SECRET` ("my password reset email is ..." is not). API keys by their published prefixes. A `SECRET` is never put back into text and never spoken; only a tool whose `allow_phi` lists `SECRET` gets it. Cases: [`spec/cases/cards-secrets.yaml`](spec/cases/cards-secrets.yaml). |
| Keypad entries (v0.8) | Digits a caller keys in (LiveKit's `<dtmf_inputs>`, Pipecat's `DTMF: 1234`) are masked in every turn, as a `SECRET` after "your PIN?". A log or trace field named `Digits`, `dtmf*`, `password`, `pin`, `otp` or `api_key` is replaced whole by `[SECRET]`, and `Digits=1234` in a log line loses its value. |
| Never speak a token (v0.8) | Before the voice, token-shaped text the call did not issue (`[NAME_3]` the model made up, a bare `NAME_1`, a scrub placeholder `[DOB]`) becomes "that detail" and is logged by label. The value is never guessed. Only the label names PHIZero uses count, so prompt text such as `[STEP_2]` stays. |
| Read-back gate (v0.8, off by default) | `read_back: {enabled: true}`: a date of birth, address, record number or member ID that came from a tool or `remember()`, and that the caller did not say in this call, is not spoken until the app calls `session.set_verified()`; after that only its last 2 characters ("the one ending in 5 8"). Times, visit dates and clinician names pass. A tool's `id_args` (`patient_id`, `mrn`) must be a token from this call or a value a tool returned in this call, not text the model typed. |
| Memory hop (v0.8) | `guard.for_memory(text, session_id)` masks before an agent-memory or vector-store write. Labels in `memory.allow_labels` (for example `NAME`) stay real; every other value is a token that stops resolving when the session ends. Without a session id it is a one-way scrub. |
| Error tracking and LLM tracing (v0.8) | `sentry_sdk.init(dsn=..., **sentry_options(guard))` ([`phizero.sentry`](src/phizero/sentry.py), `[sentry]` extra): a safe `data_collection` preset for sentry-sdk 3.x (no stack-frame locals, no AI prompts or outputs, no request bodies) and `before_send`, `before_send_span`, `before_breadcrumb`, `before_send_log` scrub hooks. sentry-sdk 3.x has no `before_send_transaction`; spans go through `before_send_span`. Langfuse `mask=` / `mask_otel_spans=` and LangSmith `anonymizer=` functions ([`phizero.tracing_masks`](src/phizero/tracing_masks.py)); Langfuse's span mask cannot change span names, so keep `PHIScrubSpanProcessor` for those. |
| Vendor map (v0.8) | `phizero map --policy POLICY --ledger events.jsonl [--scan ENGINE=PATH]`: per engine, the vendor, hops, BAA/DPA flag and how much PHI it got in a run; `FAIL` for a remote engine without a BAA/DPA that got PHI, `not watched` for an engine PHIZero saw nothing from. JSON shape: [`spec/map-shape.yaml`](spec/map-shape.yaml). |
| Emails and SSNs said aloud (v0.8.1) | An email as speech-to-text writes it ("john underscore doe at example dot com", "tomwilson at example.net" after a mail word) is `EMAIL`, name part, "at" and domain together; "I'll be at work dot" stays. A social security number after "SSN", "social security (number)" or "my social" is `SSN` in any grouping of 9 digits, also glued to the cue ("SSN512-44-8890"). In the shared rules, so both packages hide the same. Cases: [`spec/cases/spoken-email-ssn.yaml`](spec/cases/spoken-email-ssn.yaml). |
| Keep dates and places (v0.8.1, off by default) | `detection: {keep_dates_places: true}` leaves dates and places (labels `DATE` and `LOCATION`) in the text, for a clinic whose de-identification rests on HIPAA expert determination instead of Safe Harbor. Dates of birth, street addresses, ages over 89 and every other kind are still masked. Safe Harbor (the default) masks them. |
| Several app copies | `PHIGuard(policy, vault_store=RedisVaultStore(...))`: every copy behind a load balancer sees the same tokens. Values sealed with AES-256-GCM, value forms and session ids only as keyed hashes, a time to live on every session. Same layout as the .NET store, so Python and .NET copies can share one. |
| Proof | JSON and Markdown report: hops, locks, engines, blocked events, and a leak scan of what left. It holds counts, never values. The .NET package writes the same JSON shape ([`spec/report-shape.yaml`](spec/report-shape.yaml)). |

## Pipecat

```python
from phizero.adapters.pipecat import PHIMaskProcessor, PHIUnmaskProcessor, phi_tts_router, guard_tool

unmask = PHIUnmaskProcessor(guard, call_id, tts_engine="cloud-tts")
pipeline = Pipeline([
    transport.input(), stt, user_aggregator,
    PHIMaskProcessor(guard, call_id, llm_engine="cloud-llm"),
    llm, unmask,
    phi_tts_router(unmask, {"cloud-tts": cloud_tts, "local-kokoro": kokoro_tts}),
    transport.output(), assistant_aggregator,
])
llm.register_function("book_appointment", guard_tool(guard, call_id, "book_appointment", book))
```

Phone-style test on one PC ([`examples/pipecat-clinic-bot/phone_test.py`](examples/pipecat-clinic-bot/phone_test.py)):
a fake caller streams 8 kHz mu-law in Twilio Media Streams JSON over a local WebSocket; Pipecat's Twilio serializer,
Silero VAD, Whisper, a local model in Ollama and Kokoro answer. 3 fake patients, 6 calls, 30 turns: 0 of 18 details
in what the model, the cloud TTS, the logs and the traces received. Report:
[`docs/proof/pipecat-phone-ollama.md`](docs/proof/pipecat-phone-ollama.md).

## Shared vault for several app copies

```python
import redis
from phizero.crypto import key_from_env
from phizero.redis_store import RedisVaultStore          # pip install "phizero[redis]"

store = RedisVaultStore(redis.Redis.from_url(REDIS_URL), key_from_env("PHIZERO_VAULT_KEY"), ttl_seconds=7200)
guard = PHIGuard(policy, vault_store=store)               # the same store in every copy
```

The server holds sealed values and keyed hashes only; `guard.end_session(call_id)` deletes the session. Any
Redis-compatible server that runs Lua works (tested with Valkey 8).

## LiveKit Agents

For LiveKit Agents 1.9. It uses the public `Agent` nodes; no LiveKit change is needed.

```python
from phizero.adapters.livekit import PHIZeroAgent, phi_tool
from phizero.logs import install_log_filter

agent = PHIZeroAgent(guard=guard, session_id=ctx.room.name,
                     llm_engine="cloud-llm", stt_engine="local-whisper",
                     tts_engine="cloud-tts", tts_by_engine={"cloud-tts": cloud_tts, "local-kokoro": kokoro_tts},
                     instructions="You are a clinic phone agent.", tools=[book_appointment])
await AgentSession(stt=stt, llm=llm, vad=vad).start(agent=agent, room=ctx.room, record=False)
install_log_filter(guard)  # LiveKit puts transcripts in extra={"lk.pii.*": ...}; the filter scrubs extras too

@function_tool
@phi_tool(guard, call_id, "book_appointment")
async def book_appointment(patient: str, day: str) -> str: ...
```

> [!WARNING]
> LiveKit Cloud recording (`record=True`, or recording on for the project)
> uploads audio, transcripts, traces and logs. `PHIZeroAgent` refuses to start
> such a session by default (`cloud_recording="refuse"`; `"warn"` logs instead).
> Pass `record=False`. Self-hosted LiveKit servers pass the check.

Known callers: `guard.session(call_id).remember("NAME", "Ilsabet Duvernoy")` with
the record your own system looked up. Names then match even when STT garbles
them ("Il-Sabot", "Adouvernuy").

## Configuration

Two YAML files.

* **Your policy** (example: [`examples/policy.yaml`](examples/policy.yaml)):
  which engines exist, which may get PHI, what to do with a PHI sentence bound
  for a cloud TTS, transit rules, transcript key and retention, and per-tool
  allow-lists.

```yaml
engines:
  - name: local-whisper          # STT hears raw audio: local, or a vendor under a signed BAA/DPA
    kind: stt
    phi_allowed: true
    endpoint: inproc
  - name: cloud-llm              # the model gets tokens only
    kind: llm
    endpoint: https://llm.example.com/v1
    vendor: openai
    settings: {zero_data_retention: true}
tts_on_phi: route_local          # or block (speak "the number on file" instead)
local_tts: local-kokoro          # the default local voice; local-piper also works
transit: {min_tls: "1.2", require_mtls: false}
transcripts: {encrypt: true, key_env: PHIZERO_TRANSCRIPT_KEY, retention_days: 30}
tools:
  book_appointment: {allow_phi: [NAME, DOB]}
  lookup_patient: {allow_phi: [MRN], id_args: [mrn]}   # v0.8: mrn must be a token or tool result from this call
  verify_pin: {allow_phi: [SECRET]}                      # the only kind of tool a SECRET goes to
  send_sms: {allow_phi: []}
read_back: {enabled: false, labels: [DOB, ADDRESS, MRN, MEMBER_ID], partial_after_verified: true, partial_chars: 2}
memory: {allow_labels: [NAME]}                            # v0.8: what for_memory() keeps as real values
```

* **The shared rules** ([`spec/rules.yaml`](spec/rules.yaml)): question
  patterns ("your record number?" means the answer is an MRN), pattern finders,
  and word lists. This package and
  [phizero-dotnet](https://github.com/opencareLabs/phizero-dotnet) read it.
  Change a rule there and run `pytest`; phizero-dotnet then bumps its pinned
  spec commit and runs its own tests.

## What it does not do

* **STT and TTS must hear real words.** PHIZero does not mask audio. The STT
  engine must be local or under a BAA/DPA. The voice itself can identify a person.
* **Realtime speech-to-speech models** get raw audio. Only routing helps there.
  The LiveKit add-on guards the STT, model, TTS pipeline only.
* **First mentions.** A garbled name said for the first time, not on any watch
  list, with no name question before it, can still be missed: 10 to 15 of 140
  name words in the v0.3 study without a list.
* **Names in text never heard before** (for example a tool result) depend on the
  name finder: it missed 31 of 110 name words in that count. Put the names your
  tools return on a watch list.
* **English first.** Spoken digits and the context rules are English. Other
  languages need their own model and patterns.
* **Ages, employers and plates need words around them (v0.6).** An age over 89
  needs a cue such as "years old" or "aged" and a person ("she is 93 years old");
  the age of a thing ("the building is 100 years old") is left alone since v0.7.
  A plate needs a cue word ("plate", "registration") and at least one letter and
  one digit, so all-letter or all-digit plates are missed.
* **Numbers said in pieces need an ask first (v0.7).** The 2+ digit rule only
  runs after the agent asked for a number, an ID, a date or a phone. A caller who
  reads digits out of the blue gets the normal detector, which needs about 4
  digits or context. A misheard piece ("1.9.0H" for "one five nine, zero eight")
  is masked inside the window but is not a literal piece of the value, so the leak
  scan cannot count it if it gets out. The leak scan skips digit runs inside a time,
  a date or a JSON number, so a value written as a JSON number would be missed.
* **Kokoro is slower than Piper.** First audio is 0.91 s on a busy PC CPU; a
  whole reply takes about as long as in v0.5.
* **The Pipecat phone test is not a real phone line.** The caller is a local voice on a
  local WebSocket; there is no carrier audio and no barge-in. A real phone call over Twilio was
  run with the .NET version only.
* **No detector is perfect.** The leak scan proves 0 of the values you know. It
  cannot prove an unknown value was caught.
* **The vendor check reads your policy file.** It does not log in to the
  vendor. Confirm each setting in the vendor console. The transit probe checks
  the TLS version and certificate, not the vendor's own handling.
* **Tested with one cloud vendor only.** Google Cloud Speech-to-Text (V1 on v0.6 and v0.8, V2 live streaming on v0.7) and
  Text-to-Speech, with fake data ([proof](docs/proof/google-cloud.md), [v0.8 evidence](docs/proof/evidence-gcp-v08/)).
  No cloud model, Azure or LiveKit Cloud call has been made from this package. The .NET version was tested with
  Azure and a real Twilio call: [its proof](https://github.com/opencareLabs/phizero-dotnet/blob/main/docs/proof/azure-and-fish-audio.md).
  Sentry and LangSmith were tested with fake transports and endpoints only, not real accounts. Langfuse was tested
  against a real self-hosted Langfuse 4.101.0 server in Docker on one PC (v0.8.1), not Langfuse Cloud.
* **Card expiry needs a card word close by (v0.8).** "Expires oh four twenty eight" is an `EXPIRY` when "card"
  (or "visa", "debit" ...) is among the 5 words before it or in the agent's question; further away it is left alone,
  like the same words as a time.
* **The read-back gate is a narrow rule (v0.8).** It holds only record values of the gated labels, and only when
  the app tells it the caller is not verified; the app's own check decides `verified`. On the 200-reply fake set
  (v0.8.1) it read out 0 record values and held 5 of 100 safe replies: a visit date with its year, which the detector
  tags as a date of birth. Fake replies are not real calls. A ZIP code alone in a tool
  result is an `ID_NUMBER`, not an `ADDRESS`; add `ID_NUMBER` to `read_back.labels` to hold it too. Where each token
  came from is kept in the process, not in a shared vault store.
* **Dates, places and names count as PII by default.** On VoiceSafeKit's held-out set PHIZero v0.8.1 hides 8 of 40
  lines that the set calls PII-free ("a meeting on Tuesday"), because HIPAA Safe Harbor treats dates and places as
  identifiers. A clinic using expert determination can set `detection.keep_dates_places: true` (4 of 40 false alarms,
  still 108 of 108 hidden); whether that is allowed is the clinic's expert's call, not PHIZero's. Words that are never
  PHI in your deployment can go in `detection.allow_words`.
* **Provider caches only see tokens.** Model providers may keep prompt caches (OpenAI: up to 24 hours for accounts
  without zero data retention) and inference providers have copied prompts marked "zero retention". PHIZero cannot
  check either; it makes sure what they keep holds tokens, not values (`tests/test_v08.py` checks every message of a
  multi-step tool loop).
* **Not a compliance certification.**

## Compliance

PHIZero supports some controls in health-data law. It is not certified, and it
does not make any system compliant by itself. This is not legal advice. Each
page maps a rule to the code and tests that support it, says "not covered"
where PHIZero does nothing, and says what stays the deployer's job.

| Page | Covers |
|---|---|
| [HIPAA](docs/compliance/HIPAA.md) | Security Rule safeguards (45 CFR 164.308-316), Safe Harbor identifiers, the BAA question for STT, TTS and LLM vendors, status of the proposed Security Rule update |
| [GDPR](docs/compliance/GDPR.md) | Art. 5, 9, 25, 28, 32, 35, 44+, pseudonymisation vs anonymisation |
| [EU AI Act and EHDS](docs/compliance/EU-AI-ACT-EHDS.md) | Where PHIZero helps, where it does not, and the dates |
| [Shared responsibility](docs/compliance/SHARED-RESPONSIBILITY.md) | What PHIZero covers vs what the deployer must do |
| [OpenSSF Best Practices](docs/compliance/OPENSSF-BEST-PRACTICES.md) | Project 18215, in progress (97%) |

Supply chain: CodeQL (Python), OpenSSF Scorecard, dependency review on
pull requests, a CycloneDX SBOM and a licence check on every pull request
([`supply-chain.yml`](.github/workflows/supply-chain.yml)), fuzzing (an Atheris harness on every pull request and
weekly, [`fuzz.yml`](.github/workflows/fuzz.yml), and Hypothesis property tests in every test run), and Actions pinned
to commit SHAs. A tag push builds the packages, signs build provenance and attaches
the packages and the SBOM to a draft GitHub Release
([`release.yml`](.github/workflows/release.yml)); verify a file with
`gh attestation verify <file> --repo opencareLabs/phizero`. Nothing is
published to PyPI.

## Roadmap

These are open items from the reports, not dates.

* Publish to PyPI (owner's decision; nothing is published yet).
* Languages other than English.
* A run under a signed BAA/DPA. Real Google Cloud Speech-to-Text and Text-to-Speech were tested with fake data
  and no BAA ([proof](docs/proof/google-cloud.md)).
* The SpokenWOZ benchmark (1,000 real calls, CC BY-NC 4.0): waits for the owner's decision on non-commercial data.
* Sentry and LangSmith with real accounts (tested with fake transports only), and Langfuse Cloud (a self-hosted
  Langfuse server was tested on v0.8.1).

## Contributing

Bug reports, fixes and new rules are welcome. Read
[CONTRIBUTING.md](CONTRIBUTING.md) first. The short version: fake data only,
a test that shows the leak before the fix, and every change to `spec/` must pass
here and, after it bumps its pinned spec, in
[phizero-dotnet](https://github.com/opencareLabs/phizero-dotnet).

* Questions and help: [SUPPORT.md](SUPPORT.md)
* Code of conduct: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
* Who decides and how changes merge: [GOVERNANCE.md](GOVERNANCE.md)
* Changes per version: [CHANGELOG.md](CHANGELOG.md)

## Security

Found a way PHI gets past PHIZero? Do not open a public issue. Report it
privately: [SECURITY.md](SECURITY.md). Never send real patient data, not even
in a private report.

## License

Apache-2.0. Copyright 2026 opencareLabs. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
