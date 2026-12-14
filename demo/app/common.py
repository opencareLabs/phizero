"""Shared bits for the demo containers: TLS 1.2+ contexts from the demo CA."""
import ssl

CA = "/certs/ca.pem"


def server_ctx(name: str) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(f"/certs/{name}.pem", f"/certs/{name}-key.pem")
    return ctx


def client_ctx() -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=CA)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx
