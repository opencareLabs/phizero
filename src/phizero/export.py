"""Scores-only export gate: numbers, booleans, enums and IDs may leave. Free text may not."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .guard import PHIGuard
from .leakscan import Secret, scan_text
from .policy import Export

_ID_PHI = {"NAME", "EMAIL", "MEMBER_ID", "MRN", "DOB", "ADDRESS", "SSN"}


class ExportBlocked(Exception):
    def __init__(self, violations: list[str]):
        super().__init__(f"export blocked: {len(violations)} field(s): {violations[:10]}")
        self.violations = violations


class ScoresOnlyGate:
    def __init__(self, cfg: Export, guard: PHIGuard | None = None):
        self.cfg = cfg
        self.guard = guard
        self._id = re.compile(cfg.id_pattern)
        self._enums = set(cfg.allowed_enums)

    def violations(self, obj: Any, path: str = "$") -> list[str]:
        """JSON paths of fields that may not leave. Paths only, never values."""
        if obj is None or isinstance(obj, bool) or isinstance(obj, (int, float)):
            return []
        if isinstance(obj, str):
            return [] if self._string_ok(obj) else [path]
        if isinstance(obj, dict):
            out = []
            for k, v in obj.items():
                # Keys are schema, written in code: they must be ID-shaped and hold no value the
                # vault has seen. The NER detector is not run on them (it misreads short labels).
                if not isinstance(k, str) or not self._id.match(k) or self._has_phi(k, detector=False):
                    out.append(f"{path}.<key>")
                    continue
                out += self.violations(v, f"{path}.{k}")
            return out
        if isinstance(obj, (list, tuple)):
            return [v for i, x in enumerate(obj) for v in self.violations(x, f"{path}[{i}]")]
        return [f"{path}<{type(obj).__name__}>"]

    def _string_ok(self, s: str) -> bool:
        if s in self._enums:
            return True
        return bool(self._id.match(s)) and not self._has_phi(s)

    def _has_phi(self, s: str, detector: bool = True) -> bool:
        if self.guard is None:
            return False
        secrets = [Secret(v) for v in self.guard.all_vault_values()]
        if secrets and scan_text(s.replace("_", " "), secrets):
            return True
        if not detector:
            return False
        # shortcut: in ID-shaped strings, bare digit runs (run ids, timestamps) are not
        # judged by the detector; the vault check above still catches any record or
        # phone number the guard has seen. Unseen digit-only IDs pass.
        spans = self.guard.detector.find(s.replace("_", " ").replace("-", " "))
        return any(sp.label in _ID_PHI for sp in spans)

    def export(self, obj: Any, path: str | Path) -> Path:
        bad = self.violations(obj)
        if self.guard:
            self.guard.ledger.add("export", "blocked" if bad else "allowed",
                                  reason=f"{len(bad)} free-text field(s)" if bad else None)
        if bad:
            raise ExportBlocked(bad)
        p = Path(path)
        p.write_text(json.dumps(obj, indent=1), encoding="utf-8")
        return p
