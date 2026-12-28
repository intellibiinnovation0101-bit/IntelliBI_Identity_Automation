"""Signed identity tokens. Only the identity service holds the Ed25519 private key; applications hold the public key
and can verify but never mint a token. Token = "ibi1." + base64url(JSON payload) + "." + base64url(signature)."""
from __future__ import annotations

import base64
import json
import os
import time
from typing import Any, Dict, Optional

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

PREFIX = "ibi1."


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def load_or_create_private_key(path: str) -> Ed25519PrivateKey:
    """The private key lives in credentials/ (never in the repository or in a log); created once on first start."""
    if os.path.exists(path):
        with open(path, "rb") as f:
            return serialization.load_pem_private_key(f.read(), password=None)  # type: ignore[return-value]
    key = Ed25519PrivateKey.generate()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    return key


def public_pem(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()


def sign(key: Ed25519PrivateKey, payload: Dict[str, Any]) -> str:
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    return PREFIX + _b64(body) + "." + _b64(key.sign(body))


def verify(public_key_pem: str, token: str, *, aud: Optional[str] = None, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """The payload of a genuine, unexpired token (and, when `aud` is given, one issued for that application), else None."""
    try:
        if not token or not token.startswith(PREFIX) or "." not in token[len(PREFIX):]:
            return None
        body_s, sig_s = token[len(PREFIX):].split(".", 1)
        body, sig = _unb64(body_s), _unb64(sig_s)
        pub = serialization.load_pem_public_key(public_key_pem.encode())
        assert isinstance(pub, Ed25519PublicKey)
        pub.verify(sig, body)
        p = json.loads(body)
        if int(p.get("exp", 0)) < int(now if now is not None else time.time()):
            return None
        if aud is not None and p.get("aud") != aud:
            return None
        return p
    except Exception:
        return None
