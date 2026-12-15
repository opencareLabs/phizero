# Changelog

All notable changes to this project are listed here.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Version numbers follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html); before 1.0, a minor version may break things.
Nothing has been published to PyPI or NuGet yet.

## [Unreleased]

### Added
- .NET v0.1 (`PHIZero`, `PHIZero.Azure`, `PHIZero.Cli`, .NET 10): guard, `IChatClient` guard, Semantic Kernel
  filters, `ILogger` scrub and compliance redactor, OpenTelemetry processor, transit and vendor checks, leak scan,
  proof report, transcripts at rest, local BERT NER name finder in ONNX Runtime. 71 xUnit tests.
  See [DOTNET-V0.1-REPORT.md](DOTNET-V0.1-REPORT.md).
- Shared spec: `spec/rules.yaml` is read by both packages; 41 shared cases in `spec/cases/` run in pytest and xUnit;
  one report shape (`spec/report-shape.yaml`).
- Medicine slot rule ("a refill of my X" is a medicine, not a name) and drug-like words are never names, in both packages.
- Contractions ("I'm", "That's") are never unsure-word names, in both packages.
- `settings: {self_hosted: true}` marks a PHI service you run yourself.
- CI: a `dotnet` job (build, xUnit, pack; not published).
- Compliance docs in `docs/compliance/` (HIPAA, GDPR, EU AI Act and EHDS, shared responsibility, OpenSSF Best
  Practices answers). They map rules to code and tests; PHIZero is not certified and these are not legal advice.
- Supply chain: CodeQL (Python, C#), OpenSSF Scorecard, dependency review, CycloneDX SBOMs and a licence gate
  (`tools/sbom.sh`, `tools/license_check.py`), a tag-only release workflow with signed build provenance and a draft
  GitHub Release (no PyPI or NuGet publish). All Actions pinned to commit SHAs.
- README rewrite, code of conduct, issue and PR templates, CODEOWNERS, SUPPORT.md, Dependabot, this changelog.
- .NET demo: `demo-dotnet\run.ps1 -Chat sk` sends the agent's model calls through Semantic Kernel with the
  PHIZero kernel filters, against the real local model. See [V0.4-REPORT.md](V0.4-REPORT.md).
- `tools/nuget-local-smoke.ps1`: packs the library, installs it from a local folder feed into a fresh console
  app and runs a smoke test (nothing is published).
- `examples/pipecat-clinic-bot`: Pipecat voice bot with PHIZero on the model and TTS hops; local engines only.
- `examples/dotnet-azure-chat`: Microsoft.Extensions.AI chat app with tool calls, shaped for Azure OpenAI
  (placeholders only), run against a local model.

### Fixed
- .NET Semantic Kernel filter: a chat prompt (`<message role="...">`) is now masked one message at a time,
  with the assistant's question as context for the user's answer. Before, a spoken record number
  ("four four seven, two nine one" after "your record number?") lost its label and was not masked.
  HTML-encoded values (`O&#39;Callaghan`) are decoded before masking. 5 new xUnit tests.
- A question that asks for several items at once ("your full name, date of birth, and record number?")
  no longer labels the whole answer as the first item. Before, "My name is X." became `My name is [DOB_1].`
  and "Also text me a reminder at 555-..." was masked whole, so the model could not use the tokens.
  Fixed in both packages; new shared case `question-for-several-items`.
- `PHIZero.Cli` tool package drops ONNX Runtime's iOS and Android files and `.lib` files: 183 MB to 54 MB.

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
