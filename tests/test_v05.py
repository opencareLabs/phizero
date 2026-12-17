"""v0.5: spelled/split values, the streamed TTS cut, and the ported ID checks (fake values only)."""

from __future__ import annotations

import re

from phizero.detect import _recognizers, dea_luhn, nhs_mod11
from phizero.guard import sentence_cut
from phizero.leakscan import Secret, scan_text
from phizero.spelled import letter_runs, matches


def test_nhs_check_digit():
    assert nhs_mod11("4857773457")
    assert not nhs_mod11("4857773450")
    assert not nhs_mod11("485777345")


def test_dea_check_digit():
    assert dea_luhn("BQ3141594")
    assert not dea_luhn("BQ3141595")


def test_rule_recognizer_drops_a_failed_check():
    nhs = next(r for r in _recognizers() if r.supported_entities == ["PHZ_UK_NHS"])
    assert [r.score for r in nhs.analyze("NHS 485 777 3457", ["PHZ_UK_NHS"])] == [1.0]
    assert nhs.analyze("NHS 485 777 3450", ["PHZ_UK_NHS"]) == []


def test_letter_runs_and_nato():
    assert [r[2] for r in letter_runs("It is Q-U-E-N, then Mike Alpha Romeo.")] == ["quen", "mar"]
    assert letter_runs("I need some B12 now") == []  # "I" and "B" stand alone: no run of 2+


def test_matches_keeps_only_the_shortest_chain():
    runs = letter_runs("Room B C. Then M-A-R. Then I-S-O-L.")
    found = matches(runs, lambda acc: "hit" if "marisol" in acc else None)
    assert [(i, j) for i, j, _ in found] == [(1, 2)]


def test_leak_scan_reads_spelled_reversed_and_split():
    secrets = [Secret("Marisol", "NAME"), Secret("5553016613", "PHONE")]
    assert scan_text("M. A. R. I. S. O. L.", secrets) == [0]
    assert scan_text("Mike Alpha Romeo India Sierra Oscar Lima", secrets) == [0]
    assert scan_text("losiram", secrets) == [0]
    assert scan_text("It is 555. Then 301. Then 6613.", secrets) == [1]
    assert scan_text("3166103555", secrets) == [1]
    assert scan_text("I am in room B, ward C, bed 4.", secrets) == []


def test_sentence_cut_holds_spelled_pieces():
    assert sentence_cut("Your name is M. A. ") == 0
    assert sentence_cut("It starts with 555. ") == 0
    assert sentence_cut("I will call [PHO") == 0
    full = "Your name is M. A. R. I. S. O. L. Is that right? "
    assert sentence_cut(full) == len(full)
    assert sentence_cut("Thanks. See you.") == len("Thanks. ")


def test_old_splitter_would_send_single_letters():
    """The v0.4 adapters cut at every sentence end: each spelled letter went out on its own."""
    old = re.compile(r"[.!?](?:\s|$)")
    pieces = old.split("Your name is M. A. R. I. S. O. L. Is that right?")
    assert len(pieces) > 7
    assert all(scan_text(p, [Secret("Marisol", "NAME")]) == [] for p in pieces)
