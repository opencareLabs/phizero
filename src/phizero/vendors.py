"""Vendor settings check: known retention, training and logging traps.

Each rule is read from the vendor's own docs (dates are when they were read).
A setting left out of the policy is judged by the vendor's default.
This is a docs-based list, not a live API check: confirm in each console.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass

from .policy import Engine

_MISSING = object()


@dataclass(frozen=True)
class Rule:
    vendor: str
    setting: str
    default: object
    is_bad: Callable[[object], bool]
    severity: str  # fail | warn
    message: str
    source: str


RULES: list[Rule] = [
    Rule("google_stt", "data_logging", False, lambda v: v is True, "fail",
         "Speech-to-Text data logging is on: Google keeps audio to improve models, and logged data is not deleted with the project. Do not opt in under a BAA.",
         "https://docs.cloud.google.com/speech-to-text/docs/v1/data-logging (read 2026-12-14)"),
    Rule("azure_speech", "batch_output_storage", "microsoft", lambda v: v != "customer", "warn",
         "Batch transcription output is kept in Microsoft-managed storage. Use your own storage account (with customer-managed keys) or set timeToLive.",
         "https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/speech-service/speech-to-text/data-privacy-security (updated 2026-11-30)"),
    Rule("azure_speech", "custom_endpoint_logging", False, lambda v: v is True, "fail",
         "Custom Speech endpoint logging stores audio and transcripts. Turn it off, or keep it in your own storage.",
         "https://learn.microsoft.com/en-us/azure/ai-services/speech-service/speech-encryption-of-data-at-rest (read 2026-12-14)"),
    Rule("azure_speech", "enable_audio_logging", False, lambda v: v is True, "fail",
         "Speech SDK audio logging (SpeechConfig.EnableAudioLogging) keeps audio and transcripts in Speech service storage for 30 days, unless the resource uses bring-your-own-storage.",
         "https://learn.microsoft.com/en-us/azure/ai-services/speech-service/logging-audio-transcription (updated 2026-11-30, read 2026-12-15)"),
    Rule("elevenlabs", "enable_logging", True, lambda v: v is not False, "fail",
         "ElevenLabs keeps request text and audio unless enable_logging=false (Zero Retention Mode, Enterprise only).",
         "https://elevenlabs.io/docs/eleven-api/resources/zero-retention-mode (read 2026-12-14); pipecat#1675"),
    Rule("openai", "zero_data_retention", False, lambda v: v is not True, "warn",
         "OpenAI API keeps inputs and outputs up to 30 days for abuse monitoring unless your org has zero data retention.",
         "https://developers.openai.com/api/docs/guides/your-data (read 2026-12-14)"),
    Rule("deepgram", "mip_opt_out", False, lambda v: v is not True, "fail",
         "Deepgram's hosted API enrols you in the Model Improvement Program, which keeps audio, unless you opt out.",
         "https://github.com/orgs/deepgram/discussions/1292 (2025-06-18)"),
    Rule("*", "debug_log_retention_days", 0, lambda v: isinstance(v, (int, float)) and v > 0, "warn",
         "Vendor debug or support logs keep request data for this many days; make sure your BAA/DPA covers them.",
         "https://x.com/DnuLkjkjh/status/2052425381857374375 (2026-05-07, user report)"),
]


@dataclass
class Finding:
    engine: str
    vendor: str
    setting: str
    value: object
    severity: str
    message: str
    source: str

    def as_dict(self) -> dict:
        d = asdict(self)
        d["value"] = repr(self.value)
        return d


def check_engine(e: Engine) -> list[Finding]:
    out: list[Finding] = []
    # self_hosted: true marks a service you run yourself on your own closed network (no vendor).
    if e.phi_allowed and e.endpoint not in ("inproc", "local") and not e.settings.get("baa_or_dpa") \
            and e.settings.get("self_hosted") is not True:
        out.append(Finding(e.name, e.vendor or "?", "baa_or_dpa", e.settings.get("baa_or_dpa"), "fail",
                           "This remote engine is allowed PHI but no signed BAA (US) or DPA (EU/UK) is recorded. Set baa_or_dpa: true only after signing.",
                           "45 CFR 164.502(e); GDPR Art 28"))
    if not e.vendor:
        return out
    for r in RULES:
        if r.vendor not in (e.vendor, "*"):
            continue
        v = e.settings.get(r.setting, _MISSING)
        if v is _MISSING:
            if r.vendor == "*":
                continue
            v = r.default
        if r.is_bad(v):
            out.append(Finding(e.name, e.vendor, r.setting, v, r.severity, r.message, r.source))
    return out


def check_all(engines: list[Engine]) -> list[Finding]:
    return [f for e in engines for f in check_engine(e)]
