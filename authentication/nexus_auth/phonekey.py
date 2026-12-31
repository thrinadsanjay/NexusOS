"""nexus-phone-key: the HTTPS endpoint that Nexus Phone Key (Android) talks to.

It runs as the unprivileged ``nexus-auth`` user and only relays: TLS termination, size and
rate limits, private-network check, then the request goes to nexus-authd, which verifies the
phone's signatures and decides. The phone pins this server's certificate (its SHA-256
fingerprint travels in the pairing QR code), so no certificate authority is involved and
a machine in the middle can't pose as this computer.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import ipaddress
import json
import logging
import os
import socket
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from nexus_auth import paths, storage
from nexus_auth.ratelimit import RateLimiter

log = logging.getLogger("nexus.phone-key")
DEFAULT_PORT = 47820
MAX_BODY = 16 * 1024
ROUTES = {
    ("POST", "/v1/pair"), ("POST", "/v1/pair/status"), ("GET", "/v1/status"),
    ("POST", "/v1/unlock"), ("POST", "/v1/approve"), ("POST", "/v1/deny"), ("POST", "/v1/camera/start"),
}  # fmt: skip
FORWARD_HEADERS = ("x-nexus-device", "x-nexus-time", "x-nexus-nonce", "x-nexus-signature")


# ---------------------------------------------------------------- certificate
def ensure_certificate(state: Path) -> tuple[Path, Path, str]:
    """A long-lived self-signed P-256 certificate; returns (cert, key, sha256 fingerprint)."""
    storage.ensure_dir(state, 0o700)
    cert_path, key_path = state / "cert.pem", state / "key.pem"
    if not (cert_path.exists() and key_path.exists()):
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "NexusOS Phone Key"),
            x509.NameAttribute(NameOID.COMMON_NAME, socket.gethostname()[:64] or "nexusos"),
        ])  # fmt: skip
        now = datetime.datetime.now(datetime.UTC)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(key, hashes.SHA256())
        )
        storage.write_bytes(
            key_path,
            key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            ),
            0o600,
        )
        storage.write_bytes(cert_path, cert.public_bytes(serialization.Encoding.PEM), 0o644)
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    fp = hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
    return cert_path, key_path, fp


def tls_context(cert: Path, key: Path) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20")
    ctx.options |= ssl.OP_NO_COMPRESSION | ssl.OP_CIPHER_SERVER_PREFERENCE
    ctx.load_cert_chain(cert, key)
    return ctx


# ---------------------------------------------------------------- authd client
class Authd:
    def __init__(self, path: str | None = None) -> None:
        self.path = path or str(paths.socket_path())

    def call(self, op: str, args: dict[str, Any], timeout: float = 15) -> dict[str, Any]:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(self.path)
            s.sendall(json.dumps({"op": op, "args": args}).encode() + b"\n")
            line = s.makefile("rb").readline(256 * 1024)
        reply = json.loads(line)
        return reply if isinstance(reply, dict) else {"ok": False, "error": "bad reply"}


def allowed_peer(address: str, allow_public: bool = False) -> bool:
    """Phones reach this computer on the local network (or a VPN with private addresses)."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return allow_public or ip.is_private or ip.is_loopback or ip.is_link_local


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "NexusPhoneKey/1"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 20

    def log_message(self, fmt: str, *args: Any) -> None:  # no request lines with headers in the journal
        log.debug("%s %s", self.address_string(), fmt % args)

    def do_GET(self) -> None:
        self._relay("GET")

    def do_POST(self) -> None:
        self._relay("POST")

    def _reply(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _relay(self, method: str) -> None:
        srv: PhoneKeyServer = self.server  # type: ignore[assignment]
        address = self.client_address[0]
        if not allowed_peer(address, srv.allow_public):
            self._reply(403, {"ok": False, "error": "only the local network can reach Phone Key"})
            return
        if not srv.limiter.allow(address):
            self._reply(429, {"ok": False, "error": "too many requests"})
            return
        path = self.path.split("?", 1)[0]
        if (method, path) not in ROUTES:
            self._reply(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self._reply(413, {"ok": False, "error": "request too large"})
            return
        body = self.rfile.read(length) if length else b""
        headers = {h: self.headers.get(h, "")[:512] for h in FORWARD_HEADERS}
        try:
            reply = srv.authd.call("phone", {
                "method": method, "path": path, "headers": headers,
                "body": base64.b64encode(body).decode(), "address": address,
            })  # fmt: skip
        except (OSError, ValueError):
            self._reply(503, {"ok": False, "error": "authentication service unavailable"})
            return
        if reply.get("ok"):
            self._reply(200, {"ok": True, "result": reply.get("result")})
        else:
            status = 403 if reply.get("denied") else (404 if reply.get("error") == "not found" else 400)
            self._reply(status, {"ok": False, "error": str(reply.get("error", "error"))[:200]})


class PhoneKeyServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], ctx: ssl.SSLContext, authd: Authd, allow_public: bool = False):
        self.address_family = socket.AF_INET6 if ":" in address[0] else socket.AF_INET
        self.ctx = ctx
        self.authd = authd
        self.allow_public = allow_public
        self.limiter = RateLimiter(limit=120, window=60, lockout=60)
        super().__init__(address, Handler)

    def server_bind(self) -> None:
        if self.address_family == socket.AF_INET6:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)  # IPv4 and IPv6
        super().server_bind()

    def get_request(self):
        conn, addr = super().get_request()
        conn.settimeout(20)
        # The handshake happens on first read, in the request thread: a slow client can't
        # hold up the accept loop.
        try:
            return self.ctx.wrap_socket(conn, server_side=True, do_handshake_on_connect=False), addr
        except (ssl.SSLError, OSError):
            conn.close()
            raise

    def handle_error(self, request, client_address) -> None:
        log.debug("connection from %s ended early", client_address[0])


