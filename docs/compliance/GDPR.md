# PHIZero and the GDPR

> **Not legal advice. Not a certification.** PHIZero supports some GDPR
> measures in a voice or AI pipeline. It does not make any processing GDPR
> compliant by itself. The controller (here: "the clinic") and its processors
> stay responsible. Sources were read on 2026-12-15.

Rule text: [Regulation (EU) 2016/679 (GDPR) on EUR-Lex](https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng).
The UK GDPR uses the same article numbers for the articles below.

Health data is a special category under Art. 9(1). A clinic needs an Art. 6
lawful basis and an Art. 9(2) condition (for example 9(2)(h), provision of
health care). PHIZero has no part in that choice.

## Pseudonymisation is not anonymisation (Art. 4(5), Recital 26)

* Art. 4(5) defines pseudonymisation: data can no longer be tied to a person
  without extra information that is kept apart and protected.
* Recital 26: pseudonymised data is still personal data. Only data that is
  anonymous, taking into account all means reasonably likely to be used, falls
  outside the GDPR.
* The EDPB's [Guidelines 01/2025 on pseudonymisation](https://www.edpb.europa.eu/public-consultations/guidelines-012025-on-pseudonymisation_en)
  explain the same point and how pseudonymisation supports Art. 25 and 32.

**PHIZero masking is pseudonymisation at best, never anonymisation.** The vault
holds the real values so they can be put back; the conversation around the
tokens can still identify a person; the detector can miss values. Masked text
sent to an AI model is still personal health data, and the model vendor is a
processor (or a controller, depending on its terms).

## Mapping

| Article | What PHIZero does | Evidence | What stays the clinic's job |
|---|---|---|---|
| Art. 5(1)(c) data minimisation | **Partly.** The AI model gets tokens instead of found values; each tool gets only the labels it is allowed; eval exports allow only numbers, booleans, enums and IDs. | `src/phizero/guard.py`, `src/phizero/export.py`; `tests/test_llm_mask.py::test_no_phi_reaches_llm`, `tests/test_transcripts_tools.py::test_tool_gets_only_allowed_labels`, `tests/test_export_evals.py` | Decide what data the service needs at all. |
| Art. 5(1)(e) storage limitation | **Partly.** Transcripts are deleted after `retention_days`. | `src/phizero/transcripts.py`; `tests/test_transcripts_tools.py::test_retention_purge` | Retention for every other store, vendor and backup. |
| Art. 5(1)(f) integrity and confidentiality | **Partly.** TLS 1.2+ on each hop, AES-256-GCM transcripts, scrubbed logs and traces. | `src/phizero/transit.py`, `src/phizero/crypto.py`, `src/phizero/logs.py`; `tests/test_transit.py`, `tests/test_logs_traces.py` | Security of the whole system. |
| Art. 5(2) accountability | **Partly.** The proof report shows, per run, which hops got PHI and that 0 of N known fake values leaked; the policy file records each choice. | `src/phizero/report.py`, `examples/policy.yaml`; `tests/test_report_shape.py` | Records of processing (Art. 30), DPO, documentation. |
| Art. 9 special categories | Not covered. PHIZero does not choose a legal basis. | - | Lawful basis and Art. 9(2) condition. |
| Art. 25 data protection by design and by default | **Partly.** Defaults lean safe: unknown policy keys are refused, a remote STT engine needs PHI rights, LiveKit Cloud recording is refused by default, a PHI sentence never goes to a cloud TTS not allowed PHI. | `src/phizero/policy.py`; `tests/test_tts_routing.py::test_policy_refuses_stt_without_phi_allowed`, `tests/test_livekit_adapter.py::test_cloud_recording_refused_or_warned`, `tests/test_tts_routing.py::test_route_local` | Design the service; PHIZero is one measure inside it. |
| Art. 28 processors | **Partly.** A remote engine allowed personal health data fails `phizero check` unless `baa_or_dpa: true` is recorded; vendor traps (retention, logging, model training) are flagged. | `src/phizero/vendors.py`; `tests/test_vendors_report_cli.py::test_vendor_traps` | Sign the Art. 28(3) DPA with every processor; check sub-processors. PHIZero cannot see contracts. |
| Art. 32 security of processing | **Partly.** Art. 32(1)(a) names pseudonymisation and encryption; PHIZero does both for the guarded pipeline. Art. 32(1)(d) testing: the leak scan and 41 shared test cases can be rerun. | `src/phizero/guard.py`, `src/phizero/crypto.py`, `src/phizero/leakscan.py`, `spec/cases/`; `tests/test_spec.py`, .NET `SpecCaseTests` | Risk-based choice of measures, access control, resilience, backups. |
| Art. 33-34 breach notice | **Partly.** A blocked hop is recorded. Art. 34(3)(a): notice to people may not be needed if data was encrypted and the key was safe; sealed transcripts help there. | `src/phizero/ledger.py`, `src/phizero/transcripts.py` | Detect, assess and report breaches within 72 hours (Art. 33). |
| Art. 35 DPIA | **Partly.** `phizero check` output and the proof report are evidence for a DPIA (what data goes where, which measures). | `src/phizero/cli.py`, `src/phizero/report.py`; `tests/test_vendors_report_cli.py::test_check_cli`, `::test_report_cli` | Run the DPIA: large-scale health data processing usually needs one (Art. 35(3)(b)). |
| Art. 44-49 transfers outside the EU/EEA | **Partly.** The policy records each engine's endpoint, and local engines keep data in place. PHIZero does not know a vendor's region or transfer terms. | `examples/policy.yaml` (`endpoint`), `src/phizero/policy.py` | Choose EU regions, adequacy decisions or SCCs, and transfer risk checks. |
| Art. 15-22 data subject rights | Not covered. Sealed transcripts can be read with the key for an access request. | `src/phizero/transcripts.py` (`read`) | Answer access, erasure and other requests. |

## Sources

* [GDPR, Regulation (EU) 2016/679, EUR-Lex](https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng): Art. 4(5), 5, 9, 25, 28, 30, 32-35, 44-49, Recital 26.
* [EDPB Guidelines 01/2025 on pseudonymisation](https://www.edpb.europa.eu/public-consultations/guidelines-012025-on-pseudonymisation_en).
* [EDPB Guidelines 4/2019 on Article 25 data protection by design and by default](https://www.edpb.europa.eu/documents/guideline/guidelines-42019-on-article-25-data-protection-by-design-and-by-default_en).
