"""v0.7: `not_if_before` / `not_if_after` on a rule, and everyday-word employer names (spec/rules.yaml)."""

from __future__ import annotations

from phizero.detect import _recognizers


def _rule(entity: str):
    return next(r for r in _recognizers() if r.supported_entities == [entity])


def test_age_of_a_thing_is_ruled_out_by_the_words_around_it():
    age = _rule("PHZ_AGE_OVER_89")
    text = "The building is 100 years old."
    a = text.index("100")
    assert age.ruled_out(text, a, a + 3)
    text = "We live in a 100-year-old house."
    a = text.index("100")
    assert age.ruled_out(text, a, a + 3)


def test_age_of_a_person_is_not_ruled_out():
    age = _rule("PHZ_AGE_OVER_89")
    for text, value in [("My mother is 93 years old.", "93"), ("Ninety-three years old.", "Ninety-three"),
                        ("The patient at the care home is 97 years old.", "97"),
                        ("He's a 94-year-old retired teacher.", "94")]:
        a = text.index(value)
        assert not age.ruled_out(text, a, a + len(value)), text


def test_thing_word_must_be_the_subject_not_inside_another_word():
    age = _rule("PHZ_AGE_OVER_89")
    text = "My house-proud aunt is 96 years old."
    a = text.index("96")
    assert not age.ruled_out(text, a, a + 2)


def test_rules_without_the_fields_rule_nothing_out():
    plate = _rule("PHZ_PLATE")
    assert not plate.ruled_out("The building is KJ51 ZRW", 16, 24)


def test_everyday_employer_name_masks_only_the_name():
    rule = _rule("PHZ_EMPLOYER_NAME")
    found = rule.analyze("i work at home depot on mondays", ["PHZ_EMPLOYER_NAME"])
    assert [("i work at home depot on mondays"[r.start:r.end]) for r in found] == ["home depot"]
    assert rule.analyze("I work at the local bank.", ["PHZ_EMPLOYER_NAME"]) == []
    assert rule.analyze("I drive for home depot.", ["PHZ_EMPLOYER_NAME"]) == []
