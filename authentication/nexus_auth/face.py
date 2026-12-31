"""nexus-face-auth: camera capture, face detection (YuNet) and recognition (SFace).

Runs as the unprivileged ``nexus-auth`` user (in the ``video`` group) and answers only
nexus-authd on a Unix socket that only it and root can open.

What is stored: per account, up to ``MAX_SAMPLES`` 128-number SFace embeddings, encrypted
(AES-256-GCM) with a key only this service can read. No image or video is ever written.

Models are fetched once from the OpenCV model zoo at a pinned commit and checked against
pinned SHA-256 digests before use; a model that doesn't match is deleted and never loaded.

An ordinary (RGB) webcam can be fooled by a photo. The UI says so, and face unlock is only
offered on the sign-in and lock screens, never for administrator prompts.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
import socket
import struct
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from nexus_auth import storage

log = logging.getLogger("nexus.face")

ZOO_COMMIT = "48b10fa505aeb51fbd127fc60a5c660040e823b7"
ZOO_BASE = f"https://media.githubusercontent.com/media/opencv/opencv_zoo/{ZOO_COMMIT}/models"
MODELS = {
    "detector": ("face_detection_yunet/face_detection_yunet_2023mar.onnx",
                 "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4", 232589),
    "recognizer": ("face_recognition_sface/face_recognition_sface_2021dec.onnx",
                   "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79", 38696353),
}  # fmt: skip
EMBEDDING = 128
MAX_SAMPLES = 10
MIN_FACE = 80  # pixels: a face smaller than this is too far away to judge
PREVIEW_WIDTH = 320
MIN_SCORE = 0.85
CAMERA_RE = re.compile(r"^/dev/video([0-9]{1,3})$")


def state_dir() -> Path:
    return Path(os.environ.get("NEXUS_AUTH_ROOT", "/")) / "var/lib/nexus-face-auth"


def socket_path() -> str:
    return os.environ.get(
        "NEXUS_FACE_SOCKET", str(Path(os.environ.get("NEXUS_AUTH_ROOT", "/")) / "run/nexus-face-auth/face.sock")
    )


# ---------------------------------------------------------------- cameras
def cameras(sysfs: Path = Path("/sys/class/video4linux")) -> list[dict[str, Any]]:
    """Capture devices with their names. ``ir`` marks infrared cameras (Windows Hello type)."""
    out = []
    if not sysfs.exists():
        return out
    for node in sorted(sysfs.glob("video*"), key=lambda p: int(re.sub(r"\D", "", p.name) or 0)):
        try:
            name = (node / "name").read_text().strip()
            index = int((node / "index").read_text().strip() or 0)
        except (OSError, ValueError):
            continue
        if index != 0:  # metadata nodes of the same camera
            continue
        if is_virtual(node):  # the phone camera, OBS and other software cameras: never for face unlock
            continue
        ir = bool(re.search(r"\b(IR|infrared)\b", name, re.I))
        out.append({"path": f"/dev/{node.name}", "name": name, "ir": ir})
    return out


def is_virtual(node: Path) -> bool:
    """A software camera (v4l2loopback and the like: the Nexus phone camera, OBS). Anyone who can
    write to one decides its picture, so face unlock never reads from it."""
    return "/devices/virtual/" in os.path.realpath(node)


def _open_physical(cv2: Any, camera: str, sysfs: Path = Path("/sys/class/video4linux")) -> Any:
    m = CAMERA_RE.match(camera or "")
    if not m:
        raise ValueError("choose a camera first")
    if is_virtual(sysfs / f"video{m.group(1)}"):
        raise ValueError("software cameras can't be used for face unlock")
    return cv2.VideoCapture(int(m.group(1)), cv2.CAP_V4L2)


# ---------------------------------------------------------------- template store
class TemplateStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.lock = threading.Lock()

    def _key(self) -> bytes:
        path = self.root / "template.key"
        try:
            key = path.read_bytes()
        except FileNotFoundError:
            key = secrets.token_bytes(32)
            storage.write_bytes(path, key, 0o600)
        if len(key) != 32:
            raise ValueError("template key is corrupt")
        return key

    def _path(self, uid: int) -> Path:
        return self.root / "templates" / f"{int(uid)}.bin"

    def load(self, uid: int) -> list[list[float]]:
        try:
            blob = self._path(uid).read_bytes()
        except FileNotFoundError:
            return []
        nonce, data = blob[:12], blob[12:]
        raw = AESGCM(self._key()).decrypt(nonce, data, f"face:{int(uid)}".encode())
        count = len(raw) // (4 * EMBEDDING)
        return [
            list(struct.unpack(f"<{EMBEDDING}f", raw[i * 4 * EMBEDDING : (i + 1) * 4 * EMBEDDING]))
            for i in range(count)
        ]

    def save(self, uid: int, samples: list[list[float]]) -> None:
        if not samples:
            self.remove(uid)
            return
        raw = b"".join(struct.pack(f"<{EMBEDDING}f", *s) for s in samples[-MAX_SAMPLES:])
        nonce = secrets.token_bytes(12)
        storage.ensure_dir(self.root / "templates")
        storage.write_bytes(
            self._path(uid), nonce + AESGCM(self._key()).encrypt(nonce, raw, f"face:{int(uid)}".encode())
        )

    def remove(self, uid: int) -> None:
        with contextlib.suppress(FileNotFoundError):
            self._path(uid).unlink()

    def count(self, uid: int) -> int:
        try:
            return len(self.load(uid))
        except (ValueError, OSError):
            return 0


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def best_match(probe: list[float], samples: list[list[float]]) -> float:
    return max((cosine(probe, s) for s in samples), default=0.0)


# ---------------------------------------------------------------- models
def model_path(name: str) -> Path:
    return state_dir() / "models" / Path(MODELS[name][0]).name


def verify_model(path: Path, sha256: str) -> bool:
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return False
    return h.hexdigest() == sha256


def models_status() -> dict[str, Any]:
    return {name: {"present": verify_model(model_path(name), sha), "size": size}
            for name, (_rel, sha, size) in MODELS.items()}  # fmt: skip


def download_models(opener=urllib.request.urlopen) -> dict[str, Any]:
    storage.ensure_dir(state_dir() / "models")
    for name, (rel, sha, size) in MODELS.items():
        dest = model_path(name)
        if verify_model(dest, sha):
            continue
        tmp = dest.with_suffix(".part")
        h = hashlib.sha256()
        with opener(f"{ZOO_BASE}/{rel}", timeout=60) as resp, tmp.open("wb") as out:  # noqa: S310 — fixed https URL
            total = 0
            while chunk := resp.read(1 << 20):
                total += len(chunk)
                if total > size:
                    break
                h.update(chunk)
                out.write(chunk)
        if h.hexdigest() != sha or total != size:
            tmp.unlink(missing_ok=True)
            raise ValueError(f"{name} model failed its checksum; nothing was installed")
        os.chmod(tmp, 0o600)
        os.replace(tmp, dest)
    return models_status()


# ---------------------------------------------------------------- vision
@dataclass
class Frame:
    faces: int
    embedding: list[float] | None
    reason: str


class Vision:
    """YuNet + SFace through OpenCV's DNN module (python3-opencv)."""

    def __init__(self) -> None:
        import cv2  # python3-opencv; imported here so the rest works without it

        self.cv2 = cv2
        for name, (_rel, sha, _size) in MODELS.items():
            if not verify_model(model_path(name), sha):
                raise ValueError("face models are not installed")
        self.detector = cv2.FaceDetectorYN.create(str(model_path("detector")), "", (320, 320), MIN_SCORE, 0.3, 5)
        self.recognizer = cv2.FaceRecognizerSF.create(str(model_path("recognizer")), "")

    def analyse(self, image) -> Frame:
        h, w = image.shape[:2]
        self.detector.setInputSize((w, h))
        _, faces = self.detector.detect(image)
        if faces is None or len(faces) == 0:
            return Frame(0, None, "no face in view")
        if len(faces) > 1:
            return Frame(len(faces), None, "more than one face in view")
        face = faces[0]
        if min(face[2], face[3]) < MIN_FACE:
            return Frame(1, None, "move closer to the camera")
        aligned = self.recognizer.alignCrop(image, face)
        feature = self.recognizer.feature(aligned)
        return Frame(1, [float(x) for x in feature.flatten()[:EMBEDDING]], "ok")

    def preview(self, camera: str) -> dict[str, Any]:
        """One downscaled JPEG frame and the detected face boxes, for the setup screen only.

        Nothing is written to disk; the picture goes back to the requesting user's own window.
        """
        image = None
        for frame in self.raw_frames(camera, 1.5):  # let the camera settle its exposure
            image = frame
        if image is None:
            raise ValueError("camera stopped sending pictures")
        h, w = image.shape[:2]
        scale = min(1.0, PREVIEW_WIDTH / w)
        small = self.cv2.resize(image, (int(w * scale), int(h * scale))) if scale < 1 else image
        sh, sw = small.shape[:2]
        self.detector.setInputSize((sw, sh))
        _, faces = self.detector.detect(small)
        boxes = [
            [round(float(v) / d, 4) for v, d in zip(f[:4], (sw, sh, sw, sh), strict=True)]
            for f in (faces if faces is not None else [])
        ]
        ok, jpeg = self.cv2.imencode(".jpg", small, [int(self.cv2.IMWRITE_JPEG_QUALITY), 70])
        if not ok:
            raise ValueError("couldn't read the picture")
        frame = self.analyse(image)
        return {
            "jpeg": base64.b64encode(jpeg.tobytes()).decode(),
            "faces": boxes,
            "ready": frame.embedding is not None,
            "reason": "too dark" if float(image.mean()) < 25 else frame.reason,
        }

    def raw_frames(self, camera: str, seconds: float):
        cap = _open_physical(self.cv2, camera)
        if not cap.isOpened():
            raise ValueError("camera not available")
        try:
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                ok, image = cap.read()
                if not ok:
                    raise ValueError("camera stopped sending pictures")
                yield image
        finally:
            cap.release()

    def frames(self, camera: str, seconds: float, stop: threading.Event | None = None):
        cap = _open_physical(self.cv2, camera)
        if not cap.isOpened():
            raise ValueError("camera not available")
        try:
            end = time.monotonic() + seconds
            while time.monotonic() < end and not (stop and stop.is_set()):
                ok, image = cap.read()
                if not ok:
                    raise ValueError("camera stopped sending pictures")
                mean = float(image.mean())
                if mean < 25:
                    yield Frame(0, None, "too dark")
                    continue
                yield self.analyse(image)
        finally:
            cap.release()


