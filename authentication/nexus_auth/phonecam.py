"""nexus-phone-camera: a paired phone as a webcam for the whole computer.

The phone asks nexus-phone-key for a camera session (a request signed with its device key);
nexus-authd answers with a one-time token that is good for 30 seconds. The phone then opens TLS
to this service (same pinned certificate as Phone Key), sends the token and streams JPEG
pictures. They are written to a v4l2loopback device named "Nexus Phone Camera", which every
application on the computer sees as an ordinary camera.

Security:
* only paired, unrevoked phones get a token; authd checks again every few seconds and the
  stream ends when the phone is revoked or the service is turned off;
* one stream at a time; size, rate and private-network limits as for Phone Key;
* face unlock never reads from software cameras (face.is_virtual), so this picture can't
  be used to sign in;
* nothing is recorded: pictures only pass from the socket to the device.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import logging
import os
import socket
import ssl
import struct
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from nexus_auth import paths
from nexus_auth.phonekey import Authd, _notify, allowed_peer, bind_address, ensure_certificate, tls_context
from nexus_auth.ratelimit import RateLimiter

log = logging.getLogger("nexus.phone-camera")
DEFAULT_PORT = 47821
CARD_LABEL = "Nexus Phone Camera"
WIDTH, HEIGHT = 1280, 720
MAX_FPS = 30
IDLE_FPS = 2  # the "waiting for a phone" picture, so applications always see a working camera
MAX_FRAME = 1024 * 1024
MAX_HELLO = 1024
READ_TIMEOUT = 10.0
CHECK_EVERY = 5.0  # seconds between authd checks while streaming

# linux/videodev2.h (64-bit): struct v4l2_format is 208 bytes, the union starts at offset 8
V4L2_BUF_TYPE_VIDEO_OUTPUT = 2
V4L2_FIELD_NONE = 1
V4L2_COLORSPACE_SRGB = 8
VIDIOC_S_FMT = 0xC0D05605
FOURCC_YU12 = int.from_bytes(b"YU12", "little")


def find_device(sysfs: Path = Path("/sys/class/video4linux")) -> str | None:
    """The /dev path of the loopback device labelled CARD_LABEL."""
    for node in sorted(sysfs.glob("video*")):
        try:
            if (node / "name").read_text().strip() == CARD_LABEL:
                return f"/dev/{node.name}"
        except OSError:
            continue
    return None


def format_struct(width: int, height: int) -> bytes:
    """struct v4l2_format for a YU12 (I420) output of width x height."""
    size = width * height * 3 // 2
    pix = struct.pack(
        "=12I", width, height, FOURCC_YU12, V4L2_FIELD_NONE, width, size, V4L2_COLORSPACE_SRGB, 0, 0, 0, 0, 0
    )
    return struct.pack("=I4x", V4L2_BUF_TYPE_VIDEO_OUTPUT) + pix.ljust(200, b"\0")


class Output:
    """Writes I420 frames to the loopback device."""

    def __init__(self, path: str, width: int = WIDTH, height: int = HEIGHT) -> None:
        self.fd = os.open(path, os.O_RDWR)
        fcntl.ioctl(self.fd, VIDIOC_S_FMT, bytearray(format_struct(width, height)))
        self.size = width * height * 3 // 2

    def write(self, frame: bytes) -> None:
        if len(frame) != self.size:
            raise ValueError("bad frame size")
        os.write(self.fd, frame)

    def close(self) -> None:
        os.close(self.fd)


class Pictures:
    """JPEG → rotated, letterboxed 1280x720 I420 (OpenCV); the idle picture."""

    def __init__(self, cv2: Any = None, np: Any = None) -> None:
        if cv2 is None:
            import cv2  # python3-opencv
            import numpy as np
        self.cv2, self.np = cv2, np

    def _fit(self, image: Any) -> Any:
        cv2, np = self.cv2, self.np
        h, w = image.shape[:2]
        scale = min(WIDTH / w, HEIGHT / h)
        nw, nh = max(2, int(w * scale)) // 2 * 2, max(2, int(h * scale)) // 2 * 2
        canvas = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        x, y = (WIDTH - nw) // 2, (HEIGHT - nh) // 2
        canvas[y : y + nh, x : x + nw] = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_AREA)
        return canvas

    def frame(self, jpeg: bytes, rotation: int = 0, mirror: bool = False) -> bytes | None:
        cv2, np = self.cv2, self.np
        image = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            return None
        turn = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}
        if rotation in turn:
            image = cv2.rotate(image, turn[rotation])
        if mirror:
            image = cv2.flip(image, 1)
        return cv2.cvtColor(self._fit(image), cv2.COLOR_BGR2YUV_I420).tobytes()

    def idle(self, text: str) -> bytes:
        cv2, np = self.cv2, self.np
        image = np.full((HEIGHT, WIDTH, 3), (38, 30, 22), dtype=np.uint8)
        font = cv2.FONT_HERSHEY_SIMPLEX
        (tw, _), _ = cv2.getTextSize(text, font, 1.0, 2)
        cv2.putText(image, text, ((WIDTH - tw) // 2, HEIGHT // 2), font, 1.0, (200, 200, 200), 2, cv2.LINE_AA)
        return cv2.cvtColor(image, cv2.COLOR_BGR2YUV_I420).tobytes()


class Camera:
    """The one stream: the latest frame and who sends it; a writer thread feeds the device."""

    def __init__(self, output: Output | None, pictures: Pictures) -> None:
        self.output, self.pictures = output, pictures
        self.lock = threading.Lock()
        self.latest: bytes | None = None
        self.streaming: dict[str, Any] | None = None
        self.idle_frame = pictures.idle("Open Nexus Phone Key on your phone to use its camera")

    def claim(self, who: dict[str, Any]) -> bool:
        with self.lock:
            if self.streaming is not None:
                return False
            self.streaming = {**who, "since": time.time()}
            self.latest = None
            return True

    def release(self) -> None:
        with self.lock:
            self.streaming, self.latest = None, None

    def put(self, frame: bytes) -> None:
        with self.lock:
            self.latest = frame

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            with self.lock:
                frame, live = self.latest, self.streaming is not None
            if self.output is not None:
                try:
                    self.output.write(frame if (live and frame) else self.idle_frame)
                except OSError as exc:
                    log.warning("writing to the camera device failed: %s", exc)
            stop.wait(1 / MAX_FPS if live else 1 / IDLE_FPS)


def _read_exact(conn: Any, n: int) -> bytes:
    data = bytearray()
    while len(data) < n:
        chunk = conn.recv(n - len(data))
        if not chunk:
            raise ConnectionError("closed")
        data += chunk
    return bytes(data)


def _read_line(conn: Any, limit: int = MAX_HELLO) -> bytes:
    data = bytearray()
    while not data.endswith(b"\n"):
        if len(data) >= limit:
            raise ValueError("hello too long")
        chunk = conn.recv(1)
        if not chunk:
            raise ConnectionError("closed")
        data += chunk
    return bytes(data)


def _send(conn: Any, payload: dict[str, Any]) -> None:
    conn.sendall(json.dumps(payload).encode() + b"\n")


def handle(conn: Any, address: str, camera: Camera, authd: Authd, clock=time.monotonic) -> str:
    """One phone connection: hello (token) → frames. Returns why it ended (for tests and the log)."""
    conn.settimeout(READ_TIMEOUT)
    try:
        hello = json.loads(_read_line(conn))
        if not isinstance(hello, dict):
            raise ValueError("bad hello")
    except (ValueError, ConnectionError, OSError):
        return "bad hello"
    try:
        reply = authd.call("camera_claim", {"token": str(hello.get("token", ""))[:128], "address": address})
    except (OSError, ValueError):
        _send(conn, {"ok": False, "error": "authentication service unavailable"})
        return "authd unavailable"
    if not reply.get("ok"):
        _send(conn, {"ok": False, "error": str(reply.get("error", "not allowed"))[:200]})
        return "refused"
    who = reply["result"]
    if not camera.claim(who):
        _send(conn, {"ok": False, "error": "the camera is in use by another phone"})
        return "busy"
    rotation = hello.get("rotation") if hello.get("rotation") in (0, 90, 180, 270) else 0
    mirror = hello.get("mirror") is True
    log.info("streaming from %s (%s)", who.get("name", "?"), who.get("user", "?"))
    try:
        authd.call("camera_event", {"device": who.get("device", ""), "streaming": True})
        _send(conn, {"ok": True, "width": WIDTH, "height": HEIGHT, "max_fps": MAX_FPS})
        checked = clock()
        while True:
            if clock() - checked > CHECK_EVERY:
                checked = clock()
                again = authd.call("camera_event", {"device": who.get("device", ""), "streaming": True})
                if not (again.get("ok") and again["result"].get("continue")):
                    return "stopped by the computer"
            (length,) = struct.unpack(">I", _read_exact(conn, 4))
            if length == 0:
                return "phone stopped"
            if length > MAX_FRAME:
                return "frame too large"
            jpeg = _read_exact(conn, length)
            frame = camera.pictures.frame(jpeg, rotation, mirror)
            if frame is not None:
                camera.put(frame)
    except (ConnectionError, OSError, struct.error):
        return "disconnected"
    finally:
        camera.release()
        with contextlib.suppress(OSError, ValueError):
            authd.call("camera_event", {"device": who.get("device", ""), "streaming": False})
        log.info("stream from %s ended", who.get("name", "?"))


def register_loop(authd: Authd, port: int, stop: threading.Event, every: float = 30) -> None:
    while not stop.is_set():
        with contextlib.suppress(OSError, ValueError):
            authd.call("camera_register", {"port": port})
        stop.wait(every)


def serve(port: int, ctx: ssl.SSLContext, camera: Camera, authd: Authd, stop: threading.Event) -> None:
    family = socket.AF_INET6 if ":" in bind_address() else socket.AF_INET
    limiter = RateLimiter(limit=20, window=60, lockout=60)
    with socket.socket(family, socket.SOCK_STREAM) as srv:
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if family == socket.AF_INET6:
            srv.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)  # IPv4 and IPv6
        srv.bind((bind_address(), port))
        srv.listen(4)
        srv.settimeout(1)
        while not stop.is_set():
            try:
                raw, addr = srv.accept()
            except TimeoutError:
                continue
            address = addr[0]
            if not allowed_peer(address) or not limiter.allow(address):
                raw.close()
                continue

            def one(raw=raw, address=address) -> None:
                try:
                    raw.settimeout(READ_TIMEOUT)
                    with ctx.wrap_socket(raw, server_side=True) as conn:
                        handle(conn, address, camera, authd)
                except (OSError, ssl.SSLError):
                    pass
                finally:
                    raw.close()

            threading.Thread(target=one, daemon=True).start()


VIDEO_NR = 42
MODULE_ARGS = ["v4l2loopback", "devices=1", f"video_nr={VIDEO_NR}", f"card_label={CARD_LABEL}", "exclusive_caps=1"]


def load_module(
    run=subprocess.run, sysfs: Path = Path("/sys/class/video4linux"), modules: Path = Path("/sys/module")
) -> tuple[int, str]:
    """Run as root before the service (ExecStartPre=+): create the loopback camera. Returns
    (exit code, message for the journal and the Command Center)."""
    if find_device(sysfs):
        return 0, "phone camera device present"
    if (modules / "v4l2loopback").exists():
        # loaded by another program (OBS…) with its own devices: ours can't be added that way
        return 1, (
            "v4l2loopback is already loaded by another program without the Nexus Phone Camera device; "
            "close it and run: sudo modprobe -r v4l2loopback"
        )
    out = run(["/usr/sbin/modprobe", *MODULE_ARGS], capture_output=True, text=True, timeout=30, check=False)
    if out.returncode != 0:
        detail = (out.stderr or out.stdout or "").strip()[:300]
        if "not found" in detail.lower():
            return 1, "the v4l2loopback kernel module is missing: sudo apt install linux-modules-v4l2loopback-generic"
        return 1, "loading v4l2loopback failed: " + detail
    return (
        (0, "phone camera device created") if find_device(sysfs) else (1, "v4l2loopback loaded but no device appeared")
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexus-phone-camera", description=__doc__)
    parser.add_argument("--port", type=int, default=int(os.environ.get("NEXUS_PHONE_CAMERA_PORT", DEFAULT_PORT)))
    parser.add_argument("--state", default=str(paths.phone_key_dir()))
    parser.add_argument("--load-module", action="store_true", help="create the camera device (root, before start)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    if args.load_module:
        code, message = load_module()
        (log.info if code == 0 else log.error)("%s", message)
        return code
    device = find_device()
    if device is None:
        log.error("no v4l2loopback device labelled %r (is v4l2loopback installed?)", CARD_LABEL)
        return 1
    try:
        pictures = Pictures()
    except ImportError:
        log.error("python3-opencv is needed for the phone camera")
        return 1
    cert, key, _fp = ensure_certificate(Path(args.state))
    authd = Authd()
    camera = Camera(Output(device), pictures)
    stop = threading.Event()
    threading.Thread(target=camera.run, args=(stop,), daemon=True).start()
    threading.Thread(target=register_loop, args=(authd, args.port, stop), daemon=True).start()
    log.info("phone camera on %s, listening on port %s", device, args.port)
    _notify(f"READY=1\nSTATUS=Camera {device}, port {args.port}")
    try:
        serve(args.port, tls_context(cert, key), camera, authd, stop)
    finally:
        stop.set()
    return 0
