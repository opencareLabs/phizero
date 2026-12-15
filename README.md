<p align="center">
  <img src="docs/assets/phizero-banner.svg" alt="PHIZero: zero PHI leaks across STT, AI, TTS and evals" width="100%">
</p>

<p align="center">
  <a href="https://github.com/opencareLabs/phizero/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/opencareLabs/phizero/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/opencareLabs/phizero"><img alt="OpenSSF Scorecard" src="https://api.scorecard.dev/projects/github.com/opencareLabs/phizero/badge"></a>
  <a href="https://www.bestpractices.dev/projects/18215"><img alt="OpenSSF Best Practices" src="https://www.bestpractices.dev/projects/18215/badge"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue"></a>
  <a href="pyproject.toml"><img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776AB"></a>
  <a href="dotnet/README.md"><img alt=".NET 10" src="https://img.shields.io/badge/.NET-10-512BD4"></a>
  <a href="#quick-start"><img alt="Not on PyPI or NuGet yet: install from source" src="https://img.shields.io/badge/PyPI%20%2F%20NuGet-not%20yet%2C%20install%20from%20source-lightgrey"></a>
</p>

PHIZero keeps patient data (PHI / ePHI) out of every hop of a healthcare voice
or AI pipeline: speech-to-text, the AI model, tool calls, text-to-speech, logs,
traces and eval exports. Then it writes a report that shows what reached each hop.

It ships as a Python library (3.11+) and a .NET library (.NET 10). Both read one
rules file, [`spec/rules.yaml`](spec/rules.yaml), and both pass the same 41 test
cases in [`spec/cases/`](spec/cases/). It is not tied to one country: the same
policy file records US (BAA) and EU/UK (DPA) facts.

> [!IMPORTANT]
> **Not a compliance certification. Not legal advice.** PHIZero lowers what
> leaks and reports what it saw. It does not make a system HIPAA or GDPR
> compliant. You stay responsible for your BAA/DPA, your vendors' settings and
> your own risk review. Alpha software (Python v0.3.0, .NET v0.1). This
> repository holds fake data only; use fake data to try it.

## Contents

