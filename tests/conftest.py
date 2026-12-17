import os

import pytest

from phizero import PHIGuard, Policy
from phizero.detect import Detector
from phizero.policy import Detection

BASE = {
    "engines": [
        {"name": "local-whisper", "kind": "stt", "phi_allowed": True},
        {"name": "cloud-llm", "kind": "llm", "endpoint": "https://llm.example.com/v1", "vendor": "openai",
         "settings": {"zero_data_retention": True}},
        {"name": "cloud-tts", "kind": "tts", "endpoint": "wss://tts.example.com/v1", "vendor": "elevenlabs",
         "settings": {"enable_logging": False}},
        {"name": "local-kokoro", "kind": "tts", "phi_allowed": True},
    ],
    "tts_on_phi": "route_local",
    "local_tts": "local-kokoro",
    "tools": {"book_appointment": {"allow_phi": ["NAME", "DOB"]}, "send_sms": {"allow_phi": []}},
    "export": {"allowed_enums": ["pass", "fail"]},
}


def make_policy(**over) -> Policy:
    d = {**BASE, **over}
    return Policy.model_validate(d)


@pytest.fixture(scope="session")
def detector():
    # CI uses the smaller en_core_web_md (PHIZERO_TEST_SPACY_MODEL); the default is en_core_web_lg
    return Detector(Detection(spacy_model=os.environ.get("PHIZERO_TEST_SPACY_MODEL", "en_core_web_lg")))


@pytest.fixture
def policy():
    return make_policy()


@pytest.fixture
def guard(policy, detector):
    return PHIGuard(policy, detector=detector)
