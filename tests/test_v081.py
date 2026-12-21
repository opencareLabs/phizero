"""v0.8.1: the keep-dates-and-places setting (expert determination) and the larger read-back set.

The spoken-email and SSN rules are shared cases in spec/cases/spoken-email-ssn.yaml (both packages run them).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from phizero import PHIGuard
from phizero.detect import Detector
from phizero.policy import Detection, Policy

from .conftest import make_policy

SPEC = Path(__file__).resolve().parents[1] / "spec"


@pytest.fixture(scope="module")
def keep_guard(detector):
    cfg = Detection(spacy_model=detector.cfg.spacy_model, keep_dates_places=True)
    return PHIGuard(make_policy(detection=cfg.model_dump()), detector=Detector(cfg, analyzer=detector.analyzer))


def test_keep_dates_places_is_off_by_default():
    assert Policy().detection.keep_dates_places is False


def test_safe_harbor_default_masks_dates_and_places(guard):
    out = guard.session("v081-sh").mask("I flew back from Chicago on the 21st of May.", previous_turn="")
    assert "Chicago" not in out and "21st of May" not in out


def test_keep_dates_places_keeps_them(keep_guard):
    text = "I flew back from Chicago on the 21st of May."
    assert keep_guard.session("v081-k1").mask(text, previous_turn="") == text


@pytest.mark.parametrize(("prev", "text", "gone"), [
    ("What is your date of birth?", "March 3rd, 1958.", "1958"),
    ("", "I was born on May 9, 1960.", "1960"),
    ("", "I live at 42 Larkspur Lane.", "Larkspur"),
    ("", "My name is Marisol Quentaro.", "Quentaro"),
    ("", "My mother is ninety-three years old.", "ninety-three"),
    ("", "My record number is MRN 448812.", "448812"),
])
def test_keep_dates_places_still_masks_the_rest(keep_guard, prev, text, gone):
    out = keep_guard.session("v081-k2").mask(text, previous_turn=prev)
    assert gone not in out, out


def test_keep_dates_places_from_a_policy_file(tmp_path):
    p = tmp_path / "policy.yaml"
    p.write_text(yaml.safe_dump({"version": 1, "detection": {"keep_dates_places": True}}), encoding="utf-8")
    from phizero import load_policy
    assert load_policy(p).detection.keep_dates_places is True
