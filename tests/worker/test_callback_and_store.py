from __future__ import annotations

import hashlib
import hmac

import httpx
import pytest

from worker.adapters.platform_callback.client import PlatformCallbackClient, sign
from worker.adapters.r2.r2_object_store import R2ObjectStore


def test_signature_matches_the_platform_guard_construction() -> None:
    # InternalCallbackGuard: hex(HMAC-SHA256(secret, `${timestamp}.${rawBody}`))
    expected = hmac.new(b"s3cret", b"1700000000.{\"a\":1}", hashlib.sha256).hexdigest()
    assert sign("s3cret", "1700000000", b'{"a":1}') == expected


async def test_callback_posts_signed_exact_bytes_to_the_internal_route() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["body"], seen["headers"] = str(request.url), request.content, request.headers
        return httpx.Response(200, json={"success": True})

    client = PlatformCallbackClient(
        base_url="http://api:3001/", secret="s3cret", clock=lambda: 1700000000,
        http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    assert await client.send({"jobId": "job_1", "status": "COMPLETED"}) == 200
    assert seen["url"] == "http://api:3001/internal/jobs/job_1/callback"  # outside /api/v1
    assert seen["headers"]["x-serendeva-timestamp"] == "1700000000"
    assert seen["headers"]["x-serendeva-signature"] == sign("s3cret", "1700000000", seen["body"])


def test_callback_refuses_an_empty_secret() -> None:
    with pytest.raises(ValueError):
        PlatformCallbackClient(base_url="http://x", secret="")


class FakeS3:
    def __init__(self) -> None:
        self.calls: list = []

    def put_object(self, **kw):  # noqa: ANN003, ANN201
        self.calls.append(("put", kw["Key"]))

    def delete_object(self, **kw):  # noqa: ANN003, ANN201
        self.calls.append(("delete", kw["Key"]))


@pytest.mark.parametrize("key", ["public/logo.png", "garments/x.png", "users/../public/x", "../etc/passwd"])
async def test_object_store_refuses_keys_outside_its_scoped_prefixes(key: str) -> None:
    store = R2ObjectStore(FakeS3(), "bucket")
    with pytest.raises(ValueError) as raised:
        await store.put_bytes(key, b"x", "image/png")
    assert key not in str(raised.value)


async def test_object_store_allows_the_documented_prefixes() -> None:
    fake = FakeS3()
    store = R2ObjectStore(fake, "bucket")
    for key in (
        "users/usr_1/garments/gar_1/processed.png",
        "vendors/v/catalog/c/thumb.webp",
        "tmp/body-photos/u/j/front.jpg",
    ):
        await store.put_bytes(key, b"x", "image/png")
        await store.delete(key)
    assert len(fake.calls) == 6
