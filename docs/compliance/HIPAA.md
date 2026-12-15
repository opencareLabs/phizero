# PHIZero and HIPAA

> **Not legal advice. Not a certification.** PHIZero supports some HIPAA
> safeguards in a voice or AI pipeline. It does not make any system HIPAA
> compliant by itself. The covered entity or business associate (here: "the
> clinic") stays responsible for its own risk analysis, policies, contracts and
> settings. Sources were read on 2026-12-15.

Rule text: [45 CFR Part 164 on eCFR](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164).
Security Rule overview: [HHS, Summary of the HIPAA Security Rule](https://www.hhs.gov/hipaa/for-professionals/security/laws-regulations/index.html).

How to read the tables: "Evidence" points at code and tests in this repository.
"Partly" means PHIZero gives the clinic a tool for the control, not the whole
control. "Not covered" means PHIZero does nothing for it.

## 1. Security Rule safeguards

### Administrative safeguards, [45 CFR 164.308](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.308)

| Rule section | What PHIZero does | Evidence | What stays the clinic's job |
|---|---|---|---|
| 164.308(a)(1)(ii)(A) risk analysis | **Partly.** `phizero check` lists every engine, whether it may get PHI, its TLS lock and known vendor traps (data logging, retention). The proof report shows what reached each hop. Both are inputs to a risk analysis. | `src/phizero/vendors.py`, `src/phizero/transit.py`, `src/phizero/report.py`; `tests/test_vendors_report_cli.py`, `tests/test_transit.py`; .NET `GuardTests.VendorTrapsAreFound` | Do and document the enterprise-wide risk analysis. PHIZero sees only the pipeline it guards. |
| 164.308(a)(1)(ii)(B) risk management | **Partly.** Masks PHI before the AI model, routes PHI sentences away from cloud TTS, blocks raw PHI to tools, scrubs logs and traces. | `src/phizero/guard.py`; `tests/test_llm_mask.py`, `tests/test_tts_routing.py`, `tests/test_logs_traces.py`; .NET `GuardTests` | Choose, fund and document the measures; keep them current. |
| 164.308(a)(1)(ii)(D) information system activity review | **Partly.** A counts-only event ledger (hop, action, labels, engine; never values) and a JSON/Markdown proof report per run. | `src/phizero/ledger.py`, `src/phizero/report.py`; `tests/test_report_shape.py`; .NET `GuardTests.LedgerJsonlMatchesPythonFields`, `ReportTests` | Collect, keep and review these records with the rest of the system's logs. |
| 164.308(a)(3)-(4) workforce security, information access management | **Partly, for tools only.** Each tool gets real values only for the labels the policy allows; raw PHI to any other tool is blocked. | `src/phizero/policy.py` (`tools:`), `src/phizero/guard.py`; `tests/test_transcripts_tools.py::test_tool_gets_only_allowed_labels`, `::test_tool_raw_phi_blocked`; .NET `GuardTests.ToolsGetOnlyAllowedLabels` | Decide which people and systems may see ePHI; grant and remove access. |
| 164.308(a)(5) security awareness and training | Not covered. | - | Train the workforce. |
| 164.308(a)(6) security incident procedures | **Partly.** A blocked hop raises `PHIBlocked` and is recorded as a `blocked` event, so a leak attempt is visible. Bugs in PHIZero itself go through [SECURITY.md](../../SECURITY.md). | `src/phizero/guard.py` (`PHIBlocked`); `tests/test_tts_routing.py::test_raw_phi_from_llm_is_caught`, `tests/test_livekit_adapter.py::test_final_check_blocks_and_asks_again` | Run incident response and breach assessment ([164.400-414](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-D)). |
| 164.308(a)(7) contingency plan | Not covered. Note: sealed transcripts cannot be read without the key. | - | Back up data and keys; plan for outages. |
| 164.308(a)(8) evaluation | **Partly.** The leak scan and the 41 shared test cases can be rerun after each change to show 0 of N known fake values reached a hop. | `src/phizero/leakscan.py`, `spec/cases/`; `tests/test_spec.py`, .NET `SpecCaseTests` | Evaluate the whole system on a schedule and after changes. |
| 164.308(b)(1) business associate contracts | **Partly.** A remote engine allowed PHI fails the check unless the policy records `baa_or_dpa: true`. PHIZero cannot see the contract. | `src/phizero/vendors.py` (`baa_or_dpa` rule); `tests/test_vendors_report_cli.py::test_vendor_traps` | Sign the BAA; set `baa_or_dpa: true` only after it is signed. See section 3. |

### Physical safeguards, [45 CFR 164.310](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.310)

| Rule section | What PHIZero does | Evidence | What stays the clinic's job |
|---|---|---|---|
| 164.310(a)-(c) facility access, workstation use and security | Not covered. | - | All of it. |
| 164.310(d)(2)(i) disposal | **Partly.** Transcripts older than `retention_days` are deleted by `purge()`. | `src/phizero/transcripts.py`; `tests/test_transcripts_tools.py::test_retention_purge` | Dispose of media, backups and other copies. |
| 164.310(d)(1) device and media controls (other) | Not covered. | - | Track and wipe devices and media. |

### Technical safeguards, [45 CFR 164.312](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.312)

| Rule section | What PHIZero does | Evidence | What stays the clinic's job |
|---|---|---|---|
| 164.312(a)(1) access control: unique user ID, emergency access, automatic logoff | Not covered. PHIZero has no users or log-in. | - | Identity, log-in and session control. |
| 164.312(a)(2)(iv) encryption and decryption (addressable) | **Partly.** Transcripts and the optional vault file are sealed with AES-256-GCM using the clinic's key from an environment variable. | `src/phizero/crypto.py`, `src/phizero/transcripts.py`, `src/phizero/vault.py`; `tests/test_transcripts_tools.py::test_transcript_masked_and_sealed`, `tests/test_llm_mask.py::test_vault_encrypted_at_rest`; .NET `GuardTests.VaultIsEncryptedAtRest` | Generate, store, rotate and back up keys; encrypt every other store. |
| 164.312(b) audit controls | **Partly.** Counts-only ledger and report for the guarded pipeline. It does not record who looked at data. | `src/phizero/ledger.py`; `tests/test_report_shape.py` | System-wide audit logs of access to ePHI. |
| 164.312(c) integrity | **Partly.** AES-GCM refuses a changed or wrong-key transcript. | `src/phizero/crypto.py`; `tests/test_transcripts_tools.py::test_transcript_needs_key` | Integrity of the EHR, scheduling and other systems. |
| 164.312(d) person or entity authentication | **Partly, for hops.** `require_mtls: true` demands client certificates on each hop. Not user log-in. | `src/phizero/transit.py`; `tests/test_transit.py::test_require_mtls` | Authenticate users and services. |
| 164.312(e)(1) transmission security, (e)(2)(ii) encryption | **Yes for the hops in the policy.** Refuses `http://`, `ws://` and plain RTP/SIP; `--probe` does a real TLS handshake and refuses below TLS 1.2 or an untrusted certificate. | `src/phizero/transit.py`; `tests/test_transit.py` (6 tests); .NET `GuardTests.TransitRefusesPlainHops`, `TransitProbeReadsTheRealTlsVersion` | Network security outside the listed hops; the vendor's own internal handling. |

### Organizational and documentation requirements, [45 CFR 164.314](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.314) and [164.316](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.316)

| Rule section | What PHIZero does | Evidence | What stays the clinic's job |
|---|---|---|---|
| 164.314(a) business associate contract terms | Not covered. PHIZero only records that a BAA exists (`baa_or_dpa`). | `src/phizero/vendors.py` | Contract content, including incident reporting by the vendor. |
| 164.316(a) policies and procedures | **Partly.** The policy YAML is a written, version-controlled record of which engines may get PHI, TTS routing, transit, retention and tool rights. Unknown keys are refused. | `examples/policy.yaml`, `src/phizero/policy.py`; .NET `GuardTests.PolicyRefusesUnknownKeysAndChecksConsistency` | Write and approve the organisation's policies. |
| 164.316(b) documentation, 6-year retention | **Partly.** Proof reports are files the clinic can keep. | `src/phizero/report.py` | Keep documentation for 6 years ([164.316(b)(2)(i)](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.316)). |

## 2. Privacy Rule: de-identification, [45 CFR 164.514(a)-(c)](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-E/section-164.514)

HIPAA allows two ways to de-identify: Safe Harbor (remove 18 identifier types
and have no actual knowledge that the rest can identify the person,
164.514(b)(2)) and Expert Determination (a qualified expert finds the risk
very small, 164.514(b)(1)). Guidance:
[HHS, Methods for De-identification of PHI](https://www.hhs.gov/hipaa/for-professionals/special-topics/de-identification/index.html).

**PHIZero masking is not HIPAA de-identification.** It swaps found values for
tokens (`[NAME_1]`) and keeps the real values in a vault so it can put them back
for the tools and the voice. It does not remove every Safe Harbor identifier,
and nobody has done an Expert Determination. Treat masked text as PHI.

The tokens are counters, not derived from the value. That matches the
re-identification code rule in 164.514(c), but only matters once the data is
otherwise de-identified, which PHIZero does not claim.

### Safe Harbor identifiers, 164.514(b)(2)(i)(A)-(R)

| Identifier | PHIZero label | Status | Evidence |
|---|---|---|---|
| (A) Names | `NAME` (spaCy or BERT NER, plus sound-alike match to known names) | Partly: v0.3 study missed 10-15 of 140 garbled first-mention name words without a watch list | `src/phizero/detect.py`, `src/phizero/fuzzy.py`; `tests/test_garbled_names.py`, `tests/test_v03.py` |
| (B) Geographic units smaller than a state, ZIP | `ADDRESS` (street pattern), `LOCATION` (NER) | Partly: no ZIP code rule | `spec/rules.yaml` (`ADDRESS`); `tests/test_v03.py::test_address_answer_masked_whole_when_split` |
| (C) Dates (except year) and ages over 89 | `DOB`, `DATE` | Partly: dates yes; ages over 89 not covered | `spec/rules.yaml` (`DOB`), `src/phizero/detect.py` (`DATE_TIME`) |
| (D) Telephone numbers | `PHONE` | Yes, written and spoken | `tests/test_llm_mask.py`, `spec/cases/` |
| (E) Fax numbers | `PHONE` | Partly: found as phone numbers, no fax label | `src/phizero/detect.py` |
| (F) Email addresses | `EMAIL` | Yes | `src/phizero/detect.py` |
| (G) Social Security numbers | `SSN` | Yes | `src/phizero/detect.py` (`US_SSN`) |
| (H) Medical record numbers | `MRN` | Yes, including spoken digits after "your record number?" | `tests/test_llm_mask.py::test_previous_turn_context_catches_spoken_record_number` |
| (I) Health plan beneficiary numbers | `MEMBER_ID` | Yes | `spec/rules.yaml` (`MEMBER_ID`) |
| (J) Account numbers | `CARD`, `IBAN`, `ID_NUMBER` | Partly: card and IBAN; other account numbers only as long digit runs | `src/phizero/detect.py` |
| (K) Certificate and licence numbers | `ID_NUMBER` | Partly: US medical licence and passport (Python only) | `src/phizero/detect.py` (`MEDICAL_LICENSE`, `US_PASSPORT`) |
| (L) Vehicle identifiers, licence plates | - | Not covered | - |
| (M) Device identifiers and serial numbers | `ID_NUMBER` | Partly: only as long digit runs | `spec/rules.yaml` (`ID_NUMBER`) |
| (N) URLs | `URL` | Yes | `src/phizero/detect.py` |
| (O) IP addresses | `IP` | Yes | `src/phizero/detect.py` |
| (P) Biometric identifiers, including voice prints | - | Not covered: STT and TTS hear real audio; the voice can identify a person | README "What it does not do" |
| (Q) Full-face photos | - | Not covered: text only | - |
| (R) Any other unique number, characteristic or code | `ID_NUMBER` | Partly | `spec/rules.yaml` |

"Yes" means a finder exists and is tested on fake data. It is not a promise
that every value is found: the leak scan proves 0 of the values you know, not
of values nobody knew about.

## 3. The BAA question for STT, TTS and LLM vendors

HHS says a cloud service that creates, receives, maintains or transmits ePHI
for a covered entity is a business associate and needs a BAA, even if it only
holds encrypted data without the key. Only a transmission-only "conduit" is
exempt, and a service that keeps only properly de-identified data is not a
business associate
([HHS, Guidance on HIPAA and Cloud Computing](https://www.hhs.gov/hipaa/for-professionals/special-topics/health-information-technology/cloud-computing/index.html), Q1-Q3 and Q11).

| Hop | What the vendor gets with PHIZero on | BAA needed? (clinic decides with counsel) |
|---|---|---|
| STT | Raw audio of the caller | **Yes**, unless the engine is local. `phizero check` fails a remote STT engine with PHI rights and no `baa_or_dpa: true` (`src/phizero/policy.py`, `src/phizero/vendors.py`). |
| LLM | Masked text; no found values, but the conversation and any missed value | **Plan on yes.** Masked text is not de-identified (section 2), so the vendor still receives PHI. PHIZero lowers what it receives. |
| TTS (cloud) | Only sentences with no found PHI; PHI sentences go to a local engine or are spoken neutrally | **Plan on yes** if any PHI could reach it; a clean-only cloud TTS lowers exposure but PHIZero cannot prove an unknown value was caught. |
| Tools | Real values only for allowed labels | Depends on who runs the tool. |
| Logs, traces | Scrubbed text | Yes if a third party stores them and anything can be missed. |

The vendor check also flags settings that keep data even under a BAA (Google
STT data logging, ElevenLabs `enable_logging`, OpenAI 30-day retention, Deepgram
model improvement, Azure Speech audio logging); see `src/phizero/vendors.py`
for each rule and its source link.

## 4. Status of the proposed Security Rule update (checked 2026-12-15)

* HHS OCR published a Notice of Proposed Rulemaking, "HIPAA Security Rule To
  Strengthen the Cybersecurity of Electronic Protected Health Information",
  RIN 0945-AA22, in the Federal Register on 6 January 2025
  ([Federal Register 2024-30983](https://www.federalregister.gov/documents/2025/01/06/2024-30983/hipaa-security-rule-to-strengthen-the-cybersecurity-of-electronic-protected-health-information)).
* HHS's NPRM page says the current Security Rule stays in effect during the
  rulemaking ([HHS NPRM page](https://www.hhs.gov/hipaa/for-professionals/security/hipaa-security-rule-nprm/index.html)).
* A Federal Register API search for RIN 0945-AA22 on 2026-12-15 returned only
  the proposed rule and an older agenda entry. **No final rule has been
  published** ([search](https://www.federalregister.gov/api/v1/documents.json?conditions[term]=0945-AA22&order=newest)).
* Law-firm notes on OCR's 2026 regulatory agenda report the planned final
  action moved from May 2026 to July 2027
  ([Alston & Bird, July 2026](https://www.alston.com/en/insights/publications/2026/07/hhs-delays-hipaa-security-rule-2027)).
  The reginfo.gov agenda page did not render for our fetch, so this date comes
  from a secondary source.

If finalised as proposed, the update would make encryption and multi-factor
authentication required, add asset inventories and network maps, and revise
BAAs (per the NPRM summary). PHIZero's transit and at-rest encryption would map
to the encryption parts; MFA, inventories and network maps stay with the
clinic.
