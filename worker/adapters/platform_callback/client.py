"""Signed fallback callback to the core backend (CONTRACTS_AND_EVENTS.md §4.4).

Secondary channel only: the BullMQ return value is the primary one, and the platform's result handler
is idempotent, so sending both can never apply a result twice.

    signature = hex(HMAC-SHA256(key=INTERNAL_SERVICE_SECRET, message=f"{timestamp}.{raw_body}"))

The signature covers the exact bytes sent, so the body is serialised once and those bytes are posted.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Callable

import httpx

MAX_BODY_BYTES = 1024 * 1024  # the platform rejects larger bodies


def sign(secret: str, timestamp: str, raw_body: bytes) -> str:
    return hmac.new(secret.encode(), timestamp.encode() + b"." + raw_body, hashlib.sha256).hexdigest()


class PlatformCallbackClient:
    def __init__(self, *, base_url: str, secret: str, http: httpx.AsyncClient | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        if not secret:
            # An empty key would be a publicly known HMAC construction anyone could forge.
            raise ValueError("INTERNAL_SERVICE_SECRET must be set to use the callback")
        self._base_url = base_url.rstrip("/")
        self._secret = secret
        self._http = http or httpx.AsyncClient(timeout=10)
        self._clock = clock

    async def send(self, envelope: dict[str, object]) -> int:
        """POST a result envelope to /internal/jobs/:jobId/callback; returns the HTTP status."""
        raw = json.dumps(envelope, separators=(",", ":"), allow_nan=False).encode()
        if len(raw) > MAX_BODY_BYTES:
            raise ValueError("Callback body exceeds 1 MB")
        timestamp = str(int(self._clock()))
        # The route sits outside the platform's /api/v1 prefix (main.ts excludes internal/jobs/*).
        response = await self._http.post(
            f"{self._base_url}/internal/jobs/{envelope['jobId']}/callback",
            content=raw,
            headers={
                "content-type": "application/json",
                "x-serendeva-timestamp": timestamp,
                "x-serendeva-signature": sign(self._secret, timestamp, raw),
            },
        )
        return response.status_code
