import pytest

from phizero import PHIGuard, Policy
from phizero.detect import Detector

BASE = {
    "engines": [
        {"name": "local-whisper", "kind": "stt", "phi_allowed": True},
        {"name": "cloud-llm", "kind": "llm", "endpoint": "https://llm.example.com/v1", "vendor": "openai",
         "settings": {"zero_data_retention": True}},
        {"name": "cloud-tts", "kind": "tts", "endpoint": "wss://tts.example.com/v1", "vendor": "elevenlabs",
         "settings": {"enable_logging": False}},
        {"name": "local-piper", "kind": "tts", "phi_allowed": True},
    ],
    "tts_on_phi": "route_local",
    "local_tts": "local-piper",
    "tools": {"book_appointment": {"allow_phi": ["NAME", "DOB"]}, "send_sms": {"allow_phi": []}},
    "export": {"allowed_enums": ["pass", "fail"]},
}


def make_policy(**over) -> Policy:
    d = {**BASE, **over}
    return Policy.model_validate(d)


@pytest.fixture(scope="session")
def detector():
    return Detector()


@pytest.fixture
def policy():
    return make_policy()


@pytest.fixture
def guard(policy, detector):
    return PHIGuard(policy, detector=detector)
