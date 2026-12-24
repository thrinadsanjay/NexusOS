"""Write the Phone Key protocol test vectors used by the Android unit tests.

Run from the repository root: python3 phone-key/tools/make_vectors.py
The values come from the authd implementation itself (authentication/nexus_auth), so the
app is checked byte for byte against the computer side.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "authentication"))

from nexus_auth import keys, pairing  # noqa: E402
from nexus_auth.challenges import Challenge  # noqa: E402
from nexus_auth.service import proximity_token, request_message  # noqa: E402

secret = bytes(range(32))
offer = {
    "name": 'Pixel 8 "Pro" — Ünïcode ✓',
    "platform": "Android 16",
    "device_key": "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEdevice",
    "approval_key": "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEapprove",
    "proximity_secret": keys.b64e(b"p" * 32),
    "features": ["remote", "proximity"],
}
pc_id = "ab" * 32
data = pairing.transcript("sess-123", pc_id, offer)
challenge = Challenge(
    id="ch-1", pc_id=pc_id, pc_name="nexus-desk", uid=1001, user="alice", device_id="dev-1",
    session="lock", nonce="n0nce", issued_at=1766570000.125, expires_at=1766570060.125,
)  # fmt: skip
qr = {"v": 1, "id": "sess-123", "s": keys.b64e(secret), "fp": pc_id, "pc": "nexus-desk", "u": "alice",
      "h": ["192.168.1.10"], "p": 47820, "e": 1766570300}  # fmt: skip
vectors = {
    "secret": keys.b64e(secret),
    "pc_id": pc_id,
    "offer": offer,
    "transcript": keys.b64e(data),
    "proof": pairing.proof(secret, data),
    "confirm_code": pairing.confirm_code(secret, data),
    "status_proof": pairing.proof(secret, b"status\n" + b"sess-123"),
    "request": {
        "method": "POST",
        "path": "/v1/approve",
        "device": "dev-1",
        "ts": "1766570000.125",
        "nonce": "abcdefghijklmnopqrstuvwx",
        "body": '{"challenge":"ch-1"}',
        "message": keys.b64e(
            request_message(
                "POST", "/v1/approve", "dev-1", "1766570000.125", "abcdefghijklmnopqrstuvwx", b'{"challenge":"ch-1"}'
            )
        ),
    },
    "proximity": {"window": 58885667, "token": proximity_token(secret, 58885667).hex()},
    "challenge": challenge.public(),
    "qr": "nexusos-phonekey:" + keys.b64e(json.dumps(qr).encode()),
}
out = ROOT / "phone-key/android/app/src/test/resources/vectors.json"
out.write_text(json.dumps(vectors, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(out)
