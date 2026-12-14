"""Counts-only event record. It never holds a PHI value, only labels and counts.

Totals are kept for the life of the process; the event list keeps the last
`max_events` entries so a long-running service does not grow without bound.
"""

from __future__ import annotations

import json
import threading
import time
from collections import Counter, deque
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Event:
    hop: str  # llm, tts, stt, tool:<name>, log, trace, export, transcript
    action: str  # masked, rehydrated, allowed, routed, blocked, scrubbed
    engine: str | None = None
    labels: dict[str, int] = field(default_factory=dict)
    reason: str | None = None
    session: str | None = None
    t: float = field(default_factory=time.time)


class Ledger:
    def __init__(self, max_events: int = 10000) -> None:
        self._events: deque[Event] = deque(maxlen=max_events)
        self._totals: Counter = Counter()
        self._labels: dict[tuple[str, str], Counter] = {}
        self._lock = threading.Lock()

    def add(self, hop: str, action: str, *, engine: str | None = None, labels: list[str] | None = None,
            reason: str | None = None, session: str | None = None) -> None:
        self._record(Event(hop, action, engine, dict(Counter(labels or [])), reason, session))

    def _record(self, ev: Event) -> None:
        with self._lock:
            self._events.append(ev)
            self._totals[(ev.hop, ev.action)] += 1
            self._labels.setdefault((ev.hop, ev.action), Counter()).update(ev.labels)

    @property
    def events(self) -> list[Event]:
        with self._lock:
            return list(self._events)

    def count(self, hop: str | None = None, action: str | None = None) -> int:
        with self._lock:
            return sum(n for (h, a), n in self._totals.items()
                       if (hop is None or h == hop) and (action is None or a == action))

    def labels(self, hop: str, action: str) -> dict[str, int]:
        with self._lock:
            return dict(self._labels.get((hop, action), Counter()))

    def totals(self) -> dict[str, int]:
        with self._lock:
            return {f"{h}/{a}": n for (h, a), n in sorted(self._totals.items())}

    def extend(self, other: "Ledger") -> None:
        for ev in other.events:
            self._record(ev)

    def write_jsonl(self, path: str | Path) -> None:
        with open(path, "w", encoding="utf-8") as f:
            for e in self.events:
                f.write(json.dumps(asdict(e)) + "\n")

    @classmethod
    def read_jsonl(cls, path: str | Path) -> "Ledger":
        led = cls()
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                led._record(Event(**json.loads(line)))
        return led
