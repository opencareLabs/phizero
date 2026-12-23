# Changelog

All notable changes to this project are listed here.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Version numbers follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html); before 1.0, a minor version may break things.
Nothing has been published to PyPI yet.

## [Unreleased]

### Added (v0.8.1)
- Spoken emails ("john underscore doe at example dot com") and SSNs after "SSN", "social security" or "my social"
  in the shared rules (`spec/rules.yaml`), with 7 cases in `spec/cases/spoken-email-ssn.yaml`. On VoiceSafeKit's
  SpokenPII held-out set both packages now hide 108 of 108 (v0.8: Python 107, .NET 104).
- `detection.keep_dates_places` (off by default): keeps dates and places for a clinic using HIPAA expert
  determination; Safe Harbor stays the default. `tools/spokenpii_bench.py run --keep-dates-places`.
- A 200-reply read-back set, about half safe to read back (`spec/readback-set.yaml`, made by
  `tools/make_readback_set.py`), shared with the .NET package.
- `tools/langfuse_local.py`: sends fake-patient traces to a self-hosted Langfuse in Docker and scans its API,
  ClickHouse tables and event files.

### Fixed (v0.8.1)
- Leak scan: a software version after a version key ("scope.version": "5.3.0") and digits at the edge of a long
  trace or span id are no longer counted as pieces of a value. Both were false hits, not leaks.

### Proof (v0.8.1)
- Rerun on v0.8.1: phone test (0 of 18; off 4 of 6), shared vault (40 of 40), tricks (12 of 12), SpokenPII
  benchmark both ways, read-back set (0 leaks, 5 over-blocks of 100), self-hosted Langfuse (0 of 18 stored; no
  mask 18 of 18), Azure de-id comparison on the .NET side (Azure alone 9 of 18, PHIZero 0 of 18). The Google V1
  run is carried from v0.8.

### Added (v0.8)
- Cards and secrets in the shared rules (`spec/rules.yaml`): `CARD` for a card number said in words next to a card
  word or after a card question; `EXPIRY` for a card expiry only in that card window; `SECRET` for a PIN after "PIN"
  (also in money form, "PIN $4,990"), a password, passcode, one-time or verification code up to the end of the
  sentence, and API keys by their published prefixes. A `SECRET` is never put back by `unmask` and never spoken;
  only a tool whose `allow_phi` lists `SECRET` gets it. 16 shared cases in `spec/cases/cards-secrets.yaml`.
