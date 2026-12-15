"""AES-256-GCM sealing with a key the user supplies (never generated silently)."""

from __future__ import annotations

import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"PHZ1"


class KeyProblem(RuntimeError):
    """Raised when a needed key is missing or malformed."""


def generate_key() -> str:
    """A new random 256-bit key, base64 (urlsafe). Store it in your secret manager."""
    return base64.urlsafe_b64encode(AESGCM.generate_key(bit_length=256)).decode()


def key_from_env(name: str) -> bytes:
    raw = os.environ.get(name)
    if not raw:
        raise KeyProblem(f"environment variable {name} is not set; run `phizero keygen` and store the key safely")
    return decode_key(raw)


def decode_key(raw: str | bytes) -> bytes:
    try:
        key = base64.urlsafe_b64decode(raw if isinstance(raw, bytes) else raw.encode())
    except Exception as e:  # noqa: BLE001
        raise KeyProblem("key is not valid base64") from e
    if len(key) != 32:
        raise KeyProblem("key must be 32 bytes (AES-256)")
    return key


def seal(key: bytes, plaintext: bytes, aad: bytes) -> bytes:
    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(key).encrypt(nonce, plaintext, aad)


def open_sealed(key: bytes, blob: bytes, aad: bytes) -> bytes:
    if not blob.startswith(MAGIC):
        raise ValueError("not a PHIZero sealed blob")
    nonce, ct = blob[4:16], blob[16:]
    return AESGCM(key).decrypt(nonce, ct, aad)
