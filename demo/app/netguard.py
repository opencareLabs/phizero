"""Egress recorder. Import first. Logs every socket connect / sendto / DNS lookup
made by this Python process (audit hooks, PEP 578) to /out/<role>-net.jsonl, and
reads per-interface byte counters from /proc/net/dev."""
import ipaddress, json, os, sys, time

ROLE = os.environ.get("VG_ROLE", "proc")
LOG = f"/out/{ROLE}-net.jsonl"
INTERNAL = ipaddress.ip_network(os.environ.get("VG_SUBNET", "172.30.0.0/24"))


NAMES = set(filter(None, os.environ.get("VG_INTERNAL_NAMES", "").split(",")))


def classify(host):
    if host in NAMES:
        return "internal"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "name"
    if ip.is_loopback:
        return "loopback"
    return "internal" if ip in INTERNAL else "EXTERNAL"


def _hook(event, args):
    if event not in ("socket.connect", "socket.sendto", "socket.getaddrinfo"):
        return
    try:
        if event == "socket.getaddrinfo":
            host, port = args[0], args[1]
        else:
            addr = args[1] if event == "socket.connect" else args[-1]
            host, port = (addr[0], addr[1]) if isinstance(addr, tuple) else (str(addr), None)
        rec = {"t": round(time.time(), 3), "event": event, "host": str(host), "port": port, "class": classify(str(host))}
        with open(LOG, "a") as f:
            f.write(json.dumps(rec) + "\n")
    except Exception:
        pass


sys.addaudithook(_hook)


def ifbytes():
    """{iface: [rx_bytes, tx_bytes]} from /proc/net/dev."""
    out = {}
    for line in open("/proc/net/dev").read().splitlines()[2:]:
        name, data = line.split(":", 1)
        f = data.split()
        out[name.strip()] = [int(f[0]), int(f[8])]
    return out


def summary():
    recs = [json.loads(l) for l in open(LOG)] if os.path.exists(LOG) else []
    by = {}
    for r in recs:
        by[r["class"]] = by.get(r["class"], 0) + 1
    return {"attempts": len(recs), "by_class": by, "external": [r for r in recs if r["class"] in ("EXTERNAL", "name")]}
