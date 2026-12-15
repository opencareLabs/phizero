# Shared responsibility: PHIZero vs the deployer

> PHIZero supports these controls. It is not certified and does not make any
> system HIPAA or GDPR compliant by itself. Not legal advice.

"Deployer" means whoever builds and runs the voice or AI system (a clinic, a
health-tech company or its vendor). "Partly" means PHIZero provides a tool, and
the deployer must still configure, run and check it.

| Area | PHIZero covers | Deployer must | Evidence in this repo |
|---|---|---|---|
| PHI to the AI model | Masks found values with tokens; puts them back after | Pick the model vendor; sign a BAA/DPA (masked text is still PHI) | `src/phizero/guard.py`; `tests/test_llm_mask.py` |
| PHI to STT | Refuses a remote STT engine with no PHI rights or no recorded BAA/DPA | Use a local STT or a vendor under a signed BAA/DPA; set vendor options | `src/phizero/policy.py`, `src/phizero/vendors.py`; `tests/test_tts_routing.py::test_policy_refuses_stt_without_phi_allowed` |
| PHI to cloud TTS | Routes PHI sentences to a local engine or speaks neutral words | Run the local TTS; set the cloud vendor's logging off | `tests/test_tts_routing.py` |
| Tools | Per-tool label allow-list; masks tool results | Decide each tool's rights; secure the tool's own back end | `tests/test_transcripts_tools.py` |
| Logs and traces | Scrubs Python `logging`, loguru, OpenTelemetry; .NET `ILogger`, redactor, OpenTelemetry | Install the scrubbers on every logger; secure the log store | `src/phizero/logs.py`; `tests/test_logs_traces.py`; .NET `AdapterTests` |
| Transcripts at rest | Masked, AES-256-GCM, deleted after N days | Make, store, rotate and back up the key; other data stores | `src/phizero/transcripts.py`; `tests/test_transcripts_tools.py` |
| Data in transit | Refuses plain hops; checks TLS 1.2+ and certificates; optional mTLS | Network security, certificates, firewall, vendor internals | `src/phizero/transit.py`; `tests/test_transit.py` |
| Vendor settings | Flags known retention and logging traps from the policy file | Confirm each setting in the vendor console; PHIZero does not log in | `src/phizero/vendors.py`; `tests/test_vendors_report_cli.py` |
| Evals | Fake patients; scores-only export gate | Keep real data out of eval tools | `src/phizero/export.py`; `tests/test_export_evals.py` |
| Proof and records | Counts-only ledger and per-run report | Keep, review and act on reports; system-wide audit logs | `src/phizero/report.py`; `tests/test_report_shape.py` |
| Audio, voice prints, images | **Not covered** | Treat audio as PHI end to end | README "What it does not do" |
| Names never heard before | **Partly** (NER plus watch lists; misses are measured) | Load today's names into a watch list; review misses | `V0.3-REPORT.md`, `tests/test_v03.py` |
| Users, log-in, access control, MFA | **Not covered** | Identity, roles, MFA, session control | - |
| Risk analysis, DPIA, policies, training | **Partly** (check output and reports are inputs) | Do and document them | [HIPAA.md](HIPAA.md), [GDPR.md](GDPR.md) |
| Contracts (BAA, DPA, transfers) | **Partly** (records that one exists) | Sign and manage them | `src/phizero/vendors.py` |
| Breach response and notice | **Partly** (blocked events are recorded) | Detect, assess, notify | `src/phizero/ledger.py` |
| AI Act transparency (Art. 50) | **Not covered** | Tell callers they are talking to an AI | [EU-AI-ACT-EHDS.md](EU-AI-ACT-EHDS.md) |
| PHIZero's own code | Tests, CodeQL, Scorecard, SBOMs, licence gate, signed release provenance | Pin a version; verify release files with `gh attestation verify`; report bugs privately | `.github/workflows/`, [SECURITY.md](../../SECURITY.md) |