[How it works](#how-it-works) ·
[Proof](#proof-from-the-demo-runs) ·
[Quick start](#quick-start) ·
[Features](#features) ·
[Pipecat](#pipecat) ·
[LiveKit](#livekit-agents) ·
[.NET](#net-1) ·
[Configuration](#configuration) ·
[What it does not do](#what-it-does-not-do) ·
[Compliance](#compliance) ·
[Roadmap](#roadmap) ·
[Contributing](#contributing)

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

All numbers below come from the reports in this repo. Every run used fake
patients only, on one PC, in Docker on an `--internal` network with no route
out, with a real open model (Qwen3-4B-Instruct-2507, Q4_K_M, llama.cpp on CPU).
Each guarded run: 3 fake patients, 12 calls, 39 turns. The leak scan counts the
known fake values, exact and sound-alike. "Before" is PHIZero off, unless the
row names an older version or mode.

| Check | Before | With PHIZero | Source |
|---|---|---|---|
| PHI values that reached the AI model (Python agent) | 6 of 6 | **0 of 18**, in 5 of 5 runs | [V0.3-REPORT.md](V0.3-REPORT.md) |
| PHI values that reached the AI model (.NET agent) | 5 of 6 | **0 of 18**, in 5 of 5 runs | [DOTNET-V0.1-REPORT.md](DOTNET-V0.1-REPORT.md) |
| Caller's name said back by the model and sent to cloud TTS | 1 ("Thank you Marisol") | **0** | [V0.3-REPORT.md](V0.3-REPORT.md) |
| PHI in agent logs / traces (Python) | 6 / 6 | **0 / 0** | [V0.3-REPORT.md](V0.3-REPORT.md) |
| Outside connections that got out | 0 of 5 | **0 of 5** | [V0.3-REPORT.md](V0.3-REPORT.md) |
| LiveKit over real WebRTC audio, local server | not run | **0 of 6**, 13 of 13 turns right | [V0.3-REPORT.md](V0.3-REPORT.md) |
| Garbled first-mention name words left, with an appointment list | 13 to 15 of 140 (rules only) | **0 of 140** | [V0.3-REPORT.md](V0.3-REPORT.md) |
| Everyday words lost in tool results (over-masking) | 46 of 310 (v0.2) | **0 of 310** (v0.3) | [V0.3-REPORT.md](V0.3-REPORT.md) |
| Proof report verdict | FAIL | **PASS** | both reports |

| Tests | Count | Source |
|---|---|---|
| pytest (Python) | 120 passed (77 at the v0.3.0 tag) | [DOTNET-V0.1-REPORT.md](DOTNET-V0.1-REPORT.md), [V0.3-REPORT.md](V0.3-REPORT.md) |
| xUnit (.NET) | 71 passed | [DOTNET-V0.1-REPORT.md](DOTNET-V0.1-REPORT.md) |
| Shared cases in `spec/cases/`, run by both suites | 41 (32 core + 9 golden call scripts) | [DOTNET-V0.1-REPORT.md](DOTNET-V0.1-REPORT.md) |

Earlier history: [BUILD-REPORT.md](BUILD-REPORT.md) (v0.1),
[V0.2-REPORT.md](V0.2-REPORT.md) (v0.2). Raw run data is in [`docs/`](docs/).

## Quick start

PHIZero is not on PyPI or NuGet yet. Install from a clone.

```bash
git clone https://github.com/opencareLabs/phizero
cd phizero
```

### Python

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e .                # add extras as needed: -e ".[pipecat,livekit,otel]"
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
route.engine   # -> "local-piper": the sentence carries PHI, so it skips the cloud TTS
```

### .NET

Needs the .NET 10 SDK. The name finder is a local BERT NER model in ONNX
(MIT licence, about 104 MiB), downloaded once. The commands below use the same
pinned revision as CI.

```powershell
$d = "dotnet\models\bert-base-NER"; mkdir $d -Force
$b = "https://huggingface.co/Xenova/bert-base-NER/resolve/8e892123e8b7c2c0c2bd1dcb598b7d244c4e53aa"
curl.exe -L -o "$d\model_quantized.onnx" "$b/onnx/model_quantized.onnx"
curl.exe -L -o "$d\vocab.txt" "$b/vocab.txt"
curl.exe -L -o "$d\config.json" "$b/config.json"
$env:PHIZERO_NER_MODEL = (Resolve-Path $d).Path

dotnet test dotnet/PHIZero.slnx -c Release                                   # 71 tests
dotnet run --project dotnet/src/PHIZero.Cli -c Release -- check examples/policy.yaml
```

On Linux or macOS, use the same URLs with `curl -L -o` and
`export PHIZERO_NER_MODEL=$PWD/dotnet/models/bert-base-NER`.

## Features

| Hop | What PHIZero does |
|---|---|
| AI model | Finds PHI and swaps it for stable tokens (`[PHONE_1]`). Real values go back after the model. Uses the agent's last question as context, so "four four seven, two nine one" after "your record number?" is a record number. |
| STT / TTS | A policy lists which engines may get PHI. A sentence with PHI headed for a cloud TTS that may not have it goes to a local engine, or is spoken as "the number on file". |
| Tools | Each tool gets real values only for the labels it is allowed. Raw PHI to any other tool is blocked. Tool results are masked before they go back to the model. |
| Transcripts | Masked, sealed with your key (AES-256-GCM), deleted after N days. |
| Transit | Refuses `http://`, `ws://`, plain RTP/SIP. Checks TLS 1.2+ with a real handshake. mTLS can be required. |
| Logs, traces | Python: a `logging` filter, a loguru patcher and an OpenTelemetry span processor. .NET: an `ILogger` wrapper, a `Microsoft.Extensions.Compliance` redactor and an OpenTelemetry processor. All scrub PHI before it is written. |
| Evals | Fake patient calls. Only numbers, booleans, enums and IDs may leave. Free text is blocked. |
| Vendors | Flags known traps: Google STT data logging, Azure batch output storage, ElevenLabs `enable_logging`, OpenAI 30-day retention, Deepgram's model improvement program. |
| Garbled names | Sound-alike matching against names PHIZero knows: heard once, added with `remember`, or on a watch list (`guard.watch("NAME", todays_appointments)`). |
| Proof | JSON and Markdown report: hops, locks, engines, blocked events, and a leak scan of what left. It holds counts, never values. Same JSON shape in Python and .NET ([`spec/report-shape.yaml`](spec/report-shape.yaml)). |

## Pipecat

```python
from phizero.adapters.pipecat import PHIMaskProcessor, PHIUnmaskProcessor, phi_tts_router, guard_tool

unmask = PHIUnmaskProcessor(guard, call_id, tts_engine="cloud-tts")
pipeline = Pipeline([
    transport.input(), stt, user_aggregator,
    PHIMaskProcessor(guard, call_id, llm_engine="cloud-llm"),
    llm, unmask,
    phi_tts_router(unmask, {"cloud-tts": cloud_tts, "local-piper": piper_tts}),
    transport.output(), assistant_aggregator,
])
llm.register_function("book_appointment", guard_tool(guard, call_id, "book_appointment", book))
```

## LiveKit Agents

For LiveKit Agents 1.9. It uses the public `Agent` nodes; no LiveKit change is needed.

```python
from phizero.adapters.livekit import PHIZeroAgent, phi_tool
from phizero.logs import install_log_filter

agent = PHIZeroAgent(guard=guard, session_id=ctx.room.name,
                     llm_engine="cloud-llm", stt_engine="local-whisper",
                     tts_engine="cloud-tts", tts_by_engine={"cloud-tts": cloud_tts, "local-piper": piper_tts},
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

## .NET

Three packages, built from source: `PHIZero` (guard, `IChatClient` guard,
Semantic Kernel filters, log and trace scrub, transit and vendor checks, proof
report), `PHIZero.Azure` (optional Azure Health Data Services de-identification
finder, off by default, and Azure AI Speech checks) and `PHIZero.Cli`
(`phizero check`, `phizero report`, `phizero keygen`).

```csharp
var guard = new PHIGuard(Policy.Load("phizero.yaml"));   // same policy schema as Python
guard.Watch("NAME", todaysAppointments);

IChatClient chat = new ChatClientBuilder(modelClient)
    .UseFunctionInvocation()
    .UsePHIZero(guard, "cloud-llm", o => (string)o!.AdditionalProperties!["call"]!)
    .Build();

kernel.UsePHIZero(guard, "cloud-llm");                    // Semantic Kernel
builder.Logging.AddPHIZeroScrub(guard, new MyFileLoggerProvider());
```

Full guide and the differences from the Python package: [dotnet/README.md](dotnet/README.md).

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
local_tts: local-piper
transit: {min_tls: "1.2", require_mtls: false}
transcripts: {encrypt: true, key_env: PHIZERO_TRANSCRIPT_KEY, retention_days: 30}
tools:
  book_appointment: {allow_phi: [NAME, DOB]}
  send_sms: {allow_phi: []}
```

* **The shared rules** ([`spec/rules.yaml`](spec/rules.yaml)): question
  patterns ("your record number?" means the answer is an MRN), pattern finders,
  and word lists. Both packages read it. Change a rule there, then run both test
  suites.

## What it does not do

* **STT and TTS must hear real words.** PHIZero does not mask audio. The STT
  engine must be local or under a BAA/DPA. The voice itself can identify a person.
* **Realtime speech-to-speech models** get raw audio. Only routing helps there.
  The LiveKit add-on guards the STT, model, TTS pipeline only.
* **First mentions.** A garbled name said for the first time, not on any watch
  list, with no name question before it, can still be missed: 10 to 15 of 140
  name words in the v0.3 study without a list.
* **Names in text never heard before** (for example a tool result) depend on the
  name finder: Python missed 31 of 110 name words in that count, .NET 2 of 110.
  Put the names your tools return on a watch list.
* **English first.** Spoken digits and the context rules are English. Other
  languages need their own model and patterns.
* **No detector is perfect.** The leak scan proves 0 of the values you know. It
  cannot prove an unknown value was caught.
* **The vendor check reads your policy file.** It does not log in to the
  vendor. Confirm each setting in the vendor console. The transit probe checks
  the TLS version and certificate, not the vendor's own handling.
* **Not tested against real cloud vendors.** No real cloud STT, TTS, model,
  Azure or LiveKit Cloud call has been made ($0, fake-data rule).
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

Supply chain: CodeQL (Python, C#), OpenSSF Scorecard, dependency review on
pull requests, CycloneDX SBOMs and a licence check on every pull request
([`supply-chain.yml`](.github/workflows/supply-chain.yml)), and Actions pinned
to commit SHAs. A tag push builds packages, signs build provenance and attaches
packages and SBOMs to a draft GitHub Release
([`release.yml`](.github/workflows/release.yml)); verify a file with
`gh attestation verify <file> --repo opencareLabs/phizero`. Nothing is
published to PyPI or NuGet.

## Roadmap

These are open items from the reports, not dates.

* Publish to PyPI and NuGet (owner's decision; nothing is published yet).
* LiveKit with the .NET agent.
* Port Presidio's UK NHS, US passport and medical-licence recognizers to .NET.
* Languages other than English.
* Tests against real cloud vendors under a BAA/DPA, with fake data.

## Contributing

Bug reports, fixes and new rules are welcome. Read
[CONTRIBUTING.md](CONTRIBUTING.md) first. The short version: fake data only,
a test that shows the leak before the fix, and every change to `spec/` must pass
in both Python and .NET.

* Questions and help: [SUPPORT.md](SUPPORT.md)
* Code of conduct: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
* Changes per version: [CHANGELOG.md](CHANGELOG.md)

## Security

Found a way PHI gets past PHIZero? Do not open a public issue. Report it
privately: [SECURITY.md](SECURITY.md). Never send real patient data, not even
in a private report.

## License

Apache-2.0. Copyright 2026 opencareLabs. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
The .NET name finder model ([Xenova/bert-base-NER](https://huggingface.co/Xenova/bert-base-NER))
is MIT-licensed and is downloaded, not committed.
