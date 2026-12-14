"""Data in transit: every hop must be locked.

Rules: http://, ws://, plain RTP/SIP and plain gRPC are refused. https, wss,
grpcs, sips and srtp pass when TLS is at least the policy minimum. With
--probe, PHIZero opens a real TLS handshake and reports the version it got.
"""

from __future__ import annotations

import socket
import ssl
from dataclasses import asdict, dataclass
from urllib.parse import urlparse

from .policy import Engine, Transit

LOCKED = {"https": 443, "wss": 443, "grpcs": 443, "sips": 5061, "srtp": None, "tls": 443}
PLAIN = {"http", "ws", "rtp", "sip", "grpc", "tcp", "udp", "ftp"}
_TLS = {"1.2": ssl.TLSVersion.TLSv1_2, "1.3": ssl.TLSVersion.TLSv1_3}


@dataclass
class HopLock:
    engine: str
    kind: str
    endpoint: str
    lock: str  # "in-process", "TLS (config)", "TLSv1.3", "mTLS TLSv1.3", "NONE"
    ok: bool
    problem: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def check_engine(e: Engine, transit: Transit, probe: bool = False, timeout: float = 5.0) -> HopLock:
    ep = e.endpoint.strip()
    if ep in ("inproc", "local"):
        return HopLock(e.name, e.kind, ep, "in-process", True)
    u = urlparse(ep)
    scheme = (u.scheme or "").lower()
    if scheme == "unix":
        return HopLock(e.name, e.kind, ep, "local socket", True)
    if scheme in PLAIN:
        return HopLock(e.name, e.kind, ep, "NONE", False, f"{scheme}:// sends data in plain text; use the TLS form")
    if scheme not in LOCKED:
        return HopLock(e.name, e.kind, ep, "NONE", False, f"unknown scheme {scheme!r}")
    if transit.require_mtls and not e.mtls:
        return HopLock(e.name, e.kind, ep, "TLS (config)", False, "policy requires mTLS but no client cert is set")
    tag = "mTLS" if e.mtls else "TLS"
    if not probe or scheme == "srtp":
        return HopLock(e.name, e.kind, ep, f"{tag} (config, min {transit.min_tls})", True)
    host, port = u.hostname, u.port or LOCKED[scheme]
    try:
        version = probe_tls(host, port, transit.min_tls, e.ca_file,
                            (e.mtls.cert, e.mtls.key) if e.mtls else None, timeout)
    except Exception as ex:  # noqa: BLE001  - any failure is a failed lock
        return HopLock(e.name, e.kind, ep, "NONE", False, f"TLS probe failed: {type(ex).__name__}: {str(ex)[:120]}")
    return HopLock(e.name, e.kind, ep, f"{tag} {version}", True)


def probe_tls(host: str, port: int, min_tls: str, ca_file: str | None = None,
              client_cert: tuple[str, str] | None = None, timeout: float = 5.0) -> str:
    """Handshake once; return the negotiated version. Raises if below min_tls or cert is bad."""
    ctx = ssl.create_default_context(cafile=ca_file)
    ctx.minimum_version = _TLS[min_tls]
    if client_cert:
        ctx.load_cert_chain(*client_cert)
    with socket.create_connection((host, port), timeout=timeout) as raw:
        with ctx.wrap_socket(raw, server_hostname=host) as tls:
            return tls.version() or "unknown"


def check_all(engines: list[Engine], transit: Transit, probe: bool = False) -> list[HopLock]:
    return [check_engine(e, transit, probe) for e in engines]
