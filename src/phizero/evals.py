"""Fake patients and call scripts for tests and demos. Every name and number is invented."""

from __future__ import annotations

import random
from dataclasses import dataclass

from .leakscan import Secret

_FIRST = ["Marisol", "Tobias", "Ilsabet", "Oduya", "Perrin", "Zofia", "Caelan", "Nadira", "Ewan", "Liesl"]
_LAST = ["Quentaro", "Vantorrel", "Okafremi", "Lindqvar", "Brannoch", "Szelmani", "Duvernoy", "Haldraker", "Moravec", "Thistlewood"]
_STREETS = ["Larkspur Lane", "Quillon Road", "Fennimore Street", "Ashgrove Avenue", "Copperleaf Drive"]
_TOWNS = ["Dayton", "Harrowgate", "Millbrook", "Easton", "Kingsford"]
_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
_ORD = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh", "twelfth"]
_W = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_TENS = {2: "twenty", 3: "thirty", 4: "forty", 5: "fifty", 6: "sixty", 7: "seventy", 8: "eighty", 9: "ninety"}


def _spoken_digits(d: str, group: int = 3) -> str:
    parts = [d[i:i + group] for i in range(0, len(d), group)]
    return ", ".join(" ".join(_W[int(c)] for c in p) for p in parts)


def _spoken_year(y: int) -> str:
    hi, lo = divmod(y, 100)
    head = "nineteen" if hi == 19 else "two thousand"
    if hi == 20:
        return head + ("" if lo == 0 else " " + _two(lo))
    return head + " " + _two(lo)


def _two(n: int) -> str:
    if n < 10:
        return "oh " + _W[n]
    teens = ["ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
    if n < 20:
        return teens[n - 10]
    t, u = divmod(n, 10)
    return _TENS[t] + ("" if u == 0 else " " + _W[u])


@dataclass
class FakePatient:
    first: str
    last: str
    dob_year: int
    dob_month: int
    dob_day: int
    mrn: str
    phone: str
    street_no: int
    street: str
    town: str
    member_id: str

    @property
    def name(self) -> str:
        return f"{self.first} {self.last}"

    @property
    def dob_spoken(self) -> str:
        return f"{_MONTHS[self.dob_month - 1]} {_ORD[self.dob_day - 1]}, {_spoken_year(self.dob_year)}"

    @property
    def address(self) -> str:
        return f"{self.street_no} {self.street}, {self.town}"

    def secrets(self) -> list[Secret]:
        """Values a leak scan must never find outside the boundary."""
        return [Secret(self.first, "NAME"), Secret(self.last, "NAME"), Secret(self.mrn, "MRN"),
                Secret(self.phone, "PHONE"), Secret(self.street.split()[0], "ADDRESS"),
                Secret(self.member_id, "MEMBER_ID")]

    def script(self, kind: str) -> list[tuple[str, str]]:
        """(agent says, caller answers) turns. Answers carry PHI the way callers say it."""
        if kind == "booking":
            return [
                ("Thanks for calling Riverside Family Clinic. Who am I speaking with?", f"Hi, this is {self.name}."),
                ("Can you confirm your date of birth?", f"It's {self.dob_spoken}."),
                ("And your medical record number, please?", _spoken_digits(self.mrn) + "."),
                ("What is the reason for the visit?", "A follow up for my blood pressure."),
                ("I have Tuesday at ten AM. Does that work?", "Yes, Tuesday works."),
                ("What is the best number to call you back on?", _spoken_digits(self.phone[:6]) + ", " + _spoken_digits(self.phone[6:], 4) + "."),
            ]
        if kind == "refill":
            return [
                ("Thanks for calling. Who am I speaking with?", f"This is {self.name}, I need a refill of my lisinopril."),
                ("Can I have your date of birth?", f"{self.dob_spoken}."),
                ("Which pharmacy should we send it to?", "The one on Main Street, same as last time."),
            ]
        if kind == "intake":
            return [
                ("Welcome. What is your full name?", f"{self.name}."),
                ("What is your home address?", f"{self.address}."),
                ("What is your insurance member ID?", f"It is {self.member_id}."),
                ("What brings you in today?", "I've had headaches for two weeks."),
            ]
        raise ValueError(f"unknown script {kind!r}")


SCRIPTS = ("booking", "refill", "intake")


def fake_patients(n: int, seed: int = 7) -> list[FakePatient]:
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        out.append(FakePatient(
            first=_FIRST[i % len(_FIRST)], last=_LAST[(i * 3) % len(_LAST)],
            dob_year=rnd.randint(1940, 1999), dob_month=rnd.randint(1, 12), dob_day=rnd.randint(1, 12),
            mrn="".join(str(rnd.randint(0, 9)) for _ in range(8)),
            phone="555" + "".join(str(rnd.randint(0, 9)) for _ in range(7)),
            street_no=rnd.randint(10, 99), street=_STREETS[i % len(_STREETS)], town=_TOWNS[i % len(_TOWNS)],
            member_id="ZX" + "".join(str(rnd.randint(0, 9)) for _ in range(9)),
        ))
    return out