- Keypad entries: `<dtmf_inputs>...</dtmf_inputs>` (LiveKit) and `DTMF: 1234` (Pipecat's DTMFAggregator) are masked
  in every turn. Log and trace fields named `Digits`, `dtmf*`, `password`, `pin`, `otp`, `api_key` are replaced
  whole by `[SECRET]` (`PHIGuard.scrub_field`); `Digits=1234` in a log line loses its value.
- Never speak a token: before the voice, token-shaped text the call did not issue becomes "that detail" and is
  logged (`tts/unknown_token`, labels only). Only PHIZero's own label names count.
- Read-back gate (`read_back`, off by default) and `Session.set_verified()`; call-scoped tool ID arguments
  (`tools.<name>.id_args`); fake-caller scripts in `spec/readback-evals.yaml`, `phizero.evals.readback_evals` and
  `tools/readback_eval.py`, counting leaks and over-blocks.
- Memory hop: `PHIGuard.for_memory()` / `Session.for_memory()` and `memory.allow_labels`.
- Sentry: safe `data_collection` preset and scrub hooks for sentry-sdk 3.x (`phizero.sentry`, `[sentry]` extra).
  Spans go through `before_send_span` (sentry-sdk 3.x has no `before_send_transaction`).
- Langfuse and LangSmith mask functions (`phizero.tracing_masks`, `[langfuse]` and `[langsmith]` extras).
- `phizero map`: vendor, hop, BAA/DPA flag and PHI count per engine from a run; flags vendors that got PHI with no
  BAA/DPA; "not watched" for engines PHIZero cannot see. JSON shape in `spec/map-shape.yaml`.
- SpokenPII-ASR benchmark harness (`tools/spokenpii_bench.py`, VoiceSafeKit held-out set, MIT, pinned at f89d28f).
- Ledger: `masked` events carry the `engine`; policy kinds `observability` and `memory`.
- Proof tests: a TTS retry error with the sentence (livekit/agents#8716), OTel `exception.message`, a multi-step
  tool loop where every model message holds tokens only.

### Changed (v0.8)
- Version 0.8.0 (it was 0.3.0 in `pyproject.toml` while the README said v0.7).
- An address may not run over "am", "pm", "with", "at": "at 3 pm with Dr. Lee" is no longer an address.
- The Google Cloud test image is `phizero-gcp:0.8`.

### Added (v0.7)
- Numbers said in pieces: after the agent asks for a number, an ID, a date of birth or a phone, every run of 2+ digits
  (written or spoken) in the caller's answer and the turn after it is masked, and the window stays open while digit
  pieces keep coming. `PHIGuard.scrub` (logs, traces) applies the same window; the vault finds a short piece it
  learned when it is said again. Found on a real phone call (opencareLabs/phizero-dotnet).
- Leak scan: a piece of a value counts as `fragment` (3+ digits, or 2 said on their own; not inside a time, a date,
  an ID, a decimal, a JSON number, a key=value counter or a traceback line number).
- Google Cloud test: Speech-to-Text V2 live streaming (`tools/gcp-live/run.ps1 -Stt v2-stream`).

### Fixed (v0.7)
- A lower-case employer made of everyday words ("i work at home depot") was missed (`PHZ_EMPLOYER_NAME`).
- The age of a thing ("the building is 100 years old") was masked (`not_if_before` / `not_if_after` rule fields).

### Added (v0.6)
- Ages over 89, employers and vehicle plates, the three kinds the Azure de-identification service found and PHIZero
  did not: new shared rules in `spec/rules.yaml` (labels `AGE`, `EMPLOYER`, `PLATE`) and 12 shared cases in
  `spec/cases/details.yaml` (written, spoken and misheard forms, and everyday text that must stay). A pattern may
  name a `group` (only that part is masked), and two new checks: `not_everyday`, `plate_like`. No country's ID
  format is built in.
- Shared, encrypted vault store: `PHIGuard(policy, vault_store=...)`, `phizero.vault.VaultStore`,
  `InMemoryVaultStore` (default) and `phizero.redis_store.RedisVaultStore` (`[redis]` extra) for several copies of
  an app. Same design and server layout as phizero-dotnet's `RedisVaultStore`; a Python copy and a .NET copy with
  the same key share one store. `end_session` purges the store.
- `PHIScrubSpanProcessor(..., event_names=[...], unknown_events="rename"|"drop")`: a span event whose name is not on
  the allow list is renamed to `phizero.event` (default) or dropped. Before, every name was scrubbed and kept.
- Fuzzing: an Atheris harness (`fuzz/fuzz_phizero.py`) in a new `Fuzz` workflow, and Hypothesis property tests.
- `examples/pipecat-clinic-bot/phone_test.py`: a phone-style Pipecat test (Twilio wire format over a local
  WebSocket, Whisper, Ollama, Kokoro). Proof: `docs/proof/pipecat-phone-ollama.md`.

### Changed (v0.6)
- `KokoroVoice.load` warms the model up (`warm=True`), and `stream` starts with a short first piece and renders the
  next ones on a thread, with ONNX Runtime threads that do not spin. First audio on the PC CPU: median 0.91 s
  (v0.5 way in the same run: 2.8 s). `synthesize` keeps whole sentences.

### Docs (v0.6)
- README brought up to v0.6: a new proof image and table for the phone-style Pipecat test (`docs/assets/phone-test.png`,
  drawn by `tools/proof_card.py` from `docs/proof/evidence-v06/pipecat-phone/`), the v0.6 test counts (221 pytest,
  69 shared cases, fuzzing), the trace event allow list, the v0.6 limits, and the re-run of PHIZero against the Azure
  de-identification service alone on v0.6 (phizero-dotnet).

### Fixed (v0.6)
- `examples/pipecat-clinic-bot/bot.py` routed PHI sentences to a `local-piper` branch while the example policy names
  `local-kokoro`, so those sentences reached no voice. The branch now uses the policy's `local_tts`.

### Added
- `local-kokoro`, the default local voice for sentences with PHI: `phizero.kokoro.KokoroVoice` runs Kokoro-82M
  (Apache-2.0) as ONNX on CPU, with misaki's lexicon and an Apache-2.0 BART fallback for unknown words. No espeak-ng
  or other GPL code (`pip install -e ".[kokoro]"`, licence gate covers the extra). `DEFAULT_LOCAL_TTS` in
  `phizero.policy`; an unset `local_tts` uses `local-kokoro` when the policy lists it. Examples and docs use it.
  `local-piper` still works when named. Setup, checksums and PC CPU speed: [docs/local-tts.md](docs/local-tts.md).

### Docs
- README proof images redrawn as white cards, stop by stop (`tools/proof_cards.py`: HTML/CSS with Inter and Lucide
  icons, rendered to PNG at 2x). Detail moved to Markdown tables under each image. No text under 13 px on a phone.

### Project
- GOVERNANCE.md (maintainers, decisions, merges, design issues first). Commits need a DCO sign-off,
  checked by the `DCO` workflow on every pull request. CONTRIBUTING.md has the contribution rules.

### Added (v0.5)
- Spelled-out values: a known value said letter by letter ("Q-U-E-N", "M. A. R."), in the NATO alphabet,
  reversed, or split over sentences ("555. Then 301.") is masked and routed like the value (`phizero.spelled`,
  `Vault.find_known`). The leak scan reads the same forms, so a missed one is reported.
- `Session.tts_stream(engine)` and `phizero.guard.sentence_cut`: streamed LLM text is held while a sentence
  may be one piece of a spelled or split value. The Pipecat and LiveKit adapters use the same cut.
- Shared rules: Presidio's UK NHS (with the check digit), US passport and DEA medical licence (with the check)
  recognizers in `spec/rules.yaml` (`validate: nhs_mod11 | dea_luhn`), so the .NET package finds them the same way.
- Shared spec cases: `spec/cases/tricks.yaml` (12) and `spec/cases/ids.yaml` (3); the spec runner has a
  `tts_stream` step.

### Changed
- README: proof images (light and dark) drawn by `tools/proof_card.py` from the evidence files: the Google
  Cloud run, the voice route and the trick cases before and after v0.5 (`docs/proof/evidence-v05/tricks.json`);
  a link to the .NET Azure proof and a table of ways to try it.
- The .NET package moved to its own repository, [opencareLabs/phizero-dotnet](https://github.com/opencareLabs/phizero-dotnet),
  with its git history: `dotnet/`, `demo-dotnet/`, `examples/dotnet-azure-chat/`, the NuGet smoke tools and the .NET
  reports. `spec/` stays here as the source of truth; phizero-dotnet fetches it at a pinned commit. CI, CodeQL,
  Dependabot, the SBOM and the release workflow here are Python only.

### Added
- Shared spec: `spec/rules.yaml` is the one rules file for the Python and .NET packages; 41 shared cases in
  `spec/cases/` (run by pytest here and by xUnit in phizero-dotnet); one report shape (`spec/report-shape.yaml`).
- Medicine slot rule ("a refill of my X" is a medicine, not a name) and drug-like words are never names, in both packages.
- Contractions ("I'm", "That's") are never unsure-word names, in both packages.
- `settings: {self_hosted: true}` marks a PHI service you run yourself.
- Compliance docs in `docs/compliance/` (HIPAA, GDPR, EU AI Act and EHDS, shared responsibility, OpenSSF Best
  Practices answers). They map rules to code and tests; PHIZero is not certified and these are not legal advice.
- Supply chain: CodeQL, OpenSSF Scorecard, dependency review, a CycloneDX SBOM and a licence gate
  (`tools/sbom.sh`, `tools/license_check.py`), a tag-only release workflow with signed build provenance and a draft
  GitHub Release (no PyPI publish). All Actions pinned to commit SHAs.
- README rewrite, code of conduct, issue and PR templates, CODEOWNERS, SUPPORT.md, Dependabot, this changelog.
- `examples/pipecat-clinic-bot`: Pipecat voice bot with PHIZero on the model and TTS hops; local engines only.

### Fixed
- A question that asks for several items at once ("your full name, date of birth, and record number?")
  no longer labels the whole answer as the first item. Before, "My name is X." became `My name is [DOB_1].`
  and "Also text me a reminder at 555-..." was masked whole, so the model could not use the tokens.
  Fixed here and in phizero-dotnet; new shared case `question-for-several-items`.

## [0.3.0] - 2026-12-15

### Added
- Demo uses a real local model (Qwen3-4B-Instruct-2507, llama.cpp, CPU) behind a logging proxy.
  0 of 18 PHI values reached it in 5 of 5 runs. See [V0.3-REPORT.md](V0.3-REPORT.md).
- Watch lists for garbled first mentions: `guard.watch(...)` and `session.watch(...)`; `session.note_unsure(...)`
  for low-confidence STT words.
- LiveKit Cloud recording check: `PHIZeroAgent` refuses a recorded LiveKit Cloud session by default
  (`cloud_recording="refuse"`).
- LiveKit test over real WebRTC audio on a local server.
- GitHub Actions CI (ruff + pytest), SECURITY.md, CONTRIBUTING.md.

### Fixed
- Call ids and LiveKit room names in logs are no longer masked (0 of 24, was 24 of 24).
- A found name no longer swallows the next word (0 of 310 everyday words lost, was 46 of 310).
- A street address split by STT is masked from its start.
- Log file names and traceback line numbers are kept.

## [0.2.0] - 2026-12-14

### Added
- Garbled names: sound-alike match against known names; a partly found name grows over garbled neighbours.
- The final check before the model keeps and masks what it finds; the log filter runs the same full check.
- `extra=` fields in logs are scrubbed (LiveKit writes transcripts as `lk.pii.*`).
- Leak scan counts exact and sound-alike finds.
- LiveKit Agents add-on: `PHIZeroAgent` and `phi_tool`.

See [V0.2-REPORT.md](V0.2-REPORT.md).

## [0.1.0] - 2026-12-14

### Added
- Reversible masking before the model with the previous turn as context, token vault (memory or AES-256-GCM file).
- STT/TTS engine allow-list and PHI-aware TTS routing.
- Masked, sealed transcripts with N-day delete.
- Transit check (TLS 1.2+, real handshake, optional mTLS).
- Per-tool PHI allow-lists; tool results masked.
- Log and trace scrub (logging, loguru, OpenTelemetry).
- Scores-only eval export gate, vendor settings check, proof report and leak scan, `phizero` CLI.
- Pipecat adapter.

See [BUILD-REPORT.md](BUILD-REPORT.md).

[Unreleased]: https://github.com/opencareLabs/phizero/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/opencareLabs/phizero/tree/v0.3.0
[0.2.0]: https://github.com/opencareLabs/phizero/commit/ce309af
[0.1.0]: https://github.com/opencareLabs/phizero/commit/de55b10
