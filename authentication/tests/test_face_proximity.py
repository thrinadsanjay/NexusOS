"""Face service (templates, matching, models, socket) and proximity reporting. The camera and
the neural networks are replaced by a frame source; storage, matching and protocol are real."""

from __future__ import annotations

import base64
import hashlib
import io
import random
import threading
import time

import pytest

from auth_fixtures import ALICE, ROOT
from nexus_auth import face, proximity
from nexus_auth.face_client import FaceClient
from nexus_auth.policy import Policy
from nexus_auth.service import PamWait


def emb(seed: int, noise: float = 0.0, base: int | None = None) -> list[float]:
    rng = random.Random(seed if base is None else base)
    v = [rng.uniform(-1, 1) for _ in range(face.EMBEDDING)]
    if noise:
        n = random.Random(seed)
        v = [x + n.uniform(-noise, noise) for x in v]
    return v


class FakeVision:
    def __init__(self, frames):
        self._frames = frames

    def frames(self, camera, seconds, stop=None):
        if not face.CAMERA_RE.match(camera or ""):
            raise ValueError("choose a camera first")
        yield from self._frames


@pytest.fixture
def faces(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_AUTH_ROOT", str(tmp_path))
    return face.TemplateStore(tmp_path / "var/lib/nexus-face-auth")


def test_templates_are_encrypted_and_bound_to_the_account(faces):
    samples = [emb(1), emb(2)]
    faces.save(1001, samples)
    raw = (faces.root / "templates" / "1001.bin").read_bytes()
    assert len(raw) > 2 * 4 * face.EMBEDDING and b"\x00" * 64 not in raw
    loaded = faces.load(1001)
    assert len(loaded) == 2 and all(abs(a - b) < 1e-5 for a, b in zip(loaded[0], samples[0], strict=True))
    (faces.root / "templates" / "1002.bin").write_bytes(raw)  # copied to another account: refused
    with pytest.raises(Exception):  # noqa: B017 — cryptography InvalidTag
        faces.load(1002)
    assert oct((faces.root / "template.key").stat().st_mode & 0o777) == "0o600"


def test_enroll_and_match(faces):
    me = [face.Frame(1, emb(10 + i, 0.05, base=7), "ok") for i in range(4)]
    svc = face.FaceService(faces, vision_factory=lambda: FakeVision(me))
    assert svc.handle("enroll", {"uid": 1001, "camera": "/dev/video0"})["samples"] >= 1
    assert svc.handle("match", {"uid": 1001, "camera": "/dev/video0", "threshold": 0.42})["match"] is True
    stranger = [face.Frame(1, emb(99), "ok"), face.Frame(0, None, "no face in view")]
    svc2 = face.FaceService(faces, vision_factory=lambda: FakeVision(stranger))
    r = svc2.handle("match", {"uid": 1001, "camera": "/dev/video0", "threshold": 0.42})
    assert r["match"] is False and r["score"] is None  # scores only shown for a test run
    assert svc2.handle("match", {"uid": 1002, "camera": "/dev/video0"})["reason"] == "no face enrolled"


def test_enroll_reports_why_it_failed(faces):
    svc = face.FaceService(
        faces, vision_factory=lambda: FakeVision([face.Frame(2, None, "more than one face in view")])
    )
    with pytest.raises(ValueError, match="more than one face"):
        svc.handle("enroll", {"uid": 1001, "camera": "/dev/video0"})
    with pytest.raises(ValueError, match="camera"):
        svc.handle("enroll", {"uid": 1001, "camera": "/etc/passwd"})


def test_cameras_from_sysfs(tmp_path):
    for n, name, idx in (
        (0, "Integrated Camera: Integrated C", 0),
        (1, "Integrated Camera: Integrated C", 1),
        (2, "Integrated IR Camera", 0),
    ):
        d = tmp_path / f"video{n}"
        d.mkdir()
        (d / "name").write_text(name + "\n")
        (d / "index").write_text(f"{idx}\n")
    cams = face.cameras(tmp_path)
    assert [c["path"] for c in cams] == ["/dev/video0", "/dev/video2"]
    assert [c["ir"] for c in cams] == [False, True]


def test_model_download_is_checksum_verified(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_AUTH_ROOT", str(tmp_path))
    good = {}
    for name, (rel, _sha, _size) in face.MODELS.items():
        good[rel] = b"model-" + name.encode()
    fake = {
        name: (rel, hashlib.sha256(good[rel]).hexdigest(), len(good[rel]))
        for name, (rel, _s, _z) in face.MODELS.items()
    }
    monkeypatch.setattr(face, "MODELS", fake)

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    urls = []

    def opener(url, timeout):
        urls.append(url)
        rel = url.split(f"{face.ZOO_COMMIT}/models/", 1)[1]
        return Resp(good[rel])

    st = face.download_models(opener)
    assert all(v["present"] for v in st.values())
    assert all(u.startswith("https://media.githubusercontent.com/") and face.ZOO_COMMIT in u for u in urls)
    for p in (tmp_path / "var/lib/nexus-face-auth/models").iterdir():
        p.unlink()
    with pytest.raises(ValueError, match="checksum"):
        face.download_models(lambda url, timeout: Resp(b"tampered"))
    assert not any((tmp_path / "var/lib/nexus-face-auth/models").iterdir())


def test_face_socket_protocol_and_pam(svc, faces, tmp_path):
    me = [face.Frame(1, emb(20 + i, 0.05, base=8), "ok") for i in range(4)]
    fsvc = face.FaceService(faces, vision_factory=lambda: FakeVision(me))
    path = str(tmp_path / "face.sock")
    threading.Thread(target=face.serve, args=(fsvc, path), daemon=True).start()
    for _ in range(50):
        try:
            FaceClient(path).call("models")
            break
        except Exception:
            time.sleep(0.02)
    svc.face = FaceClient(path)
    r = svc.face_manage(ALICE, "face_enroll", {"camera": "/dev/video0"})
    assert r["samples"] >= 1 and svc.policy(1001).camera == "/dev/video0"
    svc.set_policy(ALICE, {"face": True})
    assert svc.status(ALICE)["effective"]["lock"]["face"] is True
    wait = svc.pam_begin(ROOT, "alice", "kde-fingerprint")
    assert isinstance(wait, PamWait)
    msgs = list(svc.pam_wait(wait, tick=0.02))
    assert wait.result == "success" and wait.method == "face", msgs
    svc.face_manage(ALICE, "face_remove", {})
    assert svc.policy(1001).face is False and svc.enrollment(1001).face_samples == 0
    hist = [h["reason"] for h in svc.history(ALICE)]
    assert "face data removed" in hist and any(r.startswith("enrolled") for r in hist)


def test_face_service_down_does_not_block(svc, tmp_path):
    svc.face = FaceClient(str(tmp_path / "missing.sock"))
    assert svc.enrollment(1001).face_samples == 0
    ok, reason = svc.face.attempt(1001, Policy(), threading.Event())
    assert ok is False


def test_proximity_reporter_parses_and_deduplicates():
    calls = []

    class A:
        def call(self, op, args, timeout=3):
            calls.append((op, args))
            return {"ok": True, "result": {"wanted": True}}

    now = [0.0]
    rep = proximity.Reporter(A(), clock=lambda: now[0])
    data = {proximity.SERVICE_UUID: bytes(range(16)), "0000180f-0000-1000-8000-00805f9b34fb": b"\x64"}
    assert rep.seen(data, -60) is True
    assert rep.seen(data, -60) is False  # within REPORT_EVERY
    now[0] = 10
    assert rep.seen(data, -60) is True
    assert rep.seen(data, -100) is False  # too weak
    assert rep.seen({proximity.SERVICE_UUID: b"short"}, -50) is False
    assert calls[0] == ("proximity_seen", {"token": bytes(range(16)).hex(), "rssi": -60})
    assert rep.wanted() is True


def test_preview_returns_a_small_picture_and_face_boxes_without_saving(tmp_path, monkeypatch):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    from nexus_auth import face

    class Detector:
        def setInputSize(self, size):
            self.size = size

        def detect(self, image):
            h, w = image.shape[:2]
            return None, np.array([[w * 0.25, h * 0.25, w * 0.5, h * 0.5] + [0] * 11], dtype=np.float32)

    vision = object.__new__(face.Vision)
    vision.cv2, vision.detector = cv2, Detector()
    image = np.full((480, 640, 3), 120, dtype=np.uint8)
    vision.raw_frames = lambda camera, seconds: iter([image, image])
    vision.analyse = lambda img: face.Frame(1, None, "move closer to the camera")
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    out = vision.preview("video0")
    picture = cv2.imdecode(np.frombuffer(base64.b64decode(out["jpeg"]), np.uint8), cv2.IMREAD_COLOR)
    assert picture.shape[1] == face.PREVIEW_WIDTH
    assert out["faces"] == [[0.25, 0.25, 0.5, 0.5]]
    assert out["ready"] is False and out["reason"] == "move closer to the camera"
    assert list(work.iterdir()) == []  # nothing written