def bind_address() -> str:
    """Dual-stack when the kernel has IPv6, IPv4 otherwise."""
    try:
        socket.socket(socket.AF_INET6, socket.SOCK_STREAM).close()
    except OSError:
        return "0.0.0.0"  # noqa: S104 — phones connect over the LAN; non-private peers are refused per request
    return "::"


def register_loop(authd: Authd, fingerprint: str, stop: threading.Event, every: float = 30) -> None:
    """Tell authd which certificate phones pin; repeat so an authd restart picks it up again."""
    while not stop.is_set():
        try:
            reply = authd.call("register_pc", {"pc_id": fingerprint}, timeout=5)
            if not reply.get("ok"):
                log.warning("authd refused registration: %s", reply.get("error"))
        except (OSError, ValueError):
            log.info("authd not reachable yet")
        stop.wait(every)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexus-phone-key", description=__doc__)
    parser.add_argument("--port", type=int, default=int(os.environ.get("NEXUS_PHONE_KEY_PORT", DEFAULT_PORT)))
    parser.add_argument("--state", default=str(paths.phone_key_dir()))
    parser.add_argument("--fingerprint", action="store_true", help="print the certificate fingerprint and exit")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    cert, key, fp = ensure_certificate(Path(args.state))
    if args.fingerprint:
        print(fp)
        return 0
    authd = Authd()
    stop = threading.Event()
    threading.Thread(target=register_loop, args=(authd, fp, stop), daemon=True).start()
    server = PhoneKeyServer((bind_address(), args.port), tls_context(cert, key), authd)
    log.info("listening on port %s, certificate %s", args.port, fp[:16])
    _notify(f"READY=1\nSTATUS=Listening on {args.port}")
    try:
        server.serve_forever(poll_interval=1)
    finally:
        stop.set()
    return 0


def _notify(message: str) -> None:
    target = os.environ.get("NOTIFY_SOCKET")
    if not target:
        return
    addr = "\0" + target[1:] if target.startswith("@") else target
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(message.encode(), addr)
    except OSError:
        pass


if __name__ == "__main__":
    time.tzset()
    raise SystemExit(main())
