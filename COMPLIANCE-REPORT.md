# Compliance v1 report (2026-12-15)

PR: [#14](https://github.com/opencareLabs/phizero/pull/14), branch `compliance-v1`
from `origin/main` at `8353536`. Cost: $0. Fake data only. Not merged.

PHIZero supports the controls below. It is not certified, it does not make any
system compliant by itself, and none of this is legal advice.

## What was added

### Part A: health-law fit docs (`docs/compliance/`)

| File | What it holds |
|---|---|
| [HIPAA.md](docs/compliance/HIPAA.md) | Security Rule 164.308, 310, 312, 314, 316 mapped to code and tests; the 18 Safe Harbor identifiers with PHIZero's coverage (7 yes, 8 partly, 3 not covered); why masking is not HIPAA de-identification; the BAA question per hop (STT, LLM, TTS, tools, logs); status of the proposed Security Rule update |
| [GDPR.md](docs/compliance/GDPR.md) | Art. 5, 9, 15-22, 25, 28, 32, 33-35, 44-49; Art. 4(5) and Recital 26 (masking is pseudonymisation at best, never anonymisation) |
| [EU-AI-ACT-EHDS.md](docs/compliance/EU-AI-ACT-EHDS.md) | AI Act dates after the Digital Omnibus (Reg. 2026/1744); Art. 2(12) open-source scope; Art. 10, 12-15, 26-27, 50 help/no-help table; EHDS dates and fit |
| [SHARED-RESPONSIBILITY.md](docs/compliance/SHARED-RESPONSIBILITY.md) | One table: PHIZero covers vs deployer must, with evidence |
| [OPENSSF-BEST-PRACTICES.md](docs/compliance/OPENSSF-BEST-PRACTICES.md) | Prepared "passing" answers; registration waits on Sham |
| README "Compliance" section | Links to the five pages, the disclaimer, a supply-chain summary, Scorecard badge |

Checks on the docs: every backticked file and `tests/...::test_name` in the
five pages exists (script check: 0 problems); every .NET test name exists; no
"HIPAA compliant", "GDPR compliant" or "certified" claim (only negations).

### Part B: supply chain

| Item | File | State |
|---|---|---|
| OpenSSF Scorecard, SARIF to code scanning, badge | `.github/workflows/scorecard.yml`, README | Added. Runs on `main` (push, weekly, branch-protection change) only, so its **first run is after merge**; the badge shows no score until then. |
| CodeQL, Python and C# | `.github/workflows/codeql.yml` | Passed on the PR, 0 results for both languages |
| CycloneDX SBOMs (Python, .NET) as artifacts | `.github/workflows/supply-chain.yml`, `tools/sbom.sh` | Passed; artifact `sbom-cyclonedx` holds `phizero-python-0.3.0.cdx.json` (115 components, CycloneDX 1.6), `phizero-dotnet-0.1.0.cdx.json` (36 components, CycloneDX 1.7), `python-licenses.json` |
| Release SBOMs and provenance | `.github/workflows/release.yml` | Added, not run. On a `v*` tag push: builds sdist, wheel and `.nupkg` files, runs `tools/sbom.sh`, signs build provenance with `actions/attest-build-provenance` for packages and SBOMs, and attaches them to a **draft** GitHub Release. No PyPI or NuGet publish. Verify with `gh attestation verify <file> --repo opencareLabs/phizero`. The existing `v0.3.0` tag does not trigger it. |
| Licence gate | `tools/license_check.py`, `tests/test_license_check.py` (4 tests) | Passed in CI: **150 packages: 150 allow, 0 review, 0 deny**. Local Windows run: 151 packages, 0 deny. |
| Actions pinned to SHAs, least privilege | all 6 workflows | Done. Top level `contents: read` (Scorecard: `read-all` as its template requires); write scopes only on the jobs that need them. Dependabot (`github-actions`) will keep the SHAs current. |
| Dependency review on PRs | `.github/workflows/dependency-review.yml` | Passed on the PR |

Licence gate rules: fails on GPL, AGPL, SSPL, EUPL, BUSL, Commons Clause and
non-commercial licences; passes permissive licences and weak copyleft (LGPL,
MPL), since PHIZero only depends on those packages; an "A OR B" choice passes if
one side passes; an unknown licence fails until a person reviews it. Reviewed
by hand (in `REVIEWED` in the script):

| Package | Why it passes |
|---|---|
| `livekit-local-inference` | Optional `[livekit]` extra. Code Apache-2.0; bundled model files under the LiveKit model licence. Not shipped or changed by PHIZero. |
| `Microsoft.CognitiveServices.Speech` | Optional `PHIZero.Azure` package. Microsoft Speech SDK licence (proprietary, redistributable), not copyleft. |
| `Microsoft.ML.OnnxRuntime`, `.Managed` | MIT (licence file in the package; SBOM shows no SPDX ID) |

Weak-copyleft dependencies seen: `num2words` (LGPL), `certifi` (MPL-2.0),
`tqdm` (MPL-2.0 AND MIT).

### Repo settings (set with `gh api`, read back)

| Setting | Before | After |
|---|---|---|
| Secret scanning | disabled | **enabled** |
| Secret scanning push protection | disabled | **enabled** |
| Dependabot alerts (vulnerability alerts) | disabled (404) | **enabled** (204) |
| Dependabot security updates | disabled | **enabled** (`{"enabled":true,"paused":false}`) |
| Private vulnerability reporting | enabled | enabled (unchanged) |

No setting was refused.

## CI results (read live on PR #14)

Read with `gh api .../commits/b50a419/check-runs` on 2026-12-15 (PR head `b50a419`). All 9 check runs: **success**.

| Workflow | Job | Result | Run |
|---|---|---|---|
| CI (push and pull_request) | test (ruff + pytest) | success, twice | [push](https://github.com/opencareLabs/phizero/actions/runs/49604724675/job/152757384742), [PR](https://github.com/opencareLabs/phizero/actions/runs/49604804440/job/152757670070) |
| CI (push and pull_request) | dotnet (build, xUnit, pack) | success, twice | [push](https://github.com/opencareLabs/phizero/actions/runs/49604724675/job/152757384206), [PR](https://github.com/opencareLabs/phizero/actions/runs/49604804440/job/152757671002) |
| CodeQL | Analyze (python) | success, 0 results | [run](https://github.com/opencareLabs/phizero/actions/runs/49604804638/job/152757670468) |
| CodeQL | Analyze (csharp) | success, 0 results | [run](https://github.com/opencareLabs/phizero/actions/runs/49604804638/job/152757671055) |
| CodeQL | code scanning check | success; 0 open alerts on `refs/pull/14/merge` | [check](https://github.com/opencareLabs/phizero/runs/152758091832) |
| Supply chain | sbom-and-licences | success; 150 allow, 0 review, 0 deny | [run](https://github.com/opencareLabs/phizero/actions/runs/49604804628/job/152757670378) |
| Dependency review | dependency-review | success | [run](https://github.com/opencareLabs/phizero/actions/runs/49604804632/job/152757671124) |
| OpenSSF Scorecard | - | not run on PRs (main only) | - |
| Release | - | not run (tags only) | - |

## Local checks

| Check | Result |
|---|---|
| `pytest -q` | 125 passed (121 before, plus 4 licence-gate tests) |
| `ruff check .` | All checks passed |
| `dotnet test dotnet/PHIZero.slnx -c Release` | 78 passed, 0 failed |
| actionlint (Docker, no network) | New workflows clean; 3 info-level SC2086 notes in the old NER download step of `ci.yml`, left as they were |
| shellcheck `tools/sbom.sh` | clean |
| gitleaks v8.30.0 (Docker, `--network none`, `--log-opts=--all`) | 43 commits scanned, no leaks found |
| Doc links | eCFR, Federal Register, EDPB, Commission, bestpractices.dev, Alston: HTTP 200. hhs.gov pages return 403 to a plain script but were read in full with a web fetch. EUR-Lex returns 202 (bot check) to scripts; the ELI links are the official ones. |
| Fake data only | No new data files; tests use made-up package names |

## Sources

HIPAA
* [45 CFR Part 164, eCFR](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164), sections [164.308](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.308), [164.310](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.310), [164.312](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.312), [164.314](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.314), [164.316](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.316), [164.514](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-E/section-164.514), [Subpart D breach notice](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-D)
* [HHS, Summary of the HIPAA Security Rule](https://www.hhs.gov/hipaa/for-professionals/security/laws-regulations/index.html)
* [HHS, De-identification guidance](https://www.hhs.gov/hipaa/for-professionals/special-topics/de-identification/index.html)
* [HHS, Guidance on HIPAA and Cloud Computing](https://www.hhs.gov/hipaa/for-professionals/special-topics/health-information-technology/cloud-computing/index.html)
* [HHS, 2025 Security Rule NPRM page](https://www.hhs.gov/hipaa/for-professionals/security/hipaa-security-rule-nprm/index.html)
* [Federal Register 2024-30983, the NPRM (6 Jan 2025)](https://www.federalregister.gov/documents/2025/01/06/2024-30983/hipaa-security-rule-to-strengthen-the-cybersecurity-of-electronic-protected-health-information)
* [Federal Register API search, RIN 0945-AA22](https://www.federalregister.gov/api/v1/documents.json?conditions[term]=0945-AA22&order=newest)
* [Alston & Bird, OCR delays final Security Rule to July 2027 (July 2026)](https://www.alston.com/en/insights/publications/2026/07/hhs-delays-hipaa-security-rule-2027) (secondary)

GDPR
* [Regulation (EU) 2016/679, EUR-Lex](https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng)
* [EDPB Guidelines 01/2025 on pseudonymisation](https://www.edpb.europa.eu/public-consultations/guidelines-012025-on-pseudonymisation_en)
* [EDPB Guidelines 4/2019 on Article 25](https://www.edpb.europa.eu/documents/guideline/guidelines-42019-on-article-25-data-protection-by-design-and-by-default_en)

EU AI Act and EHDS
* [Regulation (EU) 2024/1689 (AI Act), EUR-Lex](https://eur-lex.europa.eu/eli/reg/2024/1689/oj/eng)
* [Regulation (EU) 2026/1744 (Digital Omnibus on AI), EUR-Lex](https://eur-lex.europa.eu/eli/reg/2026/1744/oj/eng)
* [European Commission, AI Omnibus enters into force (27 Jul 2026)](https://digital-strategy.ec.europa.eu/en/news/ai-omnibus-enters-force)
* [Regulation (EU) 2025/327 (EHDS), EUR-Lex](https://eur-lex.europa.eu/eli/reg/2025/327/oj/eng)
* [European Commission, EHDS Regulation and timeline](https://health.ec.europa.eu/ehealth-digital-health-and-care/european-health-data-space-regulation-ehds_en)

Supply chain
* [ossf/scorecard-action](https://github.com/ossf/scorecard-action) (v2.6.0, `23f22cd`)
* [github/codeql-action](https://github.com/github/codeql-action) (v4.39.7, `536ab0c`)
* [actions/dependency-review-action](https://github.com/actions/dependency-review-action) (v5.0.1, `bbc44d1`)
* [actions/attest-build-provenance](https://github.com/actions/attest-build-provenance) (v4.2.2, `4d10147`; a wrapper over `actions/attest`)
* [CycloneDX Python (cyclonedx-bom 9.0.2)](https://github.com/CycloneDX/cyclonedx-python), [CycloneDX .NET (6.3.2)](https://github.com/CycloneDX/cyclonedx-dotnet), [pip-licenses 6.0.2](https://github.com/raimon49/pip-licenses)
* [OpenSSF Best Practices criteria](https://www.bestpractices.dev/en/criteria/0)

## What the research found on the proposed HIPAA Security Rule update

* NPRM RIN 0945-AA22 published 6 Jan 2025.
* As of 2026-12-15 the Federal Register has **no final rule** for RIN 0945-AA22
  (API search returns only the NPRM and a 2023 agenda entry).
* HHS says the current Security Rule stays in effect during rulemaking.
* OCR's 2026 agenda, as reported by Alston & Bird and others, moved planned
  final action from May 2026 to July 2027. The reginfo.gov page did not render
  for the fetch, so that date is from a secondary source.

## What could not be done, and why

| Item | Why |
|---|---|
| Scorecard result and badge score | The workflow runs on `main` only; it will run on the merge push. |
| Release workflow run | Tag-triggered by design; no tag was pushed. |
| bestpractices.dev registration | Needs Sham's GitHub sign-in. Answers are ready in `OPENSSF-BEST-PRACTICES.md`; two "Owner to confirm" rows are about the developer's own security knowledge. |
| Full EUR-Lex text fetch | EUR-Lex served a bot check to every fetch tool. Article references use the official ELI links, the Commission pages and the Omnibus text as mirrored by [artificialintelligenceact.eu](https://artificialintelligenceact.eu/ai-act-explorer/digital-omnibus/) (secondary). |

## Needs Sham

1. Register at [bestpractices.dev](https://www.bestpractices.dev/en/projects/new) with his GitHub sign-in and paste the prepared answers.
2. Optional, not done (not in scope): branch protection or a ruleset on `main`.
   There is none today (`GET .../branches/main/protection` returns 404).
   Scorecard's Branch-Protection and Code-Review checks will score low until one
   exists.
3. Scorecard's Pinned-Dependencies check will also flag `pip install` without
   hashes and the Dockerfiles in `demo/` (no image digests). Not changed here.

Not checked: the release workflow end to end (needs a tag); Scorecard's score.
