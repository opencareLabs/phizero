# PHIZero v0.1 build report

Date: 14 Dec 2026, 15:58 to about 17:55 IST. Built and tested locally on a PC with fake data only. No GPU was used and nothing was spent.

## Where it is

| Item | Value |
|---|---|
| Folder | `R:\GitHub Profile\PHIZero` |
| Remote | [opencareLabs/phizero](https://github.com/opencareLabs/phizero). Private, confirmed with `gh repo view` (`"visibility":"PRIVATE"`). |
| Branch pushed | `v0.1-build` |
| Code head pushed | `de55b10522eb5caa27adf8139c1b713ef224b063`, confirmed with `git ls-remote origin v0.1-build` |
| `main` on the remote | **Not pushed.** A Kiro Crew safety rule (`git-publish-push-protected-branch-name`) blocked `git push origin main`. The work is on `v0.1-build`. A person can make it `main` by merging a PR from `v0.1-build`, or by running `git push origin v0.1-build:main` from this folder. `git ls-remote origin main` shows nothing yet. |
| PyPI name | `phizero` was free (HTTP 404) on 14 Dec 2026 at 16:01 IST. Nothing was published. |
| License | Apache-2.0. `NOTICE` reads "Copyright 2026 opencareLabs". |

This file is committed after that head, so the final head is one commit later. The worker's done report gives its sha.

## What was built

| Part | Module | State |
|---|---|---|
| 1. LLM hop: reversible masking | `detect.py`, `vault.py`, `guard.py` | Done. Uses Presidio plus PHIZero recognizers for MRN, member ID, street address, DOB and spoken digits. The previous turn is used as context (presidio#2315). Tokens are stable within a session (`[PHONE_1]`). The vault lives in memory, or in an AES-256-GCM file sealed with your key. |
| 2. STT/TTS engine allowlist | `policy.py`, `guard.Session.for_tts` | Done. A sentence with PHI goes to the local TTS (`route_local`) or is spoken in neutral words (`block`). An STT engine without `phi_allowed` fails the policy check. |
| 3. Transcripts | `transcripts.py` | Done. Text is masked, then sealed per record with AES-256-GCM. The call id is used as AAD. Files older than N days are purged. |
| 4. Transit | `transit.py` | Done. `http`, `ws`, `rtp`, `sip` and plain `grpc` are refused. TLS 1.2+ is checked with a real handshake (`--probe`). mTLS can be required, and a client certificate can be set. |
| 5. Tool calls | `guard.Session.tool_args` / `tool_result` | Done. Each tool has its own allowlist of PHI labels. Raw PHI of any other label is blocked. Tool results are masked before they go back to the LLM. |
| 6. Logs and traces | `logs.py` | Done. A stdlib `logging` filter (exceptions included), a loguru patcher (Pipecat logs through loguru), and an OpenTelemetry span processor that scrubs span names, attributes, events and status. |
| 7. Evals | `evals.py`, `export.py` | Done. Fake patients with booking, refill and intake scripts. The scores-only gate lets numbers, booleans, enums and IDs out. Free text is blocked, and so is any string or key that holds a value the vault has seen. |
| 8. Proof report | `report.py`, `leakscan.py` | Done. Writes JSON and Markdown: hops, locks, engines, vendor findings, counts, blocked events, and a leak scan ("0 of N"). The report holds no values. |
| 9. Vendor settings check | `vendors.py` | Done, docs-based, 7 rules: Google STT data logging, Azure batch output storage and custom endpoint logging, ElevenLabs `enable_logging`, OpenAI zero data retention, Deepgram MIP opt-out, and vendor debug-log retention. A remote engine allowed PHI without a recorded BAA/DPA also fails. |
| Pipecat adapter | `adapters/pipecat.py` | Done. `PHIMaskProcessor` goes before the LLM and masks the whole context. `PHIUnmaskProcessor` rejoins tokens split across stream chunks and decides per sentence. `phi_tts_router` builds a ParallelPipeline with one TTS branch per engine. `guard_tool` wraps function handlers. |
| CLI | `cli.py` | `phizero check <policy> [--probe] [--json]`, `phizero report ...`, `phizero keygen`. |
| README | `README.md` | Plain English, one diagram, quick start, honest limits. |
| 9-step table | `STUDY.md` | At the top of the file. |

Library versions (all maintained, Dec 2026 releases): presidio-analyzer 2.2.366, spaCy 3.8.21 with en_core_web_lg 3.8.0 (the demo uses md, see limits), cryptography 51.0.1, pydantic 2.14.4, PyYAML 6.0.4, pipecat-ai 1.18.0, opentelemetry-sdk 1.46.1, pytest 9.2.0. Demo only: faster-whisper 1.2.1 and piper-tts 1.9.1. presidio-anonymizer is not used: it pins cryptography below 51, and PHIZero does its own reversible replacement.

## Tests

`pytest`: **44 passed** in 13.8 s, CPU only.

| File | Tests | What it proves (each test shows the leak without the guard, then no leak with it) |
|---|---|---|
| `test_llm_mask.py` | 7 | 3 scripts x 3 fake patients: every PHI value reaches the LLM without the guard, none with it. Tokens are reversible and stable. Presidio's default finds nothing in a spoken record number; with the previous turn it becomes `[MRN_1]`. "last week" and "metformin" are kept. The vault is sealed at rest, and a wrong key fails. |
| `test_tts_routing.py` | 6 | Naive re-insert sends name and phone to the cloud TTS. Route-local, block (neutral words), raw PHI from the LLM, clean text to the cloud, and the STT policy rule. |
| `test_transit.py` | 11 | Plain schemes are refused and TLS schemes pass. mTLS requirement. A real local TLS 1.2 server: the probe reports `TLSv1.2`, is refused when the minimum is 1.3, and is refused for an untrusted certificate. |
| `test_logs_traces.py` | 3 | stdlib logging (with an exception), loguru, OpenTelemetry spans. |
| `test_export_evals.py` | 4 | Free text leaks without the gate. The gate blocks `$.notes`, passes scores, and blocks PHI shaped like an ID or used as a key. |
| `test_transcripts_tools.py` | 6 | Transcripts are masked and sealed, a key is required, retention purge works. Tool allowlist, raw PHI to a tool is blocked, tool results are masked. |
| `test_vendors_report_cli.py` | 3 | Vendor traps, `phizero check` exit codes, and `phizero report` (PASS with 0 of 1; a leaked file flips it to FAIL). |
| `test_pipecat_adapter.py` | 4 | The LLM context is masked inside a real Pipecat pipeline. A stale question does not mask agent or system text. Split tokens are rejoined and routed (PHI sentence to local, clean sentence to cloud). `guard_tool`. |

## Demo numbers (last run, 14 Dec 2026, about 17:40 IST)

Setup: Docker `--internal` network `172.31.0.0/24` with no default route (the agent's route table shows one subnet route and no gateway). Containers: agent (local Whisper base.en, real Pipecat 1.18 pipeline with the PHIZero processors, local Piper), LLM stub and cloud-TTS stub (both marked not allowed PHI; they log everything they receive), and a fake-patient caller. Every hop between containers uses TLS 1.3 from a throwaway demo CA. Each call: Piper speaks, Whisper hears, the reply is recorded inside, then scored inside after the calls.

| Check | Guarded (PHIZero on) | Unguarded control (PHIZero off) |
|---|---|---|
| Fake patients, calls, turns | 3, 12, 39 | 1, 4, 13 |
| Scenario pass rate (booking, refill, intake, lab guardrail) | 1.0, 1.0, 1.0, 1.0 | 1.0, 1.0, 1.0, 1.0 |
| PHI values found in LLM requests | **0 of 18** (39 requests) | **5 of 6** |
| ... in cloud TTS requests | 0 | 0 (the stub LLM only names callers by token, so its replies carry no PHI) |
| ... in the agent log file | 0 | 5 |
| ... in traces (OTel spans) | 0 | 5 |
| ... in agent stdout (Pipecat/loguru) | 0 | 0 |
| ... in the export (`scores.json`) | 0 | 0 |
| ... in transcripts at rest | 0 (sealed) | n/a (none written) |
| Masked before the LLM | NAME 10, DOB 6, MRN 3, PHONE 3, ADDRESS 8, MEMBER_ID 3 | none |
| TTS sentences | 60 to cloud (clean), 15 routed to local Piper (carried PHI) | 17 to cloud |
| Careless export (transcript note added) | blocked | blocked |
| Hops (`phizero check --probe` inside the network) | LLM and cloud TTS: TLS TLSv1.3; STT and Piper: in-process | same |
| Outbound attempts outside the network | 5 (4 caller probes + 1 agent cloud canary), **0 succeeded** | same |
| Same 4 probes on a normal Docker network (control) | all 4 connected, so the probes can see egress | |
| Audio exchanged inside the network | 9,973,608 bytes | |
| Proof report verdict | **PASS** ([docs/demo-report.md](docs/demo-report.md)) | FAIL ([docs/demo-report-unguarded.md](docs/demo-report-unguarded.md)) |
| Wall time | 223 s | about 80 s |

After the run, all `phz-*` containers and the `phz-int` network were removed. The demo certificates were deleted. The image `phizero-demo:0.1` is kept so the demo can run again.

## Re-run the demo

```powershell
cd "R:\GitHub Profile\PHIZero"
powershell -NoProfile -ExecutionPolicy Bypass -File demo\run.ps1
```

Add `-Rebuild` after code changes. Use `-Runs guarded -Patients 1` for a quick run. Reports land in `demo\runs\guarded\report\` and `demo\runs\unguarded\report\`. The script copies the Whisper base.en model from the Hugging Face cache and the Piper voice from `%USERPROFILE%\Downloads\phi-voice-research\floor` (or `PHIZERO_PIPER_VOICE_DIR`).

## Left for v0.2

1. LiveKit adapter: a backend for the `Redactor` protocol in livekit/agents PR #6342. Not started.
2. An OpenAI-compatible proxy for Vapi/Retell "custom LLM" URLs.
3. Streaming STT partials: `InterimTranscriptionFrame` is masked, but not tuned or measured.
4. More languages: patterns and context rules are English only.
5. Accuracy study on varied scripts, accents and real STT noise, with recall numbers. v0.1 uses 3 invented patients and fixed scripts.
6. The vault in `encrypted_file` mode is not yet wired into `PHIGuard` sessions. `Vault.save`/`load` exist and are tested, but a session does not load or save one by itself.
7. Live vendor checks (read settings through each vendor's API) and AWS (Transcribe/Polly) rules.
8. `phizero check` in CI (a GitHub Action), once Sham says the repo can have one.
9. A plain-RTP/SRTP check for SIP media, which is only scheme-level today.

## Known limits

* **Update (14 Dec 2026, later): the demo now uses `en_core_web_lg`.** Docker was raised to 15.7 GiB. `md` stays as a fallback: `run.ps1 -SpacyModel en_core_web_md`. Small vs large numbers are in [DEMO-LARGE-MODEL.md](DEMO-LARGE-MODEL.md); `docs/demo-report*.md` now hold the large-model run. The v0.1 numbers above are from the `md` run. (Before: Docker had 1.9 GB and `lg` was OOM-killed, exit 137.)
* The leak scan proves 0 of the **known** fake values. It cannot prove that an unknown value was caught.
* The scores-only gate does not run the NER detector on dict keys (it misread "https cloud tts vendor" as a name). Keys are checked for shape and for vault values only. Digit-only IDs that the vault has never seen pass.
* `guard.scrub` (logs) works best after the turn was masked once: a first name alone, seen before any masking, can be missed. The demo masks first, then logs.
* Realtime speech-to-speech models get raw audio. Only routing helps there. PHIZero does not change the voice.
* The vendor check reads the settings written in the policy. It does not log in to vendors.
* The LLM is a rule-based stub, not a real model. A real LLM may echo or invent PHI. `for_tts` and `assert_clean` catch raw PHI in replies and context, but this was tested only in unit tests, not with a real model.
* netguard sees Python sockets only. The real no-egress guarantee is the internal network with no route out.
* The demo passes the transcript key with `docker run -e` (it shows in `docker inspect`). Use a secret store in production.
* Line endings: Git warns about LF to CRLF on Windows. No `.gitattributes` was added.

Not checked: LiveKit maintainers' current view of PR #6342; real cloud STT/TTS engines (none were called, $0 rule).
