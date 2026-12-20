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
> `main` (this README) is v0.7. This repository holds fake data only; use fake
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

<img src="docs/assets/proof-card.png" alt="Patient values that got through to Google on v0.7 with Speech-to-Text V2 live streaming, stop by stop: with PHIZero v0.7 0 of 18 at the AI model, speech request, logs, traces and voice; with PHIZero off 6, 0, 6, 6 and 1 of 6." width="760">

| Run on v0.7 (Google Speech-to-Text V2 live streaming and Text-to-Speech, Kokoro voice) | Patients, turns | Turns right | Patient values that got out |
|---|---|---|---|
| PHIZero on | 3 patients, 39 turns | 39 of 39 | **0 of 18** |
| PHIZero off (control) | 1 patient, 13 turns | 13 of 13 | 6 of 6 |

New in v0.7: the caller's audio goes to Speech-to-Text V2 `StreamingRecognize` (model `long`, `global`) in 100 ms
pieces at real-time pace, as a phone line delivers it; the first interim result came 0.87 s after the audio started
(mean of 39 turns). Fake patients only, a local model, 20 Dec 2026, on the v0.7 branch (4628332). The outputs were
scanned again with the final v0.7 leak scan, which also counts pieces of a value (same counts). Google heard 17 of
the 18 values. V2 has no free tier: 173 billed seconds, about $0.05 at $0.016 a minute (cap $0.10).
Raw evidence: [docs/proof/evidence-gcp-v07/](docs/proof/evidence-gcp-v07/). The v0.6 run with Speech-to-Text V1
(4 runs, 0 of 18 each): [docs/proof/google-cloud.md](docs/proof/google-cloud.md).

<img src="docs/proof/media/google-stt-v2-what-the-ai-saw.png" alt="Google speech to text on v0.7, what the AI saw: Google heard Marisol, 1960 and 018 159; the AI got [NAME], [DOB] and [MRN]; 0 leaks." width="760">

