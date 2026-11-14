"""Manual check of R2ObjectStore against a REAL bucket (BL-093, G2). Skipped unless R2_REAL_TEST=1.

Use a staging bucket and a token scoped to it. The credentials come from the environment, never from the repo:

    docker run --rm --env-file .env -e R2_REAL_TEST=1 -v "$PWD":/app -w /app python:3.12-slim bash -lc '
      pip install -q -r requirements.txt -r requirements-dev.txt &&
      python -m pytest -q tests/worker/test_r2_real.py'

Every object lives under one random `tmp/r2-real-check/<id>/` prefix and is deleted afterwards.
"""
from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator

import pytest
from botocore.exceptions import ClientError

from shared.exceptions import ImageDownloadError
from worker.adapters.r2.r2_object_store import R2ObjectStore

pytestmark = pytest.mark.skipif(os.environ.get("R2_REAL_TEST") != "1", reason="set R2_REAL_TEST=1 to run against R2")


def _store() -> R2ObjectStore:
    return R2ObjectStore.from_settings(
        endpoint_url=os.environ["R2_ENDPOINT_URL"],
        access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        bucket=os.environ["R2_BUCKET_NAME"],
        region=os.environ.get("R2_REGION", "auto"),
    )


@pytest.fixture
async def prefix() -> AsyncIterator[str]:
    base = f"tmp/r2-real-check/{uuid.uuid4()}"
    store = _store()
    yield base
    for name in ("a.bin", "b.bin"):
        await store.delete(f"{base}/{name}")


async def test_an_object_survives_a_round_trip_and_a_rewrite_replaces_it(prefix: str) -> None:
    store, key = _store(), f"{prefix}/a.bin"
    await store.put_bytes(key, b"first", "application/octet-stream")
    assert await store.get_bytes(key) == b"first"
    await store.put_bytes(key, b"second", "application/octet-stream")  # a re-run of a job overwrites
    assert await store.get_bytes(key) == b"second"


async def test_a_deleted_object_is_reported_missing_and_deleting_again_is_harmless(prefix: str) -> None:
    store, key = _store(), f"{prefix}/b.bin"
    await store.put_bytes(key, b"x", "application/octet-stream")
    await store.delete(key)
    with pytest.raises(ImageDownloadError):
        await store.get_bytes(key)
    await store.delete(key)  # a re-run after a partial failure must not raise


@pytest.mark.parametrize("key", ["public/logo.png", "garments/x.jpg", "users/../public/x", "tmp/../x"])
async def test_keys_outside_the_worker_prefixes_never_reach_the_bucket(key: str) -> None:
    store = _store()
    with pytest.raises(ValueError, match="outside the worker's allowed prefixes") as error:
        await store.put_bytes(key, b"x", "application/octet-stream")
    assert key not in str(error.value)  # the key is not echoed


def test_the_credential_cannot_reach_any_other_bucket_in_the_account() -> None:
    """A leaked worker token must not open the account's other buckets (it is scoped to one bucket)."""
    store = _store()
    other = os.environ.get("R2_OTHER_BUCKET")
    if not other:
        pytest.skip("set R2_OTHER_BUCKET to the name of a bucket this token must NOT reach")
    with pytest.raises(ClientError) as error:
        store._client.list_objects_v2(Bucket=other, MaxKeys=1)  # noqa: SLF001
    assert error.value.response["Error"]["Code"] in {"AccessDenied", "403"}
