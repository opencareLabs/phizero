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

_NOT_NAME = fuzzy.STOP
# A word at the edge of a found name with one of these parts of speech is not part of the name
# ("Booked Marisol Quentaro" -> "Marisol Quentaro"), when it is also an everyday word.
_EDGE_POS = {"VERB", "AUX", "ADP", "DET", "PRON", "CCONJ", "SCONJ", "PART", "ADV", "INTJ", "PUNCT", "NUM"}
_CODE_FILE = re.compile(r"[\w./\\-]*\w\.(?:py|pyi|js|mjs|ts|tsx|go|rs|java|kt|rb|php|cs|cpp|c|h|json|ya?ml|toml|log|txt|md)", re.I)
_TRACE_LINE = re.compile(r"""File\s+\\?["'][^"']+\\?["'],\s+line\s*$""")
# A digit run inside an identifier made of letter-led parts ("intake-p2-t0-1765723499999").
_SLUG = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+")

_NUMW = r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)"
_TENS = r"(?:ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand)"
_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_STREET = r"(?:street|st|avenue|ave|road|rd|lane|ln|drive|dr|boulevard|blvd|way|court|ct|place|pl|terrace|close|crescent|parkway|highway|square)"

SPOKEN_DIGITS = re.compile(rf"(?:(?:\b{_NUMW}\b|\b(?:double|triple)\s+{_NUMW}\b|\d)[\s,.\-]*){{4,}}", re.I)

# What the previous turn asked for -> the label of the answer.
ASK = [
    (re.compile(r"date of birth|birth ?date|birthday|\bdob\b|when were you born", re.I), "DOB"),
    (re.compile(r"record number|\bmrn\b|chart number|patient (?:id|number)", re.I), "MRN"),
    (re.compile(r"member (?:id|number)|insurance (?:id|number)|policy number|subscriber", re.I), "MEMBER_ID"),
    (re.compile(r"phone|number to (?:call|reach)|call you back|callback|mobile|cell", re.I), "PHONE"),
    (re.compile(r"address|where do you live|postcode|zip code", re.I), "ADDRESS"),
    (re.compile(r"e-?mail", re.I), "EMAIL"),
    (re.compile(r"who am i speaking|your (?:full )?name|spell your (?:last |first )?name", re.I), "NAME"),
]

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
    "PHZ_MRN": "MRN",
    "PHZ_MEMBER_ID": "MEMBER_ID",
    "PHZ_ADDRESS": "ADDRESS",
    "PHZ_DOB": "DOB",
    "PHZ_SPOKEN_NUMBER": "ID_NUMBER",
}

# When two finds overlap, the higher one wins.
PRIORITY = {"DOB": 9, "MRN": 9, "MEMBER_ID": 9, "PHONE": 8, "SSN": 8, "ADDRESS": 7, "EMAIL": 7,
            "NAME": 6, "CARD": 6, "IBAN": 6, "ID_NUMBER": 5, "DATE": 4, "LOCATION": 3, "IP": 3, "URL": 2}

_SPECIFIC_DATE = re.compile(rf"\d{{4}}|\d{{1,2}}[/.-]\d{{1,2}}|{_MONTH}\s+\w+|\w+\s+(?:of\s+)?{_MONTH}\b|nineteen|two thousand", re.I)
_FILLER = re.compile(r"^(?:(?:hi|hello|hey|yes|yeah|yep|sure|ok(?:ay)?|um+|uh+|so|well|it'?s|it is|that'?s|my \w+(?: \w+)? is|this is|i'?m|i am)[\s,.:]*)+", re.I)


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    label: str
    score: float


