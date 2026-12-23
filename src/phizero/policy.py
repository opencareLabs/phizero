"""Policy file (YAML) -> validated settings.

One file says which engines may see PHI, how each hop must be locked, and
what may leave. Unknown keys are refused so a typo cannot switch a guard off.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# observability: error and LLM-trace services (Sentry, Langfuse, LangSmith). memory: agent memory or vector stores.
Kind = Literal["stt", "tts", "llm", "tool", "log", "trace", "storage", "observability", "memory", "other"]

# The local engine the examples and docs use for sentences that carry PHI (phizero.kokoro).
# "local-piper" still works: name it in engines and in local_tts.
DEFAULT_LOCAL_TTS = "local-kokoro"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MTLS(_Strict):
    cert: str
    key: str


class Engine(_Strict):
    """One service a hop talks to."""

    name: str
    kind: Kind
    # May this engine receive real PHI? True only for local engines or vendors
    # under a signed BAA / DPA with retention off.
    phi_allowed: bool = False
    # "inproc" for an engine running inside this process, else a URL.
    endpoint: str = "inproc"
    # Vendor id for the settings check (google_stt, azure_speech, elevenlabs, ...).
    vendor: str | None = None
    # Vendor-side settings as configured (data_logging, enable_logging, ...).
    settings: dict[str, object] = Field(default_factory=dict)
    ca_file: str | None = None
    mtls: MTLS | None = None


class Detection(_Strict):
    language: str = "en"
    spacy_model: str = "en_core_web_lg"
    min_score: float = 0.35
    # Words that are never PHI in this deployment (clinic name, agent name).
    allow_words: list[str] = Field(default_factory=list)
    # v0.8.1: keep dates and places (labels DATE and LOCATION) as they are, for a clinic whose de-identification
    # rests on HIPAA expert determination instead of Safe Harbor. Off by default: Safe Harbor masks them.
    # Dates of birth, street addresses, ages over 89 and every other kind are still masked.
    keep_dates_places: bool = False


class Vault(_Strict):
    # memory: tokens live only for the session. encrypted_file: saved with AES-256-GCM.
    mode: Literal["memory", "encrypted_file"] = "memory"
    path: str | None = None
    key_env: str = "PHIZERO_VAULT_KEY"


class Transit(_Strict):
    min_tls: Literal["1.2", "1.3"] = "1.2"
    require_mtls: bool = False


class Transcripts(_Strict):
    encrypt: bool = True
    key_env: str = "PHIZERO_TRANSCRIPT_KEY"
    retention_days: int = 30
    dir: str = "transcripts"

    @field_validator("retention_days")
    @classmethod
    def _positive(cls, v: int) -> int:
        if v < 1:
            raise ValueError("retention_days must be at least 1")
        return v


class Tool(_Strict):
    # PHI labels this tool may receive as real values. Everything else stays a token.
    allow_phi: list[str] = Field(default_factory=list)
    # v0.8 (N7): arguments that name a record (patient_id, mrn). Each must be a token issued in this call,
    # or a value a tool returned in this call; raw text the model typed (from a prompt injection, say) is blocked.
    id_args: list[str] = Field(default_factory=list)


class ReadBack(_Strict):
    """v0.8 (N1): the read-back gate. Off by default. A value of one of `labels` that came from a tool
    result or Session.remember() (the record), and that the caller did not say in this call, is not
    spoken until the app calls Session.set_verified(). After that only its last `partial_chars`
    letters or digits are spoken ("ending in 4 2"), or none with partial_after_verified: false.
    Times, dates of visits and clinician names are not on the list, so they pass. ZIP is part of ADDRESS."""

    enabled: bool = False
    labels: list[str] = Field(default_factory=lambda: ["DOB", "ADDRESS", "MRN", "MEMBER_ID"])
    partial_after_verified: bool = True
    partial_chars: int = 2

    @field_validator("partial_chars")
    @classmethod
    def _small(cls, v: int) -> int:
        if not 1 <= v <= 4:
            raise ValueError("partial_chars must be 1 to 4")
        return v


class Memory(_Strict):
    """v0.8 (N3): what Session.for_memory() keeps before an agent-memory or vector-store write.
    Labels here are written as real values (e.g. NAME, so the caller is known next call); every other
    find is a token that stops resolving when the session ends. SECRET is never kept."""

    allow_labels: list[str] = Field(default_factory=list)

    @field_validator("allow_labels")
    @classmethod
    def _no_secret(cls, v: list[str]) -> list[str]:
        if "SECRET" in v:
            raise ValueError("memory.allow_labels may not list SECRET")
        return v


class Export(_Strict):
    # String values that may leave besides numbers, booleans and IDs.
    allowed_enums: list[str] = Field(default_factory=list)
    id_pattern: str = r"^[A-Za-z0-9_.:\-]{1,64}$"


class Policy(_Strict):
    version: Literal[1] = 1
    detection: Detection = Field(default_factory=Detection)
    vault: Vault = Field(default_factory=Vault)
    engines: list[Engine] = Field(default_factory=list)
    # What to do when text with PHI is headed for a TTS engine not allowed PHI.
    tts_on_phi: Literal["route_local", "block"] = "route_local"
    # Unset + route_local: DEFAULT_LOCAL_TTS when the policy lists that engine.
    local_tts: str | None = None
    transit: Transit = Field(default_factory=Transit)
    transcripts: Transcripts = Field(default_factory=Transcripts)
    tools: dict[str, Tool] = Field(default_factory=dict)
    export: Export = Field(default_factory=Export)
    read_back: ReadBack = Field(default_factory=ReadBack)
    memory: Memory = Field(default_factory=Memory)

    @model_validator(mode="after")
    def _default_local_tts(self) -> Policy:
        if self.tts_on_phi == "route_local" and not self.local_tts and any(e.name == DEFAULT_LOCAL_TTS for e in self.engines):
            self.local_tts = DEFAULT_LOCAL_TTS
        return self

    @field_validator("engines")
    @classmethod
    def _unique(cls, v: list[Engine]) -> list[Engine]:
        names = [e.name for e in v]
        dup = {n for n in names if names.count(n) > 1}
        if dup:
            raise ValueError(f"engine names must be unique: {sorted(dup)}")
        return v

    def engine(self, name: str) -> Engine:
        for e in self.engines:
            if e.name == name:
                return e
        raise KeyError(f"engine {name!r} is not in the policy")

    def check_consistency(self) -> list[str]:
        """Rules that span sections. Returns problems as plain sentences."""
        problems = []
        if self.tts_on_phi == "route_local":
            if not self.local_tts:
                problems.append(f"tts_on_phi is route_local but local_tts is not set (the default local engine is {DEFAULT_LOCAL_TTS!r})")
            else:
                try:
                    e = self.engine(self.local_tts)
                    if e.kind != "tts" or not e.phi_allowed:
                        problems.append(f"local_tts {self.local_tts!r} must be a tts engine with phi_allowed: true")
                except KeyError:
                    problems.append(f"local_tts {self.local_tts!r} is not in engines")
        for e in self.engines:
            if e.kind == "stt" and not e.phi_allowed:
                problems.append(
                    f"stt engine {e.name!r} hears raw audio, so it must have phi_allowed: true (local or BAA/DPA vendor)"
                )
        return problems


def load_policy(path: str | Path) -> Policy:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return Policy.model_validate(data)
