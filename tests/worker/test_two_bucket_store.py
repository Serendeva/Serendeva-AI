"""The worker's two-bucket object store (platform repo: docs/decisions/worker-bucket.md).

With an assets bucket configured, the worker READS user files from it with a read-only credential, and
every WRITE and DELETE goes to its own bucket. Body photos (`tmp/`) are staged in the worker's own bucket,
so they are read from there.
"""
from __future__ import annotations

import io

import pytest
from botocore.exceptions import ClientError

from shared.exceptions import ConfigurationError, ImageDownloadError
from worker.adapters.r2.r2_object_store import R2ObjectStore
from worker.config import Settings
from worker.dependencies.object_store import build_object_store

ORIGINAL = "users/usr_1/garments/gar_1/original.jpg"
PROCESSED = "users/usr_1/garments/gar_1/processed.png"
BODY_PHOTO = "tmp/body-photos/usr_1/job_1/front.jpg"


class RecordingS3:
    """A fake boto3 client for one bucket: remembers every call and serves a few objects."""

    def __init__(self, objects: dict[str, bytes] | None = None) -> None:
        self.objects = objects or {}
        self.calls: list[tuple[str, str, str]] = []

    def get_object(self, **kw):  # noqa: ANN003, ANN201
        self.calls.append(("get", kw["Bucket"], kw["Key"]))
        if kw["Key"] not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": io.BytesIO(self.objects[kw["Key"]])}

    def put_object(self, **kw):  # noqa: ANN003, ANN201
        self.calls.append(("put", kw["Bucket"], kw["Key"]))

    def delete_object(self, **kw):  # noqa: ANN003, ANN201
        self.calls.append(("delete", kw["Bucket"], kw["Key"]))


def two_bucket_store(
    assets: RecordingS3 | None = None, own: RecordingS3 | None = None
) -> tuple[R2ObjectStore, RecordingS3, RecordingS3]:
    assets, own = assets or RecordingS3(), own or RecordingS3()
    store = R2ObjectStore(own, "worker-bucket", assets_client=assets, assets_bucket="assets-bucket")
    return store, assets, own


async def test_a_user_file_is_read_from_the_assets_bucket_and_never_from_the_workers_own() -> None:
    assets = RecordingS3({ORIGINAL: b"photo"})
    store, _, own = two_bucket_store(assets=assets)

    assert await store.get_bytes(ORIGINAL) == b"photo"

    assert assets.calls == [("get", "assets-bucket", ORIGINAL)]
    assert own.calls == []


async def test_a_body_photo_is_read_from_the_workers_own_bucket() -> None:
    own = RecordingS3({BODY_PHOTO: b"scan"})
    store, assets, _ = two_bucket_store(own=own)

    assert await store.get_bytes(BODY_PHOTO) == b"scan"

    assert own.calls == [("get", "worker-bucket", BODY_PHOTO)]
    assert assets.calls == []


@pytest.mark.parametrize("key", [PROCESSED, BODY_PHOTO, "vendors/v1/catalog/c1/thumb.webp"])
async def test_every_write_goes_to_the_workers_own_bucket_and_never_to_the_assets_bucket(key: str) -> None:
    store, assets, own = two_bucket_store()

    await store.put_bytes(key, b"x", "image/png")

    assert own.calls == [("put", "worker-bucket", key)]
    assert assets.calls == []


@pytest.mark.parametrize("key", [PROCESSED, BODY_PHOTO])
async def test_every_delete_goes_to_the_workers_own_bucket_and_never_to_the_assets_bucket(key: str) -> None:
    store, assets, own = two_bucket_store()

    await store.delete(key)

    assert own.calls == [("delete", "worker-bucket", key)]
    assert assets.calls == []


async def test_a_file_missing_from_the_assets_bucket_is_reported_as_missing() -> None:
    store, _, _ = two_bucket_store()

    with pytest.raises(ImageDownloadError):
        await store.get_bytes(ORIGINAL)


async def test_without_an_assets_bucket_everything_uses_the_one_bucket_as_before() -> None:
    own = RecordingS3({ORIGINAL: b"photo"})
    store = R2ObjectStore(own, "only-bucket")

    assert await store.get_bytes(ORIGINAL) == b"photo"
    await store.put_bytes(PROCESSED, b"x", "image/png")

    assert own.calls == [("get", "only-bucket", ORIGINAL), ("put", "only-bucket", PROCESSED)]


def test_an_assets_client_without_its_bucket_is_refused() -> None:
    with pytest.raises(ValueError):
        R2ObjectStore(RecordingS3(), "worker-bucket", assets_client=RecordingS3())


# --- wiring ---------------------------------------------------------------------------------------------

ONE_BUCKET = {
    "R2_ENDPOINT_URL": "https://account.r2.cloudflarestorage.com",
    "R2_ACCESS_KEY_ID": "write-key",
    "R2_SECRET_ACCESS_KEY": "write-secret",
    "R2_BUCKET_NAME": "worker-bucket",
}
ASSETS = {
    "R2_ASSETS_BUCKET_NAME": "assets-bucket",
    "R2_ASSETS_ACCESS_KEY_ID": "read-key",
    "R2_ASSETS_SECRET_ACCESS_KEY": "read-secret",
}


def settings(**overrides: str) -> Settings:
    return Settings(_env_file=None, **{**ONE_BUCKET, **overrides})


def test_the_assets_settings_build_a_store_that_reads_from_the_assets_bucket() -> None:
    store = build_object_store(settings(**ASSETS))

    assert isinstance(store, R2ObjectStore)
    assert store._assets_bucket == "assets-bucket"  # noqa: SLF001
    assert store._bucket == "worker-bucket"  # noqa: SLF001


def test_no_assets_settings_means_one_bucket() -> None:
    store = build_object_store(settings())

    assert store._assets_bucket is None  # noqa: SLF001


@pytest.mark.parametrize("missing", ["R2_ASSETS_ACCESS_KEY_ID", "R2_ASSETS_SECRET_ACCESS_KEY"])
def test_an_assets_bucket_without_its_credential_fails_clearly_and_leaks_nothing(missing: str) -> None:
    with pytest.raises(ConfigurationError) as raised:
        build_object_store(settings(**{**ASSETS, missing: ""}))

    assert missing in str(raised.value)
    assert "read-secret" not in str(raised.value)
    assert "write-secret" not in str(raised.value)


def test_the_same_credential_for_both_buckets_is_refused_so_the_read_only_user_is_real() -> None:
    with pytest.raises(ConfigurationError) as raised:
        build_object_store(settings(**{**ASSETS, "R2_ASSETS_ACCESS_KEY_ID": "write-key"}))

    assert "R2_ASSETS_ACCESS_KEY_ID" in str(raised.value)


def test_the_same_bucket_name_for_both_is_refused() -> None:
    with pytest.raises(ConfigurationError) as raised:
        build_object_store(settings(**{**ASSETS, "R2_ASSETS_BUCKET_NAME": "worker-bucket"}))

    assert "R2_ASSETS_BUCKET_NAME" in str(raised.value)
