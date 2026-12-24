"""Public-key handling for phones: P-256 keys from the Android Keystore, ECDSA/SHA-256 signatures."""

from __future__ import annotations

import base64
import hashlib

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64d(text: str, limit: int = 4096) -> bytes:
    if not isinstance(text, str) or len(text) > limit:
        raise ValueError("bad encoding")
    padded = text + "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(padded.replace("+", "-").replace("/", "_"))


def b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def load_public_key(spki_b64: str) -> ec.EllipticCurvePublicKey:
    """Accept only an uncompressed/compressed P-256 key in SubjectPublicKeyInfo form."""
    key = serialization.load_der_public_key(b64d(spki_b64))
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError("only P-256 keys are accepted")
    return key


def normalize_public_key(spki_b64: str) -> str:
    key = load_public_key(spki_b64)
    return b64e(key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))


def fingerprint(spki_b64: str) -> str:
    der = b64d(normalize_public_key(spki_b64))
    return hashlib.sha256(der).hexdigest()


def verify(spki_b64: str, message: bytes, signature_b64: str) -> bool:
    """ECDSA P-256 with SHA-256, DER-encoded signature (Android's SHA256withECDSA)."""
    try:
        load_public_key(spki_b64).verify(b64d(signature_b64, 256), message, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True
