from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any

from app.core.config import settings


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("utf-8")


def _decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def dumps_signed_payload(payload: dict[str, Any]) -> str:
    message = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    signature = hmac.new(settings.api_session_secret.encode("utf-8"), message, hashlib.sha256).digest()
    return f"{_encode(message)}.{_encode(signature)}"


def loads_signed_payload(token: str) -> dict[str, Any] | None:
    try:
        payload_part, signature_part = token.split(".", 1)
        message = _decode(payload_part)
        signature = _decode(signature_part)
    except (ValueError, TypeError, base64.binascii.Error):
        return None

    expected_signature = hmac.new(settings.api_session_secret.encode("utf-8"), message, hashlib.sha256).digest()
    if not hmac.compare_digest(signature, expected_signature):
        return None

    try:
        payload = json.loads(message.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None

    return payload if isinstance(payload, dict) else None
