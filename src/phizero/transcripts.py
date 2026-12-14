"""Transcripts at rest: masked, sealed with the user's key, deleted after N days."""

from __future__ import annotations

import base64
import json
import os
import re
import time
from pathlib import Path

from .crypto import open_sealed, seal
from .guard import Session

_SAFE = re.compile(r"^[A-Za-z0-9_.\-]{1,96}$")


class TranscriptStore:
    def __init__(self, directory: str | Path, key: bytes | None, retention_days: int, encrypt: bool = True):
        if encrypt and key is None:
            raise ValueError("encrypt is on but no key was given")
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.key, self.encrypt = key, encrypt
        self.retention_s = retention_days * 86400

    def _path(self, call_id: str) -> Path:
        if not _SAFE.match(call_id):
            raise ValueError("call_id must be a plain ID (letters, digits, _ . -)")
        return self.dir / f"{call_id}.phz"

    def append(self, session: Session, role: str, text: str) -> str:
        """Mask, then seal one turn. Returns the masked text that was stored."""
        # Only a caller's answer reads the agent's last question as context.
        masked = session.mask(text, previous_turn=None if role == "caller" else "", hop="transcript")
        rec = json.dumps({"t": time.time(), "role": role, "text": masked}).encode()
        aad = session.id.encode()
        line = base64.b64encode(seal(self.key, rec, aad)) if self.encrypt else base64.b64encode(rec)
        with open(self._path(session.id), "ab") as f:
            f.write(line + b"\n")
        return masked

    def read(self, call_id: str) -> list[dict]:
        out = []
        for line in self._path(call_id).read_bytes().splitlines():
            blob = base64.b64decode(line)
            raw = open_sealed(self.key, blob, call_id.encode()) if self.encrypt else blob
            out.append(json.loads(raw))
        return out

    def purge(self, now: float | None = None) -> int:
        """Delete transcripts older than the retention rule. Returns how many."""
        now = time.time() if now is None else now
        n = 0
        for p in self.dir.glob("*.phz"):
            if now - p.stat().st_mtime > self.retention_s:
                os.remove(p)
                n += 1
        return n
