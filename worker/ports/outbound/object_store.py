"""Outbound port — the worker's own access to Cloudflare R2 (CONTRACTS_AND_EVENTS.md §6).

Assets are addressed by object key, never by URL. The adapter refuses keys outside the prefixes the
worker's credential is scoped to.
"""
from typing import Protocol


class ObjectStorePort(Protocol):
    async def get_bytes(self, key: str) -> bytes:
        """Raises ImageDownloadError when the object does not exist."""
        ...

    async def put_bytes(self, key: str, body: bytes, content_type: str) -> None: ...

    async def delete(self, key: str) -> None:
        """Idempotent: deleting a missing key succeeds (body photos must always end up gone)."""
        ...
