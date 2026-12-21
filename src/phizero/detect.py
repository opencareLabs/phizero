"""Find PHI in one turn of text.

Presidio does the base work. PHIZero adds what voice and chat transcripts need:

* record numbers, member IDs, street addresses and dates of birth;
* spoken digit strings ("four four seven, two nine one");
* the previous speaker's turn as context: when the agent asked "your date of
  birth?", the answer is a DOB even if it does not look like one
  (presidio#2315).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
from presidio_analyzer.nlp_engine import NlpEngineProvider

from . import fuzzy
from .policy import Detection
from .rules import RULES, regex

_NOT_NAME = fuzzy.STOP
# A word at the edge of a found name with one of these parts of speech is not part of the name
# ("Booked Marisol Quentaro" -> "Marisol Quentaro"), when it is also an everyday word.
_EDGE_POS = {"VERB", "AUX", "ADP", "DET", "PRON", "CCONJ", "SCONJ", "PART", "ADV", "INTJ", "PUNCT", "NUM"}
_CODE_FILE = regex(RULES["code_file"])
_TRACE_LINE = regex(RULES["trace_line"])
# A digit run inside an identifier made of letter-led parts ("intake-p2-t0-1765723499999").
_SLUG = regex(RULES["slug"])

_NUMW = r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)"

SPOKEN_DIGITS = regex(RULES["spoken_digits"])

# What the previous turn asked for -> the label of the answer.
ASK = [(regex(a["regex"]), a["label"]) for a in RULES["ask"]]

# Presidio entity -> PHIZero label. Anything not listed is ignored.
PRESIDIO_MAP = {
    "PERSON": "NAME",
    "PHONE_NUMBER": "PHONE",
    "EMAIL_ADDRESS": "EMAIL",
    "LOCATION": "LOCATION",
    "DATE_TIME": "DATE",
    "US_SSN": "SSN",
    "UK_NHS": "ID_NUMBER",
    "CREDIT_CARD": "CARD",
    "IBAN_CODE": "IBAN",
    "IP_ADDRESS": "IP",
    "URL": "URL",
    "MEDICAL_LICENSE": "ID_NUMBER",
    "US_PASSPORT": "ID_NUMBER",
    **{r["entity"]: r["label"] for r in RULES["recognizers"]},
}

# When two finds overlap, the higher one wins.
PRIORITY: dict[str, int] = RULES["priority"]

_SPECIFIC_DATE = regex(RULES["specific_date"])
_FILLER = regex(RULES["filler"])
_KEYPAD = regex(RULES["keypad"])


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    label: str
    score: float


def nhs_mod11(digits: str) -> bool:
    """The NHS number check: weights 10..1 over the 10 digits, total divisible by 11 (as Presidio)."""
    return len(digits) == 10 and sum(int(c) * w for c, w in zip(digits, range(10, 0, -1), strict=True)) % 11 == 0


def dea_luhn(value: str) -> bool:
    """Presidio's DEA certificate check over the digits after the two letters."""
    d = [int(c) for c in value[2:] if c.isdigit()]
    if len(d) < 2:
        return False
    check = d.pop()
    return (2 * sum(d[-1::-2]) + sum(d[-2::-2]) - check) % 10 == 0