# ---------------------------------------------------------------- service
class FaceService:
    def __init__(self, store: TemplateStore | None = None, vision_factory=Vision) -> None:
        self.store = store or TemplateStore(state_dir())
        self.vision_factory = vision_factory
        self._vision: Vision | None = None
        self.busy = threading.Lock()

    def vision(self) -> Vision:
        if self._vision is None:
            self._vision = self.vision_factory()
        return self._vision

    def handle(self, op: str, a: dict[str, Any]) -> Any:
        if op == "cameras":
            return {"cameras": cameras(), "models": models_status()}
        if op == "models":
            return models_status()
        if op == "download_models":
            return download_models()
        uid = a.get("uid")
        if isinstance(uid, bool) or not isinstance(uid, int) or uid < 0:
            raise ValueError("bad uid")
        if op == "samples":
            return {"samples": self.store.count(uid)}
        if op == "remove":
            self.store.remove(uid)
            return {"samples": 0}
        if not self.busy.acquire(timeout=1):
            raise ValueError("the camera is busy")
        try:
            if op == "preview":
                return self.vision().preview(str(a.get("camera", "")))
            if op == "enroll":
                return self.enroll(uid, str(a.get("camera", "")), a.get("replace") is True)
            if op == "match":
                return self.match(
                    uid,
                    str(a.get("camera", "")),
                    float(a.get("threshold", 0.42)),
                    int(a.get("frames", 1)),
                    float(a.get("seconds", 4)),
                    a.get("test") is True,
                )
        finally:
            self.busy.release()
        raise KeyError("unknown operation")

    def enroll(self, uid: int, camera: str, replace: bool) -> dict[str, Any]:
        """Capture up to 3 good frames over 8 seconds and add their embeddings."""
        new, last = [], "no face in view"
        for frame in self.vision().frames(camera, 8):
            if frame.embedding is None:
                last = frame.reason
                continue
            if all(cosine(frame.embedding, e) < 0.97 for e in new):  # skip near-identical frames
                new.append(frame.embedding)
            if len(new) >= 3:
                break
        if not new:
            raise ValueError(f"couldn't capture your face: {last}")
        samples = [] if replace else self.store.load(uid)
        if len(samples) + len(new) > MAX_SAMPLES:
            samples = samples[len(samples) + len(new) - MAX_SAMPLES :]
        self.store.save(uid, samples + new)
        return {"samples": self.store.count(uid), "added": len(new)}

    def match(self, uid: int, camera: str, threshold: float, need: int, seconds: float, test: bool) -> dict[str, Any]:
        samples = self.store.load(uid)
        if not samples:
            return {"match": False, "reason": "no face enrolled", "score": 0.0}
        good, best, last = 0, 0.0, "no face in view"
        for frame in self.vision().frames(camera, min(max(seconds, 1), 10)):
            if frame.embedding is None:
                last = frame.reason
                continue
            score = best_match(frame.embedding, samples)
            best = max(best, score)
            if score >= threshold:
                good += 1
                if good >= max(1, min(need, 5)):
                    return {"match": True, "reason": "", "score": round(best, 3)}
            else:
                last = "face not recognized"
        return {"match": False, "reason": last, "score": round(best, 3) if test else None}


def serve(service: FaceService, path: str) -> None:
    with contextlib.suppress(FileNotFoundError):
        os.unlink(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.bind(path)
    os.chmod(path, 0o600)  # this service's user and root (nexus-authd) only
    sock.listen(8)

    def one(conn: socket.socket) -> None:
        with conn:
            try:
                req = json.loads(conn.makefile("rb").readline(64 * 1024))
                result = service.handle(str(req.get("op")), req.get("args") or {})
                reply = {"ok": True, "result": result}
            except (ValueError, KeyError, TypeError) as exc:
                reply = {"ok": False, "error": str(exc).strip("'\"")[:200]}
            except Exception:
                log.exception("face operation failed")
                reply = {"ok": False, "error": "camera error"}
            with contextlib.suppress(OSError):
                conn.sendall(json.dumps(reply).encode() + b"\n")

    while True:
        conn, _ = sock.accept()
        threading.Thread(target=one, args=(conn,), daemon=True).start()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexus-face-auth", description="NexusOS face unlock service")
    parser.add_argument("--socket", default=socket_path())
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    storage.ensure_dir(state_dir())
    serve(FaceService(), args.socket)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
