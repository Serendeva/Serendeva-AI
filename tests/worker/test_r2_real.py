"""Manual check of R2ObjectStore against a REAL bucket (BL-093, G2). Skipped unless R2_REAL_TEST=1.

Use a staging bucket and a token scoped to it. The credentials come from the environment, never from the repo:

    docker run --rm --env-file .env -e R2_REAL_TEST=1 -v "$PWD":/app -w /app python:3.12-slim bash -lc '
      pip install -q -r requirements.txt -r requirements-dev.txt &&
      python -m pytest -q tests/worker/test_r2_real.py'

Every object lives under one random `tmp/r2-real-check/<id>/` prefix and is deleted afterwards.

With the second, read-only assets bucket configured (R2_ASSETS_BUCKET_NAME, R2_ASSETS_ACCESS_KEY_ID,
R2_ASSETS_SECRET_ACCESS_KEY; platform repo: docs/decisions/worker-bucket.md) the last three tests also prove
the credentials: the write credential cannot write to the assets bucket, and the read-only one can read it
but cannot write, delete or touch the worker's bucket. The local rig's S3 server enforces real policies,
so those tests are meaningful there (`pnpm rig:up` in the platform repo creates both buckets and users).
The routing test also needs a third credential that can write the assets bucket, standing in for the API
(R2_SEED_ACCESS_KEY_ID, R2_SEED_SECRET_ACCESS_KEY), to put the file the worker then reads.
"""
from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from botocore.exceptions import ClientError

from shared.exceptions import ImageDownloadError
from worker.adapters.r2.r2_object_store import R2ObjectStore

pytestmark = pytest.mark.skipif(os.environ.get("R2_REAL_TEST") != "1", reason="set R2_REAL_TEST=1 to run against R2")


def _store() -> R2ObjectStore:
    assets = os.environ.get("R2_ASSETS_BUCKET_NAME") or None
    return R2ObjectStore.from_settings(
        endpoint_url=os.environ["R2_ENDPOINT_URL"],
        access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        bucket=os.environ["R2_BUCKET_NAME"],
        region=os.environ.get("R2_REGION", "auto"),
        assets_bucket=assets,
        assets_access_key_id=os.environ.get("R2_ASSETS_ACCESS_KEY_ID") if assets else None,
        assets_secret_access_key=os.environ.get("R2_ASSETS_SECRET_ACCESS_KEY") if assets else None,
    )


needs_assets_bucket = pytest.mark.skipif(
    not os.environ.get("R2_ASSETS_BUCKET_NAME"),
    reason="set R2_ASSETS_BUCKET_NAME to test the two-bucket split",
)


def _denied(call: Any) -> bool:
    """True when a boto3 call is refused by the server's policy."""
    try:
        call()
    except ClientError as error:
        return error.response["Error"]["Code"] in {"AccessDenied", "403", "Forbidden"}
    return False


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


@needs_assets_bucket
def test_the_write_credential_cannot_write_to_the_assets_bucket() -> None:
    store = _store()
    key = f"tmp/r2-real-check/{uuid.uuid4()}/must-not-exist.bin"
    assert _denied(lambda: store._client.put_object(  # noqa: SLF001
        Bucket=os.environ["R2_ASSETS_BUCKET_NAME"], Key=key, Body=b"x"))


@needs_assets_bucket
def test_the_read_only_credential_can_read_the_assets_bucket_but_not_write_or_delete_there() -> None:
    store = _store()
    bucket = os.environ["R2_ASSETS_BUCKET_NAME"]
    key = f"tmp/r2-real-check/{uuid.uuid4()}/must-not-exist.bin"
    store._assets_client.list_objects_v2(Bucket=bucket, MaxKeys=1)  # noqa: SLF001  (allowed: no error)
    assert _denied(lambda: store._assets_client.put_object(Bucket=bucket, Key=key, Body=b"x"))  # noqa: SLF001
    assert _denied(lambda: store._assets_client.delete_object(Bucket=bucket, Key=key))  # noqa: SLF001


@needs_assets_bucket
def test_the_read_only_credential_cannot_touch_the_workers_bucket() -> None:
    store = _store()
    bucket = os.environ["R2_BUCKET_NAME"]
    key = f"tmp/r2-real-check/{uuid.uuid4()}/must-not-exist.bin"
    assert _denied(lambda: store._assets_client.put_object(Bucket=bucket, Key=key, Body=b"x"))  # noqa: SLF001
    assert _denied(lambda: store._assets_client.get_object(Bucket=bucket, Key=key))  # noqa: SLF001


@needs_assets_bucket
@pytest.mark.skipif(
    not (os.environ.get("R2_SEED_ACCESS_KEY_ID") and os.environ.get("R2_SEED_SECRET_ACCESS_KEY")),
    reason="set R2_SEED_ACCESS_KEY_ID and R2_SEED_SECRET_ACCESS_KEY (a credential that can write the assets bucket)",
)
async def test_a_user_file_is_read_through_the_read_only_credential_and_a_result_lands_in_the_workers_bucket() -> None:
    import boto3

    store = _store()
    seed = boto3.client(
        "s3",
        endpoint_url=os.environ["R2_ENDPOINT_URL"],
        aws_access_key_id=os.environ["R2_SEED_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SEED_SECRET_ACCESS_KEY"],
        region_name=os.environ.get("R2_REGION", "auto"),
    )
    assets, own = os.environ["R2_ASSETS_BUCKET_NAME"], os.environ["R2_BUCKET_NAME"]
    folder = f"users/r2-real-check-{uuid.uuid4()}/garments/gar_1"
    original, processed = f"{folder}/original.jpg", f"{folder}/processed.png"
    seed.put_object(Bucket=assets, Key=original, Body=b"photo")
    try:
        assert await store.get_bytes(original) == b"photo"

        await store.put_bytes(processed, b"cutout", "image/png")

        assert seed.get_object(Bucket=own, Key=processed)["Body"].read() == b"cutout"
        with pytest.raises(ClientError) as missing:
            seed.head_object(Bucket=assets, Key=processed)
        assert missing.value.response["Error"]["Code"] in {"404", "NoSuchKey", "NotFound"}
    finally:
        seed.delete_object(Bucket=assets, Key=original)
        seed.delete_object(Bucket=own, Key=processed)