_WORDS = re.compile(r"[a-z]+")
_PLATE_NUMBER_WORDS = {"zero", "oh", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
                       "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
                       "nineteen", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"}


def not_everyday(value: str) -> bool:
    """An employer: has a letter, and a capitalised word or a word that is not everyday English
    ("Quillon Freight", "quillon freight"), not "home", "kids" or "myself"."""
    if not re.search(r"[A-Za-z]", value):
        return False
    words = value.split()
    return any(w[0].isupper() for w in words) or any(
        w not in fuzzy.COMMON and w not in _NOT_NAME for w in _WORDS.findall(value.lower()))


def plate_like(value: str) -> bool:
    """A plate: at least one letter and one digit (a number word counts as a digit), 2 to 12 of them."""
    letters = digits = 0
    for tok in re.split(r"[\s,\-]+", value.lower().strip()):
        if tok in _PLATE_NUMBER_WORDS:
            digits += 1
        else:
            letters += sum(c.isalpha() for c in tok)
            digits += sum(c.isdigit() for c in tok)
    return letters >= 1 and digits >= 1 and 2 <= letters + digits <= 12


def _no_gaps(check):
    return lambda value: check(re.sub(r"[-\s]", "", value))


# A rule's `validate` names one of these. Each gets the found value (the `group` when the pattern has one).
VALIDATORS = {"nhs_mod11": _no_gaps(nhs_mod11), "dea_luhn": _no_gaps(dea_luhn),
              "not_everyday": not_everyday, "plate_like": plate_like}


class _RuleRecognizer(PatternRecognizer):
    def __init__(self, rule: dict):
        super().__init__(supported_entity=rule["entity"],
                         patterns=[Pattern(p["name"], p["regex"], p["score"]) for p in rule["patterns"]],
                         context=rule["context"] or None)
        self._check = VALIDATORS[rule["validate"]] if rule.get("validate") else None
        # v0.7: words around the value that make it something else ("The building is [100] years old").
        self._not_before = regex(rule["not_if_before"]) if rule.get("not_if_before") else None
        self._not_after = regex(rule["not_if_after"]) if rule.get("not_if_after") else None
        # Patterns with `group`: only that group is the value ("I work at [Quillon Freight]").
        self._groups = [(re.compile(p["regex"], re.I), p["group"]) for p in rule["patterns"] if p.get("group")]

    def _value_span(self, text: str, start: int, end: int) -> tuple[int, int]:
        for rx, g in self._groups:
            m = rx.match(text, start)  # not fullmatch: a pattern may look past its end ("93" then " years old")
            if m and m.end() == end and m.start(g) >= 0:
                return m.span(g)
        return start, end

    def validate_result(self, pattern_text: str) -> bool | None:
        if self._check is None:
            return None
        a, b = self._value_span(pattern_text, 0, len(pattern_text))
        return self._check(pattern_text[a:b])

    def analyze(self, text, entities, nlp_artifacts=None, regex_flags=None):
        results = super().analyze(text, entities, nlp_artifacts, regex_flags)
        if self._groups:
            for r in results:
                r.start, r.end = self._value_span(text, r.start, r.end)
        if self._not_before or self._not_after:
            results = [r for r in results if not self.ruled_out(text, r.start, r.end)]
        return results

    def ruled_out(self, text: str, start: int, end: int) -> bool:
        """The text before the value ends with `not_if_before`, or the text after it starts with `not_if_after`."""
        return bool((self._not_before and self._not_before.search(text[:start]))
                    or (self._not_after and self._not_after.match(text[end:])))


def _recognizers() -> list[PatternRecognizer]:
    """The pattern finders in spec/rules.yaml (Presidio compiles them case-insensitive)."""
    return [_RuleRecognizer(r) for r in RULES["recognizers"]]


@lru_cache(maxsize=4)
def _analyzer(language: str, model: str) -> AnalyzerEngine:
    # Presidio warns once per recognizer for languages we did not load; that is expected.
    logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)
    provider = NlpEngineProvider(nlp_configuration={
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": language, "model_name": model}],
    })
    engine = AnalyzerEngine(nlp_engine=provider.create_engine(), supported_languages=[language])
    for r in _recognizers():
        r.supported_language = language
        engine.registry.add_recognizer(r)
    return engine


def expected_label(previous_turn: str | None) -> str | None:
    """Label the answer will carry, judged from what the other speaker just asked.

    A question that asks for more than one item ("your full name, date of birth and record
    number") gives no single label: the answer may hold any of them.
    """
    if not previous_turn:
        return None
    # Look at the last question only: "Thanks. And your phone number?"
    tail = previous_turn.strip()[-160:]
    expected = None
    for rx, label in ASK:
        if rx.search(tail):
            if expected is not None and expected != label:
                return None
            expected = label
    return expected


def _digits(s: str) -> int:
    words = re.findall(rf"\b{_NUMW}\b|\d", s, re.I)
    doubles = len(re.findall(r"\b(?:double)\b", s, re.I)) + 2 * len(re.findall(r"\btriple\b", s, re.I))
    return len(words) + doubles


# v0.8.1: the labels detection.keep_dates_places leaves in the text (expert determination, not Safe Harbor).
KEPT_BY_EXPERT_DETERMINATION = frozenset({"DATE", "LOCATION"})


