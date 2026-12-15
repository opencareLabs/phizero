# PHIZero study

| Step | Answer |
|---|---|
| Tame ceiling | Presidio on each turn: 1 of 6 identifier types still reaches the LLM (the spoken record number, 5 of 5 trials), and masks are one-way, so the agent cannot call back (PHI-TTS-STT-RESEARCH.md, floor B). |
| Lever | One guard for every hop of the pipeline, not just the LLM: tokens with re-insert, TTS routing, transcripts, transit, tools, logs, traces, eval export, and a proof report. Leaks go from 6 of 6 to 0 of 6, and infosec gets a machine-checked report. |
| Invariant | Real pain only (livekit/agents #8916, #6050, #6204; r/VoiceAutomationAI 1 Dec 2026; presidio#2315). Not tied to one country (BAA and DPA are fields). Fake data only. $0. Long-term stack: Presidio, spaCy, cryptography AES-GCM, Pipecat, OpenTelemetry SDK. Nothing public until Sham says yes. |
| Proof bar | 44 pytest tests, each showing the leak without the guard and none with it. Demo: 0 of 18 fake PHI values found outside, 0 outside connections, TLS 1.3 on both remote hops, unguarded control leaks 5 of 6. |
| First test | `pytest` (44 pass) and `powershell -ExecutionPolicy Bypass -File demo\run.ps1`. |
| Maintainer fit | Own project (opencareLabs/phizero, private). For upstream later: LiveKit PR #6342 (Redactor protocol) is open since 7 Jul 2026; a PHIZero backend for it is the natural first outside contribution. Not checked live in this build. |
| Pre-mortem | 1. Detector misses a value: guard by context rules, vault re-scan, leak scan of every export. 2. Demo is a toy: guard by a real Pipecat pipeline, real STT/TTS, TLS hops, and an unguarded control. 3. Seen as AI slop: small modules, plain README, honest limits, no claims of compliance. |
| Floor | The LLM-hop masker with re-insert and the TTS router alone (parts 1 and 2). |
| Stop rule | 360-minute budget spent, or Sham says stop. No public release, PyPI or posts until Sham says yes. |

## Notes

* Reused: VoiceGate floor test (Presidio + Piper + Whisper) and the in-VPC
  floor (netguard audit hooks, `--internal` network) from
  `R:\GitHub Profile\PHI-VOICE\`.
* PyPI name `phizero` returned 404 (free) on 14 Dec 2026 16:01 IST. An
  unrelated GitHub repo `yaoyao-jpg/PhiZero` exists.