Listen (fake patient, Kokoro voice): [the caller's audio sent to Google](docs/proof/media/stt-v2-input-caller.mp3),
and one reply split by PHIZero: [the sentence with the name, spoken by local Kokoro](docs/proof/media/reply-local-kokoro.mp3)
and [the clean sentence, spoken by the Google voice](docs/proof/media/reply-cloud-google.mp3).

<img src="docs/assets/voice-route.png" alt="Where spoken sentences went in the v0.7 guarded run: Google voice 51 clean and 0 with PHI; local Kokoro voice 0 clean and 14 with PHI." width="760">

| Guarded run (v0.7) | Google voice | Local Kokoro voice |
|---|---|---|
| Sentences | 51 | 14 |
| With PHI | **0** | 14 (NAME) |

<img src="docs/assets/tricks.png" alt="Trick tests in Python by kind: before v0.5, 3 spelled, 1 reversed and 4 stream tests leaked; on v0.7, 0 of 12." width="760">

| Kind | Test | Before v0.5 | v0.7 |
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

The v0.7 column is a run of `pytest tests/test_spec.py -k "trick or stream"` on the v0.7 branch (20 Dec 2026):
[docs/proof/evidence-v07/tricks.json](docs/proof/evidence-v07/tricks.json).

<img src="docs/assets/shared-vault.png" alt="One shared vault for app copies A and B, run on v0.7: masks, seals and unmasks across copies; 40 of 40 tokens matched on 2 copies." width="760">

| Shared vault, v0.7 run on Valkey 8 | Before v0.6 | v0.7 (`RedisVaultStore`) |
|---|---|---|
| Where tokens live | in each app copy | one shared store, any Redis-compatible server |
| Copy B puts back copy A's values | no | yes: 5 of 5 values from a fake call |
| Same tokens when both copies ask at once | no | 40 of 40 |
| Fake values or session ids on the server | in memory | 0 (sealed with AES-256-GCM; keys are HMAC-SHA-256 hashes) |
| Keys with a time to live / left after the call ends | none / process exit | 6 of 6 / 0 |
| A wrong key or a moved sealed value opens anything | n/a | no (0 entries, 0 opened) |

From [`tools/vault_proof.py`](tools/vault_proof.py) on the v0.7 branch, two connections to one Valkey 8.1 server:
[docs/proof/evidence-v07/shared-vault-python.json](docs/proof/evidence-v07/shared-vault-python.json).

<img src="docs/assets/phone-test.png" alt="Phone-style Pipecat test on v0.7, stop by stop: with PHIZero 0 of 18 details at the AI model, cloud voice, logs and traces; with PHIZero off 4, 0, 5 and 4 of 6." width="760">

| Phone-style test (v0.7, one PC) | PHIZero on, 3 patients | PHIZero off, 1 patient |
|---|---|---|
| Details in what the AI model got | **0 of 18** | 4 of 6 |
| Details sent to the cloud voice | **0 of 18** | 0 of 6 |
| Details in the Pipecat logs (DEBUG) | **0 of 18** | 5 of 6 |
| Details in the traces (OpenTelemetry) | **0 of 18** | 4 of 6 |
| Turns answered | 30 of 30 (6 calls) | 10 of 10 |

A fake caller sends 8 kHz mu-law audio in the Twilio Media Streams format over a local WebSocket. Pipecat's Twilio
serializer, Silero VAD, Whisper base.en, Qwen3-4B in Ollama and Kokoro answer, all on the PC CPU; the cloud voice is a
stand-in that records what it gets. The v0.7 leak scan also counts a piece of a value (3+ digits, or 2 said on their
own). A real phone call over Twilio was run with the .NET version:
[phizero-dotnet README](https://github.com/opencareLabs/phizero-dotnet#proof-with-real-cloud-services). Report:
[docs/proof/pipecat-phone-ollama.md](docs/proof/pipecat-phone-ollama.md), raw evidence:
[docs/proof/evidence-v07/pipecat-phone/](docs/proof/evidence-v07/pipecat-phone/).

The images are drawn from [docs/proof/evidence-gcp-v07/](docs/proof/evidence-gcp-v07/) and
[docs/proof/evidence-v07/](docs/proof/evidence-v07/)
by [`tools/proof_card.py`](tools/proof_card.py) (drawing in [`tools/proof_cards.py`](tools/proof_cards.py)); no number in
them is typed by hand. The local demo runs are in [Proof from the demo runs](#proof-from-the-demo-runs).

**PHIZero and the Azure de-identification service alone**, run on v0.7 (20 Dec 2026, the same fake calls with the
Kokoro voice, and every shared spec case, scored the same way): fake values that reached the AI model in the call,
Azure alone 9 of 18, PHIZero 0 of 18; spec cases where a value got through, Azure alone 23 of 73, PHIZero 0 of 74.
Other kinds of detail (doctor, age over 89, employer, plate, IP address ...): Azure alone hid 9 of 10, PHIZero 10 of
10. Azure still tags things PHIZero leaves, such as a job title ("forklift driver"). Details, the call numbers and
where Azure is better: the
[.NET proof](https://github.com/opencareLabs/phizero-dotnet/blob/main/docs/proof/phizero-vs-azure-deid.md).

**Azure:** the Azure cloud test (Azure Speech and Azure de-identification) was run on the .NET version:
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

These are the local demo runs of earlier versions (v0.1 to v0.3); they were not run again on v0.7. The v0.7 proof is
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

| Tests (v0.7) | Count | Source |
|---|---|---|
| pytest | 236 passed, 2 skipped (the skips need the Kokoro model files or a Redis server) | [CI](https://github.com/opencareLabs/phizero/actions/workflows/ci.yml) |
| Shared cases in `spec/cases/` | 74, also run by the .NET tests (5 new in v0.7: everyday-word employers, ages of things) | [`spec/cases/`](spec/cases/) |
| Numbers said in pieces | 4 tests: a split record number never reaches the model, logs or traces raw | [`tests/test_split_numbers.py`](tests/test_split_numbers.py) |
| Atheris fuzzing | the `atheris` CI job, every pull request; no crash | [`fuzz.yml`](.github/workflows/fuzz.yml) |
| Hypothesis properties | 7, in every pytest run | [`tests/test_fuzz_properties.py`](tests/test_fuzz_properties.py) |
| Kokoro first audio, PC CPU (median of 15, v0.6) | 0.91 s (v0.5 way in the same run: 2.8 s) | [docs/local-tts.md](docs/local-tts.md) |

.NET demo numbers are in [opencareLabs/phizero-dotnet](https://github.com/opencareLabs/phizero-dotnet#proof-from-the-demo-runs).
Real Google Cloud: Speech-to-Text V2 live streaming on v0.7 (0 of 18 values out,
[evidence](docs/proof/evidence-gcp-v07/)) and V1 on v0.6 (0 of 18 in 4 runs, [docs/proof/google-cloud.md](docs/proof/google-cloud.md)).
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
  send_sms: {allow_phi: []}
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
* **Tested with one cloud vendor only.** Google Cloud Speech-to-Text (V1 on v0.6, V2 live streaming on v0.7) and
  Text-to-Speech, with fake data ([proof](docs/proof/google-cloud.md), [v0.7 evidence](docs/proof/evidence-gcp-v07/)).
  No cloud model, Azure or LiveKit Cloud call has been made from this package. The .NET version was tested with
  Azure and a real Twilio call: [its proof](https://github.com/opencareLabs/phizero-dotnet/blob/main/docs/proof/azure-and-fish-audio.md).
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
