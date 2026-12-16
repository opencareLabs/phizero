"""The shared rules file (spec/rules.yaml). The .NET package (opencareLabs/phizero-dotnet) reads the same file.

Installed from a wheel, the file sits in phizero/data/; in a source checkout it is read
from spec/ at the repository root.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

_HERE = Path(__file__).resolve().parent
_PATHS = [_HERE / "data" / "rules.yaml", _HERE.parents[1] / "spec" / "rules.yaml"]


def _load() -> dict:
    for p in _PATHS:
        if p.exists():
            return yaml.safe_load(p.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"rules.yaml not found in {[str(p) for p in _PATHS]}")


RULES: dict = _load()


def pattern(entry: str | dict) -> str:
    return entry["regex"] if isinstance(entry, dict) else entry


def regex(entry: str | dict) -> re.Pattern:
    """Compile a rule. Case-insensitive unless the entry says `case: sensitive`."""
    sensitive = isinstance(entry, dict) and entry.get("case") == "sensitive"
    return re.compile(pattern(entry), 0 if sensitive else re.I)
