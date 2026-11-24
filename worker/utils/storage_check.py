"""A repeatable end-to-end check of whatever object store the worker is configured for (G1/G2).

It drives the real ``ObjectStorePort`` the handlers use, so a pass means the worker's own adapter,
credential and bucket work together: local S3 stand-in, staging R2 or production R2 alike.

Every object it writes lives under one fresh ``tmp/storage-check/<run id>/`` prefix (``tmp/`` is inside
the worker's scope and under the bucket's lifecycle rule), and everything written is deleted at the end,
even when a check fails. Nothing it reports contains credentials, endpoint hosts or object keys beyond
that throwaway prefix.

Run it through ``scripts/verify_object_store.py``.
"""
from __future__ import annotations

import secrets
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from shared.exceptions import ImageDownloadError
from worker.ports.outbound.object_store import ObjectStorePort

CONTENT_TYPE = "application/octet-stream"
# Keys the worker must never write, whatever the credential allows (CONTRACTS_AND_EVENTS.md §6).
REJECTED_KEYS = ("public/storage-check.bin", "garments/storage-check.bin", "users/../public/storage-check.bin",
                 "tmp/../storage-check.bin")


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


class _CheckFailed(Exception):
    """A check's expectation did not hold (as opposed to the store raising)."""


def _describe(error: BaseException) -> str:
    """Error type plus a provider error code if there is one: never the message (it can hold keys)."""
    # botocore's connection errors carry ``response = None``; only a ClientError has a dict here.
    response = getattr(error, "response", None)
    code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
    return f"{type(error).__name__}{f' ({code})' if code else ''}"


async def run_storage_check(store: ObjectStorePort, *, run_id: str | None = None) -> list[CheckResult]:
    """Run every check against ``store``; always cleans up what it wrote. Never raises for a failed check."""
    prefix = f"tmp/storage-check/{run_id or uuid.uuid4().hex}"
    written: set[str] = set()
    results: list[CheckResult] = []

    async def put(key: str, body: bytes) -> None:
        written.add(key)  # recorded before the call: a timed-out upload may still have landed
        await store.put_bytes(key, body, CONTENT_TYPE)

    async def round_trip() -> None:
        key, body = f"{prefix}/round-trip.bin", secrets.token_bytes(4096)
        await put(key, body)
        if await store.get_bytes(key) != body:
            raise _CheckFailed("downloaded bytes differ from the uploaded bytes")

    async def overwrite() -> None:
        # A re-run of a job writes the same key again; the second write must win.
        key, first, second = f"{prefix}/overwrite.bin", secrets.token_bytes(64), secrets.token_bytes(64)
        await put(key, first)
        await put(key, second)
        if await store.get_bytes(key) != second:
            raise _CheckFailed("a rewrite did not replace the earlier content")

    async def delete_then_missing() -> None:
        key = f"{prefix}/delete.bin"
        await put(key, b"to be deleted")
        await store.delete(key)
        try:
            await store.get_bytes(key)
        except ImageDownloadError:
            pass
        else:
            raise _CheckFailed("a deleted object could still be read")
        await store.delete(key)  # deleting twice must be harmless (body photos must always end up gone)

    async def missing_object() -> None:
        try:
            await store.get_bytes(f"{prefix}/never-written.bin")
        except ImageDownloadError:
            return
        raise _CheckFailed("reading a key that was never written did not report it missing")

    async def rejected_prefixes() -> None:
        for key in REJECTED_KEYS:
            try:
                await store.put_bytes(key, b"must not land", CONTENT_TYPE)
            except ValueError as error:
                if key in str(error):
                    raise _CheckFailed("the refusal message echoes the key") from None
                continue
            written.add(key)  # it was accepted: make sure cleanup tries to remove it
            raise _CheckFailed(f"a key outside the worker prefixes was accepted ({key.split('/')[0]}/...)")

    checks: list[tuple[str, Callable[[], Awaitable[None]]]] = [
        ("upload, download and compare", round_trip),
        ("rewrite replaces content", overwrite),
        ("delete, then reported missing, then delete again", delete_then_missing),
        ("never-written object reported missing", missing_object),
        ("keys outside users/, vendors/, tmp/ refused", rejected_prefixes),
    ]
    try:
        for name, check in checks:
            try:
                await check()
            except _CheckFailed as failure:
                results.append(CheckResult(name, False, str(failure)))
            except Exception as error:  # noqa: BLE001 - report every store error as a failed check
                results.append(CheckResult(name, False, _describe(error)))
            else:
                results.append(CheckResult(name, True))
    finally:
        results.append(await _clean_up(store, written))
    return results


async def _clean_up(store: ObjectStorePort, keys: set[str]) -> CheckResult:
    left_behind = 0
    for key in sorted(keys):
        try:
            await store.delete(key)
        except ValueError:
            continue  # a key the adapter refuses was never written through it
        except Exception:  # noqa: BLE001 - keep going: delete as much as possible
            left_behind += 1
    if left_behind:
        return CheckResult("clean up test objects", False, f"{left_behind} object(s) could not be deleted")
    return CheckResult("clean up test objects", True)