class Detector:
    """Finds PHI spans. One instance can serve many sessions."""

    def __init__(self, detection: Detection | None = None, analyzer: AnalyzerEngine | None = None):
        self.cfg = detection or Detection()
        self.analyzer = analyzer or _analyzer(self.cfg.language, self.cfg.spacy_model)

    def find(self, text: str, previous_turn: str | None = None) -> list[Span]:
        if not text.strip():
            return []
        expected = expected_label(previous_turn)
        context = re.findall(r"[a-z]+", previous_turn.lower()) if previous_turn else None
        art = self.analyzer.nlp_engine.process_text(text, self.cfg.language)
        results = self.analyzer.analyze(
            text=text, language=self.cfg.language, context=context, nlp_artifacts=art,
            allow_list=self.cfg.allow_words or None, score_threshold=self.cfg.min_score,
        )
        spans: list[Span] = []
        for r in results:
            label = PRESIDIO_MAP.get(r.entity_type)
            if label is None:
                continue
            if label == "NAME":
                r.start, r.end = _trim_name_edges(art.tokens, r.start, r.end)
                if r.end <= r.start:
                    continue
            elif label == "URL" and _CODE_FILE.fullmatch(text[r.start:r.end].strip()):
                continue  # "lk_agent.py" in a log line is a source file, not a web address
            elif label == "ID_NUMBER" and _TRACE_LINE.search(text, 0, r.start):
                continue  # 'File "x.py", line 1026' in a traceback
            elif (r.entity_type in ("PHZ_SPOKEN_NUMBER", "PHONE_NUMBER", "PHZ_MEMBER_ID")
                  or (r.entity_type == "PHZ_MRN" and r.score < 0.5)) \
                    and expected is None and _in_slug(text, r.start, r.end):
                continue  # a log/call id such as "intake-p2-t0-1765723499999"; known values are still masked
            piece = text[r.start:r.end]
            if label == "DATE":
                if expected == "DOB":
                    label = "DOB"
                elif not _SPECIFIC_DATE.search(piece):
                    continue  # "last week", "tomorrow": not PHI, and the LLM needs it
            if label == "ID_NUMBER" and r.entity_type == "PHZ_SPOKEN_NUMBER":
                if expected in ("MRN", "PHONE", "MEMBER_ID", "DOB", "CARD", "EXPIRY", "SECRET"):
                    label = expected
                elif _digits(piece) in (10, 11, 12):
                    label = "PHONE"
            if label == "MRN" and r.entity_type == "PHZ_MRN" and r.score < 0.5 and expected not in (None, "MRN"):
                label = expected if expected in ("PHONE", "MEMBER_ID") else label
            if expected == "ADDRESS" and label in ("LOCATION", "ID_NUMBER"):
                label = "ADDRESS"
            spans.append(Span(r.start, r.end, label, r.score))
        spans += self._whole_answer(text, expected, spans)
        spans = _grow_names(text, spans)
        spans = [s for s in spans if not (s.label == "NAME" and medicine_slot(text, s.start))]
        if self.cfg.keep_dates_places:
            spans = [s for s in spans if s.label not in KEPT_BY_EXPERT_DETERMINATION]
        return _merge([t for t in (_trim(text, s) for s in spans) if t])

    @staticmethod
    def _whole_answer(text: str, expected: str | None, spans: list[Span]) -> list[Span]:
        """The agent asked for one item and the reply is short: the reply is that item.
        v0.8: also a card expiry or a secret (PIN, password, code) asked for by name."""
        if expected not in ("NAME", "ADDRESS", "DOB", "EXPIRY", "SECRET") or _KEYPAD.search(text):
            return []  # keypad entries are masked by the keypad rule (guard.keypad_spans), tags and all kept
        m = _FILLER.match(text)
        start = m.end() if m else 0
        # The answer runs up to the first find of another kind ("Il- Adouvernuy one two three four").
        others = [s.start for s in spans if s.label != expected and s.end > start]
        stop = min(others) if others and min(others) > start else len(text)
        body = text[start:stop].rstrip(" .!?,;:-")
        limit = 5 if expected == "NAME" else 6 if expected in ("EXPIRY", "SECRET") else 12
        if not body or len(body.split()) > limit:
            return []
        end = start + len(body)
        found = [s for s in spans if s.label == expected and s.end > start and s.start < end]
        if found and expected == "NAME":
            return []  # found (a part of it); _grow_names finishes a partial name
        if found:
            # A part of the address or date was found: mask from the start of the answer to the
            # end of what was found. Whisper splits "Larkspur" into "Larks pur", and the
            # left-over "21 Larks" is still the address; words after it ("I moved last week") stay.
            return [Span(start, max(s.end for s in found), expected, 0.5)]
        return [Span(start, end, expected, 0.5)]


