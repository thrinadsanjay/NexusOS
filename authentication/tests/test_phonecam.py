"""Phone camera: signed start request → one-time token → TLS stream → frames on the device.

Real authd socket server, real Phone Key HTTPS endpoint, real TLS to the camera handler and real
JPEG decoding (OpenCV when installed); only the v4l2loopback device is a stand-in.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import ssl
import struct
import threading

import pytest
from test_phonekey import PinnedClient

import nexus_auth.server as server_mod
from auth_fixtures import ALICE, ROOT, SERVICE, Phone, pair
from nexus_auth import face, phonecam, phonekey
from nexus_auth.server import Server
from nexus_auth.service import Denied


class FakeOutput:
    def __init__(self) -> None:
        self.frames: list[bytes] = []

    def write(self, frame: bytes) -> None:
        self.frames.append(frame)


class FakePictures:
    """Stands in for OpenCV where it isn't installed: one byte per JPEG byte, no decoding."""

    def frame(self, jpeg: bytes, rotation: int = 0, mirror: bool = False) -> bytes | None:
        return None if jpeg == b"bad" else b"F" + jpeg

    def idle(self, text: str) -> bytes:
        return b"idle"


@pytest.fixture
def stack(svc, tmp_path, monkeypatch):
    monkeypatch.setattr(server_mod, "role_for", lambda uid: "service")
    authd_path = str(tmp_path / "authd.sock")
    sock = server_mod.listening_socket(authd_path)
    srv = Server(svc, sock, authorize=lambda *a: True)
    threading.Thread(target=srv.serve, daemon=True).start()
    cert, key, fp = phonekey.ensure_certificate(tmp_path / "pk")
    authd = phonekey.Authd(authd_path)
    assert authd.call("register_pc", {"pc_id": fp})["ok"]
    https = phonekey.PhoneKeyServer(("127.0.0.1", 0), phonekey.tls_context(cert, key), authd)
    threading.Thread(target=https.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
    yield {"authd": authd, "client": PinnedClient(https.server_address[1], fp), "ctx": phonekey.tls_context(cert, key)}
    https.shutdown()
    srv.stopping.set()
    sock.close()


def _stream(stack, camera, hello: dict, frames: list[bytes], end: bool = True) -> tuple[dict, str]:
    """A phone's TLS connection to the camera handler: hello line, reply, length-prefixed frames."""
    a, b = socket.socketpair()
    result: dict = {}

    def server() -> None:
        with stack["ctx"].wrap_socket(b, server_side=True) as conn:
            result["why"] = phonecam.handle(conn, "192.168.1.20", camera, stack["authd"])

    t = threading.Thread(target=server)
    t.start()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with ctx.wrap_socket(a) as c:
        c.sendall(json.dumps(hello).encode() + b"\n")
        reply = json.loads(c.makefile("rb").readline())
        if reply.get("ok"):
            for f in frames:
                c.sendall(struct.pack(">I", len(f)) + f)
            if end:
                c.sendall(struct.pack(">I", 0))
    t.join(10)
    return reply, result.get("why", "")


def _token(stack, phone) -> dict:
    status, reply = stack["client"].signed(phone, "POST", "/v1/camera/start", {})
    assert status == 200, reply
    return reply["result"]


def test_off_until_the_camera_service_runs(svc, stack):
    phone = Phone()
    pair(svc, ALICE, phone)
    status, reply = stack["client"].signed(phone, "POST", "/v1/camera/start", {})
    assert status == 403 and "off on this computer" in reply["error"]
    assert svc.phone_status(svc.devices.get(phone.device_id))["camera"] is False


def test_unsigned_or_unpaired_phones_get_no_token(svc, stack):
    stack["authd"].call("camera_register", {"port": 47821})
    status, _ = stack["client"].request("POST", "/v1/camera/start", {})
    assert status == 403
    stranger = Phone()
    stranger.device_id = "0" * 32
    status, _ = stack["client"].signed(stranger, "POST", "/v1/camera/start", {})
    assert status == 403


def test_stream_reaches_the_device_and_ends(svc, stack):
    phone = Phone()
    pair(svc, ALICE, phone)
    assert stack["authd"].call("camera_register", {"port": 47821})["ok"]
    assert svc.phone_status(svc.devices.get(phone.device_id))["camera"] is True
    grant = _token(stack, phone)
    assert grant["port"] == 47821 and grant["expires_in"] == 30
    camera = phonecam.Camera(FakeOutput(), FakePictures())

    seen = []
    real_put = camera.put
    camera.put = lambda f: (seen.append(f), real_put(f))
    reply, why = _stream(stack, camera, {"token": grant["token"], "rotation": 90}, [b"jpeg1", b"bad", b"jpeg2"])
    assert reply == {"ok": True, "width": 1280, "height": 720, "max_fps": 30}
    assert why == "phone stopped"
    assert seen == [b"Fjpeg1", b"Fjpeg2"]  # undecodable pictures are skipped
    assert camera.streaming is None and svc.camera_status()["streaming"] is None
    entries = svc.audit.read(uid=1001, limit=10)
    assert any(e["method"] == "camera" and e["result"] == "allowed" for e in entries)

    # the token was good once
    reply, why = _stream(stack, camera, {"token": grant["token"]}, [])
    assert reply["ok"] is False and "expired" in reply["error"] and why == "refused"


def test_status_while_streaming_and_one_phone_at_a_time(svc, stack):
    first, second = Phone("Pixel 8"), Phone("Galaxy")
    pair(svc, ALICE, first)
    pair(svc, ALICE, second)
    stack["authd"].call("camera_register", {"port": 47821})
    camera = phonecam.Camera(FakeOutput(), FakePictures())
    assert camera.claim({"device": first.device_id, "name": "Pixel 8", "user": "alice"})
    svc.camera_event(SERVICE, first.device_id, True)
    assert svc.camera_status()["streaming"]["name"] == "Pixel 8"
    reply, why = _stream(stack, camera, {"token": _token(stack, second)["token"]}, [])
    assert reply == {"ok": False, "error": "the camera is in use by another phone"} and why == "busy"


def test_revoking_the_phone_stops_its_stream(svc, stack, monkeypatch):
    phone = Phone()
    pair(svc, ALICE, phone)
    stack["authd"].call("camera_register", {"port": 47821})
    assert svc.camera_event(SERVICE, phone.device_id, True) == {"continue": True}
    svc.revoke(ALICE, phone.device_id)
    assert svc.camera_event(SERVICE, phone.device_id, True) == {"continue": False}
    assert svc.camera_status()["streaming"] is None


def test_tokens_expire_and_only_services_claim(svc):
    phone = Phone()
    pair(svc, ALICE, phone)
    svc.camera_register(ROOT, 47821)
    device = svc.devices.get(phone.device_id)
    grant = svc.camera_start(device)
    with pytest.raises(Denied):
        svc.camera_claim(ALICE, grant["token"])
    with pytest.raises(Denied):
        svc.camera_register(ALICE, 47821)
    now = svc.clock()
    svc.clock = lambda: now + 31
    svc.camera_seen = now + 31
    with pytest.raises(Denied, match="expired"):
        svc.camera_claim(SERVICE, grant["token"])
    svc.clock = lambda: now + 200  # the service stopped re-registering
    assert svc.camera_status()["available"] is False
    with pytest.raises(Denied, match="off"):
        svc.camera_start(device)
    # tokens are stored hashed
    assert grant["token"] not in json.dumps(list(svc.camera_tokens))


def test_bad_hello_is_dropped(stack):
    camera = phonecam.Camera(FakeOutput(), FakePictures())
    a, b = socket.socketpair()
    a.sendall(b"x" * (phonecam.MAX_HELLO + 10))
    assert phonecam.handle(b, "192.168.1.20", camera, stack["authd"]) == "bad hello"
    a.close()
    b.close()


def test_idle_picture_until_a_phone_streams():
    out = FakeOutput()
    camera = phonecam.Camera(out, FakePictures())
    stop = threading.Event()
    t = threading.Thread(target=camera.run, args=(stop,))
    t.start()
    stop.wait(0.7)
    camera.claim({"device": "d", "name": "p", "user": "u"})
    camera.put(b"live")
    for _ in range(300):  # the writer may still be in its 0.5 s idle pause
        if out.frames[-1] == b"live":
            break
        stop.wait(0.01)
    stop.set()
    t.join()
    assert out.frames[0] == b"idle" and out.frames[-1] == b"live"


def test_v4l2_format_struct():
    data = phonecam.format_struct(1280, 720)
    assert len(data) == 208  # sizeof(struct v4l2_format) on 64-bit
    buf_type, width, height, fourcc, field, bpl, size = struct.unpack_from("=I4xIIIIII", data)
    assert (buf_type, width, height, field, bpl, size) == (2, 1280, 720, 1, 1280, 1280 * 720 * 3 // 2)
    assert fourcc.to_bytes(4, "little") == b"YU12"


def test_find_device_by_label(tmp_path):
    for n, name in ((0, "Integrated Camera"), (42, "Nexus Phone Camera")):
        (tmp_path / f"video{n}").mkdir()
        (tmp_path / f"video{n}" / "name").write_text(name + "\n")
    assert phonecam.find_device(tmp_path) == "/dev/video42"
    assert phonecam.find_device(tmp_path / "none") is None


def test_face_unlock_never_uses_software_cameras(tmp_path):
    sysfs, devices = tmp_path / "class", tmp_path / "sys" / "devices"
    sysfs.mkdir()
    for n, name, where in (
        (0, "Integrated Camera", "pci0000:00/usb1/video4linux"),
        (42, "Nexus Phone Camera", "virtual/video4linux"),
    ):
        node = devices / where / f"video{n}"
        node.mkdir(parents=True)
        (node / "name").write_text(name + "\n")
        (node / "index").write_text("0\n")
        os.symlink(node, sysfs / f"video{n}")
    assert [c["name"] for c in face.cameras(sysfs)] == ["Integrated Camera"]
    with pytest.raises(ValueError, match="software cameras"):
        face._open_physical(object(), "/dev/video42", sysfs)


def test_real_jpeg_becomes_an_i420_frame():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    image[:, :320] = (0, 0, 255)  # left half red
    ok, jpeg = cv2.imencode(".jpg", image)
    assert ok
    pictures = phonecam.Pictures()
    frame = pictures.frame(jpeg.tobytes(), rotation=90)
    assert len(frame) == 1280 * 720 * 3 // 2
    bgr = cv2.cvtColor(np.frombuffer(frame, np.uint8).reshape(720 * 3 // 2, 1280), cv2.COLOR_YUV2BGR_I420)
    # rotated 90° clockwise: the red half is now on top; portrait → letterboxed (black sides)
    assert bgr[200, 640, 2] > 150 and bgr[600, 640, 2] < 60 and bgr[360, 10].max() < 30
    assert pictures.frame(b"not a jpeg") is None
    assert len(pictures.idle("waiting")) == len(frame)
    assert hashlib.sha256(frame).hexdigest()  # deterministic bytes, nothing else kept


class _Run:
    def __init__(self, code=0, err="", make=None):
        self.calls, self.code, self.err, self.make = [], code, err, make

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        if self.make:
            self.make()
        return type("R", (), {"returncode": self.code, "stderr": self.err, "stdout": ""})()


def _device(sysfs):
    (sysfs / "video42").mkdir(parents=True)
    (sysfs / "video42" / "name").write_text("Nexus Phone Camera\n")


def test_load_module_passes_the_label_as_one_argument(tmp_path):
    sysfs, modules = tmp_path / "v4l", tmp_path / "mod"
    sysfs.mkdir()
    modules.mkdir()
    run = _Run(make=lambda: _device(sysfs))
    assert phonecam.load_module(run, sysfs, modules) == (0, "phone camera device created")
    assert run.calls == [
        [
            "/usr/sbin/modprobe",
            "v4l2loopback",
            "devices=1",
            "video_nr=42",
            "card_label=Nexus Phone Camera",
            "exclusive_caps=1",
        ]
    ]
    assert phonecam.load_module(_Run(), sysfs, modules) == (0, "phone camera device present")


def test_load_module_explains_failures(tmp_path):
    sysfs, modules = tmp_path / "v4l", tmp_path / "mod"
    sysfs.mkdir()
    modules.mkdir()
    code, msg = phonecam.load_module(
        _Run(1, "modprobe: FATAL: Module v4l2loopback not found in directory"), sysfs, modules
    )
    assert code == 1 and "apt install linux-modules-v4l2loopback-generic" in msg
    (modules / "v4l2loopback").mkdir()  # loaded by OBS with other devices
    run = _Run()
    code, msg = phonecam.load_module(run, sysfs, modules)
    assert code == 1 and "another program" in msg and run.calls == []
