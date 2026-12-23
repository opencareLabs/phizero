"""Real Langfuse, self-hosted in Docker on this PC: send fake-patient call traces through PHIZero's
Langfuse mask and check what Langfuse stored.

    python tools/langfuse_local.py send --mode on  --out DIR     # traces through langfuse_mask + mask_otel_spans
    python tools/langfuse_local.py send --mode off --out DIR     # control: same traces, no mask
    python tools/langfuse_local.py scan --out DIR --label on     # scan what Langfuse stored

The app here is the worst case: it traces the raw caller lines (input), a reply that repeats them
(output) and the caller's name (metadata), for 3 fake patients x (booking, intake) = 18 values.
`scan` reads what Langfuse stored three ways: its public API (v2 observations of each trace), every row
of its ClickHouse event tables, and the raw event files it keeps in MinIO (S3). Needs LANGFUSE_HOST, LANGFUSE_PUBLIC_KEY and
LANGFUSE_SECRET_KEY (a local throwaway project) and the docker compose project `phz-langfuse`.
Every name and number is invented (phizero.evals.fake_patients).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from phizero import PHIGuard, load_policy  # noqa: E402
from phizero.evals import fake_patients  # noqa: E402
from phizero.leakscan import scan_text_detail  # noqa: E402
from phizero.tracing_masks import langfuse_mask, langfuse_mask_otel_spans  # noqa: E402

POLICY = ROOT / "examples" / "policy.yaml"
COMPOSE = "phz-langfuse"


def _secrets():
    return [s for p in fake_patients(3) for s in p.secrets()]


def send(mode: str, out: Path) -> None:
    from langfuse import Langfuse

    guard = PHIGuard(load_policy(str(POLICY)))
    kw = {"mask": langfuse_mask(guard), "mask_otel_spans": langfuse_mask_otel_spans(guard)} if mode == "on" else {}
    lf = Langfuse(host=os.environ["LANGFUSE_HOST"], public_key=os.environ["LANGFUSE_PUBLIC_KEY"],
                  secret_key=os.environ["LANGFUSE_SECRET_KEY"], **kw)
    traces = []
    for i, p in enumerate(fake_patients(3)):
        for kind in ("booking", "intake"):
            s = guard.session(f"{mode}-{kind}-p{i}")
            with lf.start_as_current_observation(name=f"call-{kind}", as_type="span",
                                                 metadata={"caller": p.name, "mode": mode}) as call:
                for agent, caller in p.script(kind):
                    s.note_agent_turn(agent)
                    masked = s.mask(caller)  # what the model gets; the vault now knows the values
                    with lf.start_as_current_observation(
                            name="llm", as_type="generation", model="local-test",
                            input={"messages": [{"role": "assistant", "content": agent}, {"role": "user", "content": caller}]},
                            metadata={"caller": p.name, "masked_for_model": masked}) as gen:
                        gen.update(output=f"Thanks. I noted: {caller}")
                call.update(output={"transcript": " ".join(c for _, c in p.script(kind))})
                traces.append(call.trace_id)
    lf.flush()
    lf.shutdown()
    out.mkdir(parents=True, exist_ok=True)
    (out / f"sent-{mode}.json").write_text(json.dumps(
        {"mode": mode, "traces": len(traces), "trace_ids": traces, "phi_values": len(_secrets()),
         "langfuse_scrubbed_events": guard.ledger.count("langfuse", "scrubbed")}, indent=1), encoding="utf-8")
    print(json.dumps({"mode": mode, "traces": len(traces)}))


def _api(path: str) -> dict:
    auth = base64.b64encode(f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}".encode()).decode()
    req = urllib.request.Request(os.environ["LANGFUSE_HOST"].rstrip("/") + path, headers={"Authorization": "Basic " + auth})
    with urllib.request.urlopen(req, timeout=30) as r:  # local Langfuse only
        return json.loads(r.read())


def _clickhouse(sql: str) -> str:
    pw = os.environ["CLICKHOUSE_PASSWORD"]
    return subprocess.run(["docker", "exec", f"{COMPOSE}-clickhouse-1", "clickhouse-client", "--user", "clickhouse",
                           "--password", pw, "--query", sql], capture_output=True, text=True, check=True).stdout


def _clickhouse_rows(table: str) -> str:
    """Every row of a Langfuse event table. Metadata sits in two parallel arrays (metadata_names,
    metadata_values); they are paired back into {name: value} so a value keeps its key, as in the API."""
    rows = []
    for line in _clickhouse(f"SELECT * FROM {table} FORMAT JSONEachRow").splitlines():
        r = json.loads(line)
        if "metadata_names" in r and "metadata_values" in r:
            r["metadata"] = dict(zip(r.pop("metadata_names"), r.pop("metadata_values"), strict=True))
        rows.append(json.dumps(r))
    return "\n".join(rows) + "\n"


def _minio_text() -> tuple[str, int]:
    tmp = Path(tempfile.mkdtemp(prefix="phz-minio-"))
    try:
        subprocess.run(["docker", "cp", f"{COMPOSE}-minio-1:/data/langfuse", str(tmp)], check=True, capture_output=True)
        files = [f for f in tmp.rglob("*") if f.is_file()]
        return "\n".join(f.read_bytes().decode("utf-8", "replace") for f in files), len(files)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def scan(out: Path, label: str, wait: int) -> None:
    secrets = _secrets()
    sent = json.loads((out / f"sent-{label}.json").read_text(encoding="utf-8"))
    want = set(sent["trace_ids"])
    fields = "core,basic,io,metadata"
    deadline = time.time() + wait
    while True:  # the Langfuse worker writes to ClickHouse a few seconds after ingestion
        obs = {tid: _api(f"/api/public/v2/observations?traceId={tid}&limit=100&fields={fields}")["data"] for tid in sorted(want)}
        got = {tid for tid, rows in obs.items() if rows}
        if got == want or time.time() > deadline:
            break
        time.sleep(5)
    api_text = [json.dumps(rows) for rows in obs.values()]
    obs_n = sum(len(rows) for rows in obs.values())
    # Langfuse v4 keeps every observation in two ClickHouse tables; scan all their rows, not only this run's
    ch_text = _clickhouse_rows("events_full") + _clickhouse_rows("events_core")
    minio, n_files = _minio_text()
    hops = {"api": "\n".join(api_text), "clickhouse": ch_text, "minio_all_events": minio}
    found = {h: scan_text_detail(t, secrets) for h, t in hops.items()}
    res = {"label": label, "traces_sent": len(want), "traces_stored": len(got), "observations_stored": obs_n,
           "clickhouse_rows": ch_text.count("\n"), "minio_files": n_files, "phi_values": len(secrets),
           **{f"phi_in_{h}": len(v) for h, v in found.items()},
           "labels_found": {h: sorted({secrets[i].label for i in v}) for h, v in found.items()},
           "langfuse_version": _api("/api/public/health").get("version")}
    (out / f"stored-{label}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["send", "scan"])
    ap.add_argument("--mode", choices=["on", "off"], default="on")
    ap.add_argument("--label", default="on")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--wait", type=int, default=120)
    a = ap.parse_args()
    send(a.mode, a.out) if a.cmd == "send" else scan(a.out, a.label, a.wait)


if __name__ == "__main__":
    main()