_NOT_NAME_BEFORE = regex(RULES["not_name_before"])


def medicine_slot(text: str, start: int) -> bool:
    """The word at start follows "a refill of my ..." and the like: a medicine, not a name."""
    return bool(_NOT_NAME_BEFORE.search(text, 0, start))


_NAMEWORD = re.compile(r"[A-Za-z]+(?:-\s?[A-Za-z]+)*-?")  # "Il-Sabot" and "Il- Adouvernuy" are one word


def _grow_names(text: str, spans: list[Span]) -> list[Span]:
    """Part of a name was found ("Il-Sabot, [Duvernoy]"): grow it over the capitalised words
    right next to it that are not everyday English, so a garbled piece is not left behind."""
    words = [(m.start(), m.end()) for m in _NAMEWORD.finditer(text)]

    def namey(x: int, y: int) -> bool:
        w = re.sub(r"[^a-z]", "", text[x:y].lower())
        return text[x].isupper() and w not in fuzzy.COMMON and w not in _NOT_NAME and not fuzzy.drug_like(w)

    out = []
    for s in spans:
        if s.label not in ("NAME", "ADDRESS"):  # an address grows over a garbled town ("Daytun")
            out.append(s)
            continue
        a, b = s.start, s.end
        for x, y in words:  # the found part sits inside a hyphen word: take the whole word
            if x < a < y or x < b < y:
                a, b = min(a, x), max(b, y)
        for x, y in reversed([w for w in words if w[1] <= a]):
            if not re.fullmatch(r"[\s,\-]{0,3}", text[y:a]) or not namey(x, y):
                break
            a = x
        for x, y in [w for w in words if w[0] >= b]:
            if not re.fullmatch(r"[\s,\-]{0,3}", text[b:x]) or not namey(x, y):
                break
            b = y
        out.append(Span(a, b, s.label, s.score))
    return out


def _trim_name_edges(tokens, a: int, b: int) -> tuple[int, int]:
    """Drop everyday non-name words the name finder took in at either edge of a name.
    A word goes only when spaCy tags it as a verb, preposition etc. AND it is an everyday
    word, so "Rose Quentaro" keeps "Rose" (tagged PROPN)."""
    inside = [t for t in tokens if t.idx >= a and t.idx + len(t.text) <= b]

    def drop(t) -> bool:
        w = t.text.lower()
        return (t.pos_ in _EDGE_POS and (w in fuzzy.COMMON or w in _NOT_NAME or not w.isalpha())) or fuzzy.drug_like(w)

    while inside and drop(inside[0]):
        inside.pop(0)
    while inside and drop(inside[-1]):
        inside.pop()
    if not inside:
        return a, a
    return max(a, inside[0].idx), min(b, inside[-1].idx + len(inside[-1].text))


def _in_slug(text: str, a: int, b: int) -> bool:
    """The digits sit inside one identifier of 3+ letter-led parts joined by - or _."""
    while b > a and text[b - 1] in " ,.;:-\t\n":
        b -= 1
    for m in _SLUG.finditer(text):
        if m.start() <= a and b <= m.end() and len(re.findall(r"[-_]", m.group(0))) >= 2:
            return True
    return False


def _trim(text: str, s: Span) -> Span | None:
    """Drop separators a regex swallowed at either end ("1958." -> "1958")."""
    a, b = s.start, s.end
    while a < b and text[a] in " ,.;:-\t\n":
        a += 1
    while b > a and text[b - 1] in " ,.;:-\t\n":
        b -= 1
    return Span(a, b, s.label, s.score) if b > a else None


def _merge(spans: list[Span]) -> list[Span]:
    spans = sorted(spans, key=lambda s: (s.start, -(s.end - s.start)))
    out: list[Span] = []
    for s in spans:
        if out and s.start < out[-1].end:
            p = out[-1]
            win = p if (PRIORITY.get(p.label, 0), p.end - p.start) >= (PRIORITY.get(s.label, 0), s.end - s.start) else s
            out[-1] = Span(p.start, max(p.end, s.end), win.label, max(p.score, s.score))
        else:
            out.append(s)
    return out