def _recognizers() -> list[PatternRecognizer]:
    return [
        PatternRecognizer(
            supported_entity="PHZ_MRN",
            patterns=[Pattern("mrn_tagged", r"\b(?:mrn|mr#|chart)[\s:#-]*[a-z0-9][a-z0-9-]{4,14}\b", 0.9),
                      Pattern("mrn_digits", r"\b\d{6,10}\b", 0.3)],
            context=["mrn", "medical", "record", "chart", "patient", "hospital"],
        ),
        PatternRecognizer(
            supported_entity="PHZ_MEMBER_ID",
            patterns=[Pattern("member_id", r"\b[a-z]{2,4}[- ]?\d{6,12}\b", 0.45)],
            context=["member", "insurance", "policy", "subscriber", "plan", "payer"],
        ),
        PatternRecognizer(
            supported_entity="PHZ_ADDRESS",
            patterns=[Pattern("street", rf"\b(?:\d{{1,6}}|(?:{_TENS}|{_NUMW})(?:[\s-]+(?:{_TENS}|{_NUMW})){{0,4}})\s+(?:[a-z']+\s+){{1,3}}{_STREET}\b\.?", 0.75)],
        ),
        PatternRecognizer(
            supported_entity="PHZ_DOB",
            patterns=[Pattern("numeric_date", r"\b(?:\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})|\d{4}-\d{2}-\d{2})\b", 0.5),
                      Pattern("spoken_date", rf"\b{_MONTH}\s+[a-z0-9]+(?:st|nd|rd|th)?,?\s+(?:\d{{4}}|nineteen(?:[\s-]+[a-z]+){{1,2}}|two thousand(?:\s+and)?(?:[\s-]+[a-z]+){{0,2}})\b", 0.6),
                      Pattern("day_month_year", rf"\b[a-z0-9]+(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH},?\s+(?:\d{{4}}|nineteen(?:[\s-]+[a-z]+){{1,2}}|two thousand(?:\s+and)?(?:[\s-]+[a-z]+){{0,2}})\b", 0.6)],
            context=["born", "birth", "dob", "birthday"],
        ),
        PatternRecognizer(
            supported_entity="PHZ_SPOKEN_NUMBER",
            patterns=[Pattern("spoken_digits", SPOKEN_DIGITS.pattern, 0.5)],
        ),
    ]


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
    """Label the answer will carry, judged from what the other speaker just asked."""
    if not previous_turn:
        return None
    # Look at the last question only: "Thanks. And your phone number?"
    tail = previous_turn.strip()[-160:]
    for rx, label in ASK:
        if rx.search(tail):
            return label
    return None


def _digits(s: str) -> int:
    words = re.findall(rf"\b{_NUMW}\b|\d", s, re.I)
    doubles = len(re.findall(r"\b(?:double)\b", s, re.I)) + 2 * len(re.findall(r"\btriple\b", s, re.I))
    return len(words) + doubles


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
                if expected in ("MRN", "PHONE", "MEMBER_ID", "DOB"):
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
        return _merge([t for t in (_trim(text, s) for s in spans) if t])

    @staticmethod
    def _whole_answer(text: str, expected: str | None, spans: list[Span]) -> list[Span]:
        """The agent asked for one item and the reply is short: the reply is that item."""
        if expected not in ("NAME", "ADDRESS", "DOB"):
            return []
        m = _FILLER.match(text)
        start = m.end() if m else 0
        # The answer runs up to the first find of another kind ("Il- Adouvernuy one two three four").
        others = [s.start for s in spans if s.label != expected and s.end > start]
        stop = min(others) if others and min(others) > start else len(text)
        body = text[start:stop].rstrip(" .!?,;:-")
        limit = 5 if expected == "NAME" else 12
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


_NAMEWORD = re.compile(r"[A-Za-z]+(?:-\s?[A-Za-z]+)*-?")  # "Il-Sabot" and "Il- Adouvernuy" are one word


def _grow_names(text: str, spans: list[Span]) -> list[Span]:
    """Part of a name was found ("Il-Sabot, [Duvernoy]"): grow it over the capitalised words
    right next to it that are not everyday English, so a garbled piece is not left behind."""
    words = [(m.start(), m.end()) for m in _NAMEWORD.finditer(text)]

    def namey(x: int, y: int) -> bool:
        w = re.sub(r"[^a-z]", "", text[x:y].lower())
        return text[x].isupper() and w not in fuzzy.COMMON and w not in _NOT_NAME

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
        return t.pos_ in _EDGE_POS and (w in fuzzy.COMMON or w in _NOT_NAME or not w.isalpha())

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
