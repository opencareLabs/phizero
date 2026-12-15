# OpenSSF Best Practices badge: prepared answers ("passing" level)

**Status: not registered.** Registering at
[bestpractices.dev](https://www.bestpractices.dev/en/projects/new) needs the
owner's GitHub sign-in, so it waits on the maintainer. The answers below are
ready to paste. Criteria list:
[OpenSSF Best Practices, passing criteria](https://www.bestpractices.dev/en/criteria/0).

Answers marked **Owner to confirm** are about the people, not the code, and
only the maintainer can answer them truthfully.

Repo URLs below are relative to <https://github.com/opencareLabs/phizero>.

## Basics

| Criterion | Answer | Evidence |
|---|---|---|
| description_good | Met | README first paragraph |
| interact | Met | Issues, [SUPPORT.md](../../SUPPORT.md), [CONTRIBUTING.md](../../CONTRIBUTING.md) |
| contribution | Met | [CONTRIBUTING.md](../../CONTRIBUTING.md) |
| contribution_requirements | Met | CONTRIBUTING.md "Changes": tests, fake data, licence of new dependencies |
| floss_license | Met | Apache-2.0, [LICENSE](../../LICENSE) |
| floss_license_osi | Met | Apache-2.0 is OSI-approved |
| license_location | Met | `LICENSE` at the repo root |
| documentation_basics | Met | README quick start, [dotnet/README.md](../../dotnet/README.md) |
| documentation_interface | Met | README "Pipecat", "LiveKit Agents", ".NET", "Configuration" |
| sites_https | Met | GitHub only (HTTPS) |
| discussion | Met | GitHub issues and pull requests |
| english | Met | All docs in English |
| maintained | Met | Commits and merged PRs in Dec 2026 |

## Change control

| Criterion | Answer | Evidence |
|---|---|---|
| repo_public | Met | Public GitHub repo |
| repo_track | Met | Git |
| repo_interim | Met | Feature branches and PRs |
| repo_distributed | Met | Git |
| version_unique | Met | Tags (`v0.3.0`), `pyproject.toml`, `dotnet/Directory.Build.props` |
| version_semver | Met | 0.MINOR.PATCH |
| version_tags | Met | `v0.3.0` |
| release_notes | Met | [CHANGELOG.md](../../CHANGELOG.md) |
| release_notes_vulns | Met (none so far) | CHANGELOG.md will name fixed vulnerabilities |

## Reporting

| Criterion | Answer | Evidence |
|---|---|---|
| report_process | Met | GitHub issues, bug and PHI-leak templates in `.github/ISSUE_TEMPLATE/` |
| report_tracker | Met | GitHub issues |
| report_responses | Met | Issues answered by the maintainer |
| enhancement_responses | Met | Feature request template |
| report_archive | Met | GitHub issues are public and kept |
| vulnerability_report_process | Met | [SECURITY.md](../../SECURITY.md) |
| vulnerability_report_private | Met | GitHub private vulnerability reporting is on (read back 2026-12-15) |
| vulnerability_report_response | Met | SECURITY.md: answer within 7 days (criterion asks 14) |

## Quality

| Criterion | Answer | Evidence |
|---|---|---|
| build | Met | `pip install -e .`; `dotnet build dotnet/PHIZero.slnx` |
| build_common_tools | Met | pip/hatchling, .NET SDK |
| build_floss_tools | Met | Same |
| test | Met | pytest (125) and xUnit (78), 41 shared cases in `spec/cases/` |
| test_invocation | Met | `pytest -q`, `dotnet test dotnet/PHIZero.slnx` |
| test_most | Met | Every hop guard has tests (see [HIPAA.md](HIPAA.md) evidence column) |
| test_continuous_integration | Met | `.github/workflows/ci.yml` on every push and PR |
| test_policy | Met | CONTRIBUTING.md: "A fix for a leak starts with a test that shows the leak" |
| tests_are_added | Met | Recent PRs add tests (for example #13) |
| tests_documented_added | Met | CONTRIBUTING.md and the PR template |
| warnings | Met | `ruff check .` in CI |
| warnings_fixed | Met | CI is green with ruff |
| warnings_strict | Met | ruff rule sets E, F, W, I, B, UP in `pyproject.toml` |

## Security

| Criterion | Answer | Evidence |
|---|---|---|
| know_secure_design | **Owner to confirm** | About the main developer's knowledge |
| know_common_errors | **Owner to confirm** | Same |
| crypto_published | Met | AES-256-GCM, TLS 1.2+ |
| crypto_call | Met | Uses the `cryptography` package and .NET `System.Security.Cryptography`; no own crypto |
| crypto_floss | Met | Both are FLOSS |
| crypto_keylength | Met | 256-bit keys (`src/phizero/crypto.py`) |
| crypto_working | Met | No MD5/SHA-1/DES/RC4 for security |
| crypto_weaknesses | Met | Same |
| crypto_pfs | N/A | PHIZero does not run a TLS server; it checks the deployer's hops |
| crypto_password_storage | N/A | No passwords stored |
| crypto_random | Met | Keys from `AESGCM.generate_key` / OS random |
| delivery_mitm | Met | GitHub over HTTPS; release files carry signed build provenance (`release.yml`) |
| delivery_unsigned | Met | No hashes fetched over HTTP; the CI model download is checked by SHA-256 |
| vulnerabilities_fixed_60_days | Met | No open vulnerabilities; Dependabot alerts and security updates on |
| vulnerabilities_critical_fixed | Met | Same |
| no_leaked_credentials | Met | gitleaks over full history: no leaks; secret scanning and push protection on |

## Analysis

| Criterion | Answer | Evidence |
|---|---|---|
| static_analysis | Met (once this PR merges) | CodeQL for Python and C# (`codeql.yml`), ruff |
| static_analysis_common_vulnerabilities | Met | CodeQL default query suite |
| static_analysis_fixed | Met | Fix CodeQL alerts before release |
| static_analysis_often | Met | On every PR and push to main, and weekly |
| dynamic_analysis | Unmet (suggested only) | No fuzzing yet |
| dynamic_analysis_unsafe | N/A | Python and C# are memory-safe |
| dynamic_analysis_enable_assertions | Met | Tests run with assertions |
| dynamic_analysis_fixed | N/A | - |
