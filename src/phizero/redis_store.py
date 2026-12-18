"""A shared, encrypted vault store on any Redis-compatible server, for an app that runs as several copies.

    pip install "phizero[redis]"
    import redis
    from phizero.crypto import key_from_env
    from phizero.redis_store import RedisVaultStore

    store = RedisVaultStore(redis.Redis.from_url(os.environ["REDIS_URL"]), key_from_env("PHIZERO_VAULT_KEY"),
                            ttl_seconds=7200)
    guard = PHIGuard(policy, vault_store=store)

What the server holds, per session: three hashes under one hash slot (``phz:{s}:c``, ``:v``, ``:n``,
where s is a keyed hash of the session id):

* ``:c`` keyed hash (HMAC-SHA-256) of the value's canonical form -> token. The plain form is never stored.
* ``:v`` token -> order number and the value and label, sealed with AES-256-GCM; the session is the
  associated data, so a sealed value copied into another session does not open.
* ``:n`` label -> last token number, and the order counter.

The sealing key and the hashing key are derived (HKDF-SHA-256) from your 32-byte key; keep that key in
a secret manager, not next to the server. A new token is made by one server-side script, so two copies
asking at once get the same token. Every write sets the session's time to live; ``purge`` (from
``PHIGuard.end_session``) deletes it at once.

The layout, key derivation and sealing are the same as ``RedisVaultStore`` in phizero-dotnet, so a
Python copy and a .NET copy given the same key can share one store.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .crypto import open_sealed, seal
from .vault import VaultEntry

_SCRIPT = """
local t = redis.call('HGET', KEYS[1], ARGV[1])
if not t then
  local n = redis.call('HINCRBY', KEYS[3], ARGV[2], 1)
  local seq = redis.call('HINCRBY', KEYS[3], '_seq', 1)
  t = '[' .. ARGV[2] .. '_' .. n .. ']'
  redis.call('HSET', KEYS[1], ARGV[1], t)
  redis.call('HSET', KEYS[2], t, seq .. '|' .. ARGV[3])
end
for i = 1, 3 do redis.call('PEXPIRE', KEYS[i], ARGV[4]) end
return {t, redis.call('HGET', KEYS[2], t)}
"""
_LABEL = re.compile(r"^[A-Z][A-Z_]*$")


def _derive(key: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(key)


def _text(x) -> str:
    return x.decode() if isinstance(x, bytes) else str(x)


class RedisVaultStore:
    def __init__(self, client, key: bytes, ttl_seconds: float, prefix: str = "phz"):
        """client: a ``redis.Redis`` (or any client with ``register_script``, ``hgetall`` and
        ``delete``) on a server that runs Lua scripts. key: 32 bytes. ttl_seconds: how long a
        session's entries live after its last new value."""
        if client is None:
            raise ValueError("client is required")
        if not isinstance(key, bytes | bytearray) or len(key) != 32:
            raise ValueError("key must be 32 bytes (AES-256)")
        if ttl_seconds <= 0:
            raise ValueError("a session must expire: ttl_seconds must be > 0")
        self._client = client
        self._seal = _derive(bytes(key), b"phizero-redis-vault-seal-v1")
        self._mac = _derive(bytes(key), b"phizero-redis-vault-mac-v1")
        self._ttl_ms = int(ttl_seconds * 1000)
        self._prefix = prefix
        self._script = client.register_script(_SCRIPT)

    def _hash(self, s: str) -> str:
        return hmac.new(self._mac, s.encode(), hashlib.sha256).hexdigest()

    def _keys(self, session_id: str) -> list[str]:
        s = f"{self._prefix}:{{{self._hash('session:' + session_id)[:32]}}}"
        return [s + ":c", s + ":v", s + ":n"]

    @staticmethod
    def _aad(keys: list[str]) -> bytes:
        return ("phizero-redis-vault-v1|" + keys[1]).encode()

    def token_for(self, session_id: str, label: str, canon: str, value: str) -> VaultEntry:
        if not _LABEL.match(label):
            raise ValueError("label must be upper-case letters and _")
        keys = self._keys(session_id)
        # the same JSON as the .NET store's record Sealed(V, L)
        plain = json.dumps({"V": value, "L": label}, separators=(",", ":"), ensure_ascii=False).encode()
        sealed = base64.b64encode(seal(self._seal, plain, self._aad(keys))).decode()
        tok, stored = self._script(keys=keys, args=[self._hash("canon:" + canon), label, sealed, self._ttl_ms])
        return self._open(_text(tok), _text(stored), keys)[1]

    def entries(self, session_id: str) -> list[VaultEntry]:
        keys = self._keys(session_id)
        rows = [self._open(_text(t), _text(v), keys) for t, v in self._client.hgetall(keys[1]).items()]
        return [e for _, e in sorted(rows, key=lambda r: r[0])]

    def purge(self, session_id: str) -> None:
        self._client.delete(*self._keys(session_id))

    def _open(self, token: str, stored: str, keys: list[str]) -> tuple[int, VaultEntry]:
        seq, _, blob = stored.partition("|")
        s = json.loads(open_sealed(self._seal, base64.b64decode(blob), self._aad(keys)))
        if not token.startswith(f"[{s['L']}_"):
            raise ValueError("vault entry does not match its token")
        return int(seq), VaultEntry(token, s["V"], s["L"])
