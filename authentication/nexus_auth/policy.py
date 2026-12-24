"""Per-user authentication policy and the rules that make a method usable.

Invariants (enforced here, not only in the UI):
- the password is always accepted; it cannot be turned off;
- Bluetooth proximity never authenticates: it can only wake the screen, pick the user
  on the sign-in screen, or be a *second* condition for a phone approval;
- a method only counts once it is set up (face enrolled, a phone paired).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any

FACE_THRESHOLD_MIN = 0.30
FACE_THRESHOLD_MAX = 0.70
FACE_THRESHOLD_DEFAULT = 0.42  # cosine similarity for SFace embeddings; OpenCV's reference is 0.363
SESSIONS = ("lock", "login")


@dataclass
class Policy:
    face: bool = False  # off until enrolled
    face_threshold: float = FACE_THRESHOLD_DEFAULT
    face_samples_required: int = 1  # matching frames needed in one attempt
    phone_key: bool = True  # phone approval on (counts once a phone is paired)
    proximity: bool = False  # opt-in, needs a paired phone
    remote_unlock: bool = False  # approve while the phone is not near; needs a paired phone
    lock_screen: bool = True  # offer methods on the lock screen
    sign_in: bool = True  # offer methods on the sign-in screen (SDDM)
    camera: str = ""  # /dev/video* chosen for face unlock

    @property
    def password_fallback(self) -> bool:
        return True

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> Policy:
        policy = cls()
        for f in fields(cls):
            if data and f.name in data:
                setattr(policy, f.name, data[f.name])
        return policy.validated()

    def validated(self) -> Policy:
        for name in ("face", "phone_key", "proximity", "remote_unlock", "lock_screen", "sign_in"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be true or false")
        if isinstance(self.face_threshold, bool) or not isinstance(self.face_threshold, int | float):
            raise ValueError("face_threshold must be a number")
        self.face_threshold = round(min(max(float(self.face_threshold), FACE_THRESHOLD_MIN), FACE_THRESHOLD_MAX), 3)
        if isinstance(self.face_samples_required, bool) or not isinstance(self.face_samples_required, int):
            raise ValueError("face_samples_required must be a whole number")
        self.face_samples_required = min(max(self.face_samples_required, 1), 5)
        if not isinstance(self.camera, str) or (self.camera and not _valid_camera(self.camera)):
            raise ValueError("camera must be a /dev/videoN path")
        return self

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["password_fallback"] = True
        return out

    def update(self, changes: dict[str, Any]) -> Policy:
        known = {f.name for f in fields(self)}
        unknown = set(changes) - known
        if "password_fallback" in changes and changes["password_fallback"] is not True:
            raise ValueError("the password can't be turned off")
        unknown.discard("password_fallback")
        if unknown:
            raise ValueError("unknown setting: " + ", ".join(sorted(unknown)))
        data = self.to_dict()
        data.update({k: v for k, v in changes.items() if k in known})
        return Policy.from_dict(data)


def _valid_camera(path: str) -> bool:
    import re

    return re.fullmatch(r"/dev/video[0-9]{1,3}", path) is not None


@dataclass(frozen=True)
class Enrollment:
    face_samples: int = 0
    phones: int = 0  # active (not revoked) devices
    proximity_phones: int = 0  # active devices that shared a proximity secret


def effective(policy: Policy, enrolled: Enrollment, session: str) -> dict[str, bool]:
    """Which methods can actually be offered for *session* ("lock" or "login")."""
    if session not in SESSIONS:
        raise ValueError("unknown session type")
    offered = policy.lock_screen if session == "lock" else policy.sign_in
    face = offered and policy.face and enrolled.face_samples > 0
    phone = offered and policy.phone_key and enrolled.phones > 0
    return {
        "password": True,
        "face": face,
        "phone_key": phone,
        "remote_unlock": phone and policy.remote_unlock,
        "proximity_wake": policy.proximity and enrolled.proximity_phones > 0,
        "proximity_unlock": False,  # never
    }
