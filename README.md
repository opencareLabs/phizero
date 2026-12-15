# PHIZero

[![CI](https://github.com/opencareLabs/phizero/actions/workflows/ci.yml/badge.svg)](https://github.com/opencareLabs/phizero/actions/workflows/ci.yml)

PHIZero keeps patient data (PHI / ePHI) out of every hop of a healthcare AI
pipeline, and writes a report that proves it.

It is a Python library (3.11+, Apache-2.0). It is not tied to one country:
the same policy file holds US (BAA) and EU/UK (DPA) facts.

> **Not a compliance guarantee. Not legal advice.** PHIZero lowers what leaks
> and reports what it saw. It does not make a system HIPAA or GDPR compliant.
> You stay responsible for your BAA/DPA, your vendors' settings and your own
> risk review. Alpha software (v0.3.0). Use fake data to try it.

## The idea in one picture

Speech engines must hear real words, so they cannot be masked. Each hop gets
its own fix instead.

```mermaid
flowchart LR
  A[Caller audio] -->|TLS| STT[STT<br/>local or BAA/DPA only]
  STT --> M[Mask<br/>Marisol -> NAME_1]
  M -->|tokens only, TLS| LLM[LLM<br/>any vendor]
  LLM --> U[Unmask]
  U -->|clean sentence| CT[Cloud TTS]
  U -->|sentence with PHI| LT[Local TTS]
  LLM -. tool call .-> T[Tool guard<br/>per-tool allowlist]
  M -.-> X[Transcripts<br/>masked + AES-256-GCM + N-day delete]
  M -.-> L[Logs and traces<br/>scrubbed]
  E[Eval results] --> G[Scores-only gate] --> OUT[Export]
  R[Proof report<br/>every hop, its lock, 0 of N found]
```

| Hop | What PHIZero does |
|---|---|
| LLM | Finds PHI and swaps it for stable tokens (`[PHONE_1]`). Real values go back after the LLM. Uses the agent's last question as context, so "four four seven, two nine one" after "your record number?" is a record number. |
| STT / TTS | A policy lists which engines may get PHI. A sentence with PHI headed for a cloud TTS that may not have it goes to a local engine, or is spoken as "the number on file". |
| Transcripts | Masked, sealed with your key (AES-256-GCM), deleted after N days. |
| Transit | Refuses `http://`, `ws://`, plain RTP/SIP. Checks TLS 1.2+ with a real handshake. mTLS can be required. |
| Tools | Each tool gets real values only for the labels it is allowed. Raw PHI to any other tool is blocked. |
| Logs, traces | A `logging` filter, a loguru patcher and an OpenTelemetry span processor scrub PHI before it is written. |
| Evals | Fake patient calls. Only numbers, booleans, enums and IDs may leave. Free text is blocked. |
| Vendors | Flags known traps: Google STT data logging, Azure batch output storage, ElevenLabs `enable_logging`, OpenAI 30-day retention, Deepgram's model improvement program. |
| Proof | JSON and Markdown report: hops, locks, engines, blocked events, and a leak scan of what left. It holds counts, never values. |

## Quick start

```bash
pip install -e ".[pipecat,otel]"
python -m spacy download en_core_web_lg
phizero check examples/policy.yaml            # transit + vendor check
phizero check examples/policy.yaml --probe    # also real TLS handshakes
```

```python
from phizero import PHIGuard, load_policy

guard = PHIGuard(load_policy("examples/policy.yaml"))
s = guard.session("call-42")
s.note_agent_turn("And your medical record number, please?")
s.mask("Four four seven, two nine one, eight three.")   # -> "[MRN_1]."
route = s.for_tts("We will call [PHONE_1] back.", "cloud-tts")
# route.engine == "local-piper" when the reply carries PHI
```

Pipecat:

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

LiveKit Agents (1.9, public `Agent` nodes, no LiveKit change needed):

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

Known callers: `guard.session(call_id).remember("NAME", "Ilsabet Duvernoy")` with the
record your own system looked up. Names then match even when STT garbles them
("Il-Sabot", "Adouvernuy").

## The $0 demo

Runs on one PC in Docker, on an `--internal` network with no route out:
local Whisper STT, local Piper TTS, a real open LLM (Qwen3-4B-Instruct-2507,
Q4_K_M GGUF, served by llama.cpp on CPU) behind a logging proxy that stands in
for a cloud LLM vendor, a cloud-TTS stub (not allowed PHI), and a fake patient
caller. The model file is downloaded once at setup, never at call time.

```powershell
powershell -ExecutionPolicy Bypass -File demo\run.ps1            # real local model
powershell -ExecutionPolicy Bypass -File demo\run.ps1 -Llm stub  # rule-based stub, no model download
powershell -ExecutionPolicy Bypass -File demo\livekit\run-livekit.ps1  # LiveKit over WebRTC, local server
```

v0.3 runs (15 Dec 2026, 5 guarded runs with the real model, each 3 fake
patients, 12 calls, 39 turns, `en_core_web_lg`): **0 of 18** PHI values, exact or
sound-alike, reached the model, came back in its replies, or reached the cloud
TTS, the logs, the traces or the export, in every run. **0** outside connections
succeeded. With PHIZero off, the model got 6 of 6 values and echoed a caller's
name back ("Thank you Marisol"), which then went to the cloud TTS. A LiveKit
test over real WebRTC audio (local LiveKit server) also found 0 of 6. Details in
[V0.3-REPORT.md](V0.3-REPORT.md).

## Tests

```bash
pip install -e ".[dev]" ruff
pytest
ruff check .
```

Not on PyPI yet: install from a clone. Security reports: [SECURITY.md](SECURITY.md).
How to help: [CONTRIBUTING.md](CONTRIBUTING.md).

Each part has a test that shows the leak without the guard and no leak with it.

## Honest limits

* Detection is English-first. Spoken digits and the context rules are English.
  Other languages need their own spaCy model and patterns.
* No detector is perfect. PHIZero lowers what leaks; it cannot prove that an
  unknown value was caught. The leak scan proves 0 of the values you know.
* Garbled names are caught by sound-alike match only against names PHIZero
  knows: said and caught once, added with `remember`, or on a watch list
  (`guard.watch("NAME", todays_appointments)`, `session.watch(...)`). A name
  garbled the first time, not on any list, with no name question before it, can
  still be missed. Whisper's unsure words (`session.note_unsure`) help only a
  little (see V0.3-REPORT.md).
* A name the name finder does not know, in text where the name was never heard
  before (for example a tool result), can be missed: 31 of 110 name words in
  the v0.3 count. Put the names your tools return on a watch list.
* Realtime speech-to-speech models get raw audio. Only routing helps there.
  The LiveKit add-on guards the STT-LLM-TTS pipeline only.
* LiveKit Cloud recording (`record=True`, or recording on for the project)
  uploads audio, transcripts, traces and logs. `PHIZeroAgent` refuses to start
  such a session by default (`cloud_recording="refuse"`; `"warn"` logs instead).
* The voice itself can identify a person. PHIZero does not change audio.
* The vendor check reads the settings you write in the policy. It does not
  log in to the vendor. Confirm each setting in the vendor console.
* The transit probe checks the TLS version and certificate, not the vendor's
  internal handling.
* PHIZero is a tool, not legal advice or a compliance certificate.

## License

Apache-2.0. Copyright 2026 opencareLabs. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
