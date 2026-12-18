"""v0.6: ages over 89, employers, vehicle plates (the shared cases are in spec/cases/details.yaml)."""

import pytest

from phizero.detect import VALIDATORS, not_everyday, plate_like


@pytest.mark.parametrize(("value", "ok"), [
    ("Quillon Freight", True), ("quillon freight", True), ("Home Depot", True), ("kwillon frate", True),
    ("home", False), ("kids", False), ("myself", False), ("the school", False), ("9", False), ("", False),
])
def test_not_everyday(value, ok):
    assert not_everyday(value) is ok


@pytest.mark.parametrize(("value", "ok"), [
    ("KJ51 ZRW", True), ("kj51 zrw", True), ("K J five one, Z R W", True), ("7ABC123", True), ("8-XYZ-42", True),
    ("seven A B C one two three", True),
    ("are", False), ("3", False), ("complete", False), ("ABCDEF", False), ("123456", False),
    ("A1 B2 C3 D4 E5 F6 G7", False),  # 14 letters and digits: longer than any plate
])
def test_plate_like(value, ok):
    assert plate_like(value) is ok


def test_old_validators_still_ignore_spaces_and_dashes():
    assert VALIDATORS["nhs_mod11"]("485 777 3457") and VALIDATORS["nhs_mod11"]("721-004-9835")
    assert not VALIDATORS["nhs_mod11"]("485 777 3458")
    assert VALIDATORS["dea_luhn"]("BQ3141594")


@pytest.mark.parametrize(("text", "label", "value"), [
    ("My mother is ninety-three years old.", "AGE", "ninety-three"),
    ("I work at Quillon Freight as a forklift driver.", "EMPLOYER", "Quillon Freight"),
    ("My car plate is KJ51 ZRW, I parked outside.", "PLATE", "KJ51 ZRW"),
])
def test_only_the_value_is_masked_not_the_cue_words(detector, text, label, value):
    spans = [s for s in detector.find(text) if s.label == label]
    assert [text[s.start:s.end] for s in spans] == [value]
