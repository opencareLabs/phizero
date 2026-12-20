"""Shared vault store (v0.6): two copies of an app on one store. Same design and tests as phizero-dotnet."""

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from phizero import PHIGuard, load_policy
from phizero.crypto import decode_key, generate_key
from phizero.leakscan import Secret, scan_text_detail
from phizero.vault import InMemoryVaultStore, Vault

SPEC = Path(__file__).resolve().parents[1] / "spec"
REDIS = os.environ.get("PHIZERO_TEST_REDIS")  # host:port; CI starts a Valkey service (ci.yml)


def copy(store, detector):
    return PHIGuard(load_policy(SPEC / "test-policy.yaml"), detector=detector, vault_store=store)


def two_copies_share_tokens(store, call, detector):
    """Two copies behind a load balancer: one masks, the other puts the value back."""
    a = copy(store, detector).session(call)
    b = copy(store, detector).session(call)
    assert a.mask("Hi, this is Marisol Quentaro.", previous_turn="Who am I speaking with?") == "Hi, this is [NAME_1]."
    assert b.unmask("Thanks [NAME_1].") == "Thanks Marisol Quentaro."
    assert b.remember("PHONE", "555 301 6613") == "[PHONE_1]"
    assert a.remember("PHONE", "five five five, three zero one, six six one three") == "[PHONE_1]"
    r = a.for_tts("Call [NAME_1].", "cloud-tts")
    assert (r.text, r.engine, r.action) == ("Call Marisol Quentaro.", "local-piper", "routed")
    assert "[NAME_1]" in b.mask("Quentaro again.", previous_turn="")
    assert b.remember("EMPLOYER", "Quillon Freight") == "[EMPLOYER_1]"
    assert a.unmask("At [EMPLOYER_1]?") == "At Quillon Freight?"


def test_in_memory_store_shared_by_two_guards(detector):
    store = InMemoryVaultStore()
    two_copies_share_tokens(store, "call-mem", detector)
    copy(store, detector).end_session("call-mem")
    assert store.entries("call-mem") == []


def test_default_guard_keeps_sessions_apart(detector):
    g = copy(None, detector)
    g.session("a").remember("NAME", "Marisol Quentaro")
    assert g.session("b").unmask("[NAME_1]") == "[NAME_1]"
    g.end_session("a")
    assert g.session("a").unmask("[NAME_1]") == "[NAME_1]"


def test_vault_save_load_keeps_entries(tmp_path):
    v = Vault()
    v.token_for("NAME", "Marisol Quentaro")
    v.token_for("PHONE", "555 301 6613")
    key = decode_key(generate_key())
    v.save(tmp_path / "v.bin", key)
    w = Vault.load(tmp_path / "v.bin", key)
    assert w.items() == v.items()
    assert w.token_for("NAME", "Tobias Lindqvar") == "[NAME_2]"
    assert b"Marisol" not in (tmp_path / "v.bin").read_bytes()


def test_concurrent_copies_get_the_same_tokens():
    store = InMemoryVaultStore()
    _concurrent(store, store, "call-c")


def _concurrent(a, b, call):
    values = [f"Fakename{i:02d} Testperson" for i in range(40)]
    with ThreadPoolExecutor(8) as ex:
        fa = [ex.submit(Vault(a, call).token_for, "NAME", v) for v in values]
        fb = [ex.submit(Vault(b, call).token_for, "NAME", v) for v in reversed(values)]
        ta, tb = [f.result() for f in fa], [f.result() for f in fb]
    assert len(set(ta)) == len(values)
    assert ta == list(reversed(tb))


# ---- RedisVaultStore: runs when PHIZERO_TEST_REDIS names a server ----

@pytest.fixture
def redis_clients():
    if not REDIS:
        pytest.skip("set PHIZERO_TEST_REDIS=host:port to run the shared store tests (CI starts Valkey)")
    import redis

    host, port = REDIS.rsplit(":", 1)
    c1, c2 = redis.Redis(host=host, port=int(port)), redis.Redis(host=host, port=int(port))
    yield c1, c2
    c1.close()
    c2.close()


def _store(client, key):
    from phizero.redis_store import RedisVaultStore

    return RedisVaultStore(client, key, ttl_seconds=300, prefix="phzpytest")


def test_redis_store_shared_sealed_expiring_purged(redis_clients, detector):
    from cryptography.exceptions import InvalidTag

    c1, c2 = redis_clients
    key = decode_key(generate_key())
    call = "call-" + uuid.uuid4().hex
    two_copies_share_tokens(_store(c1, key), call, detector)  # two connections = two copies of the app
    _concurrent(_store(c1, key), _store(c2, key), call + "-x")

    keys = list(c1.scan_iter("phzpytest:*"))
    assert keys
    raw = "\n".join(f"{k}={v}" for k in keys for k, v in c1.hgetall(k).items()) + "\n".join(map(str, keys))
    for plain in ["Marisol", "Quentaro", "marisol", "5553016613", "555 301", "Quillon", call]:
        assert plain not in raw
    # sealed bytes are random: a short digit run there is chance, so only whole values (exact, sound-alike) count
    assert {i: k for i, k in scan_text_detail(raw, [Secret("Marisol Quentaro"), Secret("5553016613")]).items()
            if k != "fragment"} == {}
    assert all(0 < c1.pttl(k) <= 300_000 for k in keys)

    # another key does not even find the session (its key names are keyed hashes)
    assert _store(c1, decode_key(generate_key())).entries(call) == []
    # and a sealed value moved into another session does not open there
    other = "call-" + uuid.uuid4().hex
    store = _store(c1, key)
    before = set(c1.scan_iter("phzpytest:*"))
    store.token_for(other, "NAME", "zz", "Placeholder Person")
    src = next(k for k in keys if k.endswith(b":v"))
    dst = next(k for k in c1.scan_iter("phzpytest:*") if k.endswith(b":v") and k not in before)
    moved = next(iter(c1.hgetall(src).values()))
    c1.hset(dst, "[NAME_9]", moved)
    with pytest.raises(InvalidTag):
        store.entries(other)
    store.purge(other)

    s = _store(c2, key)
    assert s.entries(call)
    copy(s, detector).end_session(call)
    copy(s, detector).end_session(call + "-x")
    assert s.entries(call) == []
    assert not any(c1.exists(k) for k in keys)


def test_redis_store_refuses_bad_settings():
    from phizero.redis_store import RedisVaultStore

    class Fake:
        def register_script(self, s):
            return None

    with pytest.raises(ValueError, match="32 bytes"):
        RedisVaultStore(Fake(), b"short", 60)
    with pytest.raises(ValueError, match="expire"):
        RedisVaultStore(Fake(), bytes(32), 0)
    with pytest.raises(ValueError, match="label"):
        RedisVaultStore(Fake(), bytes(32), 60).token_for("s", "name; DROP", "x", "y")
