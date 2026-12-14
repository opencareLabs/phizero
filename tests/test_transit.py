"""Part 4: every hop is locked (TLS 1.2+), plain-text endpoints are refused."""

import datetime as dt
import socket
import ssl
import threading

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from phizero.policy import Engine, Transit
from phizero.transit import check_engine


@pytest.mark.parametrize("url", ["http://stt.example.com", "ws://tts.example.com/ws", "rtp://10.0.0.5:5004", "sip://pbx.local"])
def test_plain_text_refused(url):
    h = check_engine(Engine(name="x", kind="tts", endpoint=url), Transit())
    assert not h.ok and h.lock == "NONE"


@pytest.mark.parametrize("url", ["https://api.example.com", "wss://tts.example.com/ws", "inproc"])
def test_locked_passes(url):
    assert check_engine(Engine(name="x", kind="tts", endpoint=url), Transit()).ok


def test_require_mtls():
    e = Engine(name="x", kind="llm", endpoint="https://llm.example.com")
    assert not check_engine(e, Transit(require_mtls=True)).ok
    e2 = Engine(name="x", kind="llm", endpoint="https://llm.example.com", mtls={"cert": "c.pem", "key": "k.pem"})
    assert check_engine(e2, Transit(require_mtls=True)).ok


@pytest.fixture(scope="module")
def tls12_server(tmp_path_factory):
    """Local TLS server that speaks TLS 1.2 only, with a throwaway self-signed cert."""
    d = tmp_path_factory.mktemp("tls")
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=1))
            .not_valid_after(now + dt.timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    cp, kp = d / "cert.pem", d / "key.pem"
    cp.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    kp.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cp, kp)
    srv = socket.create_server(("127.0.0.1", 0))
    port = srv.getsockname()[1]

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            try:
                with ctx.wrap_socket(c, server_side=True) as t:
                    t.recv(1)
            except (ssl.SSLError, OSError):
                pass

    threading.Thread(target=serve, daemon=True).start()
    yield port, str(cp)
    srv.close()


def test_probe_reports_version(tls12_server):
    port, ca = tls12_server
    e = Engine(name="llm", kind="llm", endpoint=f"https://localhost:{port}", ca_file=ca)
    h = check_engine(e, Transit(min_tls="1.2"), probe=True)
    assert h.ok and h.lock == "TLS TLSv1.2"


def test_probe_refuses_below_minimum(tls12_server):
    port, ca = tls12_server
    e = Engine(name="llm", kind="llm", endpoint=f"https://localhost:{port}", ca_file=ca)
    h = check_engine(e, Transit(min_tls="1.3"), probe=True)
    assert not h.ok and "TLS probe failed" in h.problem


def test_probe_refuses_untrusted_cert(tls12_server):
    port, _ = tls12_server
    e = Engine(name="llm", kind="llm", endpoint=f"https://localhost:{port}")
    assert not check_engine(e, Transit(), probe=True).ok
