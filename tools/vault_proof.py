"""Shared vault proof: two app copies, one Redis-compatible server, fake values only.

Copy A and copy B are two PHIGuard objects, each with its own connection to the server (as two processes
behind a load balancer would be). The script records what happened and writes counts only, never values:

* a fake call: copy A masks the caller's turns, copy B puts the values back into the model's reply;
* 40 fake names asked for by both copies at once, in opposite order: how many tokens match;
* the server's whole content for these sessions: how many fake values or session ids are in it;
* how many keys have a time to live; whether another key or a moved sealed value opens anything;
* how many keys are left after end_session.

Usage (a server must be running, for example `docker run -d -p 6390:6379 valkey/valkey:8-alpine`):

    PHIZERO_TEST_REDIS=127.0.0.1:6390 python tools/vault_proof.py docs/proof/evidence-v06/shared-vault-python.json
"""
import json
import os
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import redis
from cryptography.exceptions import InvalidTag

from phizero import PHIGuard, load_policy
from phizero.crypto import decode_key, generate_key
from phizero.evals import fake_patients
from phizero.leakscan import Secret, scan_text_detail
from phizero.redis_store import RedisVaultStore
from phizero.vault import Vault

ROOT = Path(__file__).resolve().parent.parent
PREFIX, TTL = "phzproof", 300


def main(out: str) -> None:
    host, port = os.environ["PHIZERO_TEST_REDIS"].rsplit(":", 1)
    c1, c2 = redis.Redis(host=host, port=int(port)), redis.Redis(host=host, port=int(port))
    server = c1.info("server")
    key = decode_key(generate_key())
    policy = load_policy(ROOT / "examples" / "policy.yaml")
    a = PHIGuard(policy, vault_store=RedisVaultStore(c1, key, TTL, PREFIX))
    b = PHIGuard(policy, vault_store=RedisVaultStore(c2, key, TTL, PREFIX))

    # a fake call: copy A hears the caller and masks, copy B gets the model's reply and puts the values back
    p = fake_patients(1)[0]
    call = "call-" + uuid.uuid4().hex
    sa, sb = a.session(call), b.session(call)
    turns = [("Who am I speaking with?", f"My name is {p.name}."),
             ("And your medical record number?", f"It is {' '.join(p.mrn)}."),
             ("What is the best phone number for you?", f"{' '.join(p.phone)}."),
             ("And your insurance member ID?", f"It is {p.member_id}.")]
    masked = []
    for q, said in turns:
        sa.note_agent_turn(q)
        masked.append(sa.mask(said))
    tokens = sorted({t for m in masked for t in m.split() if t.startswith("[")})
    tokens = [t.strip(".,") for t in tokens]
    reply = "Thanks " + ", ".join(tokens) + "."
    back = sb.unmask(reply)
    secrets = [Secret(s.value, s.label) for s in p.secrets() if s.label in {"NAME", "MRN", "PHONE", "MEMBER_ID"}]
    leaked_to_model = len(scan_text_detail("\n".join(masked), secrets))
    restored = len(scan_text_detail(back, secrets))

    # 40 fake names, both copies at once, opposite order
    names = [f"Fakename{i:02d} Testperson" for i in range(40)]
    call2 = call + "-x"
    with ThreadPoolExecutor(8) as ex:
        fa = [ex.submit(Vault(a.vault_store, call2).token_for, "NAME", v) for v in names]
        fb = [ex.submit(Vault(b.vault_store, call2).token_for, "NAME", v) for v in reversed(names)]
        ta, tb = [f.result() for f in fa], [f.result() for f in fb]
    matched = sum(x == y for x, y in zip(ta, reversed(tb), strict=True))

    # what the server holds
    keys = list(c1.scan_iter(f"{PREFIX}:*"))
    raw = "\n".join(f"{k!r}={v!r}" for k in keys for k, v in c1.hgetall(k).items()) + "\n" + "\n".join(map(repr, keys))
    plain = [p.name, *p.name.split(), p.mrn, p.phone, p.member_id, call, *names[:3]]
    plain_found = sum(x in raw for x in plain)
    # sealed bytes are random: a short digit run there is chance, so only whole values (exact, sound-alike) count
    scan_found = sum(k != "fragment" for k in scan_text_detail(raw, secrets + [Secret(n, "NAME") for n in names]).values())
    with_ttl = sum(0 < c1.pttl(k) <= TTL * 1000 for k in keys)

    # another key finds nothing; a sealed value moved into another session does not open there
    other_key_entries = len(RedisVaultStore(c1, decode_key(generate_key()), TTL, PREFIX).entries(call))
    other = "call-" + uuid.uuid4().hex
    before = set(c1.scan_iter(f"{PREFIX}:*"))
    a.vault_store.token_for(other, "NAME", "zz", "Placeholder Person")
    src = next(k for k in keys if k.endswith(b":v"))
    dst = next(k for k in c1.scan_iter(f"{PREFIX}:*") if k.endswith(b":v") and k not in before)
    c1.hset(dst, "[NAME_9]", next(iter(c1.hgetall(src).values())))
    try:
        a.vault_store.entries(other)
        moved_opened = 1
    except InvalidTag:
        moved_opened = 0
    a.vault_store.purge(other)

    b.end_session(call)
    a.end_session(call2)
    left = sum(c1.exists(k) for k in keys)
    c1.close()
    c2.close()

    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    res = {
        "about": "tools/vault_proof.py: two PHIGuard copies, each with its own connection to one server. Counts only.",
        "date_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "phizero": "python",
        "commit": commit, "server": f"{server.get('server_name', 'redis')} {server.get('valkey_version') or server.get('redis_version')}",
        "copies": 2,
        "call": {"caller_turns": len(turns), "values": len(secrets), "values_in_masked_text": leaked_to_model,
                 "tokens_made_by_a": len(tokens), "values_put_back_by_b": restored},
        "concurrent": {"values": len(names), "tokens_matched": matched, "distinct_tokens": len(set(ta))},
        "server_content": {"keys": len(keys), "plain_values_found": plain_found, "leak_scan_found": scan_found,
                           "keys_with_ttl": with_ttl, "ttl_s": TTL},
        "other_key_entries": other_key_entries, "moved_value_opened": moved_opened,
        "keys_left_after_end_session": left,
    }
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
