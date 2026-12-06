"""The storage check, run against the REAL R2 adapter on top of an in-memory S3 client. Offline."""
from __future__ import annotations

import importlib.util
import io
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from shared.exceptions import ImageDownloadError
from worker.adapters.r2.r2_object_store import R2ObjectStore
from worker.utils.storage_check import REJECTED_KEYS, run_storage_check

ROOT = Path(__file__).resolve().parents[2]


def client_error(code: str, operation: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": f"secret detail users/u1/x {code}"}}, operation)


class FakeS3:
    """The three boto3 S3 calls the adapter makes, backed by a dict."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.puts: list[str] = []

    def get_object(self, *, Bucket: str, Key: str) -> dict:  # noqa: N803 - boto3's keyword names
        if Key not in self.objects:
            raise client_error("NoSuchKey", "GetObject")
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:  # noqa: N803
        self.puts.append(Key)
        self.objects[Key] = Body

    def delete_object(self, *, Bucket: str, Key: str) -> None:  # noqa: N803
        self.objects.pop(Key, None)


def summary(results) -> dict[str, bool]:  # noqa: ANN001
    return {r.name: r.passed for r in results}


async def test_a_working_store_passes_every_check_and_is_left_empty() -> None:
    s3 = FakeS3()
    results = await run_storage_check(R2ObjectStore(s3, "bucket"), run_id="run1")
    assert all(summary(results).values()), results
    assert len(results) == 6  # five checks plus clean-up
    assert s3.objects == {}  # nothing left behind
    assert all(key.startswith("tmp/storage-check/run1/") for key in s3.puts)


async def test_a_store_returning_wrong_bytes_fails_the_round_trip_but_still_cleans_up() -> None:
    class Stale(FakeS3):
        def get_object(self, *, Bucket: str, Key: str) -> dict:  # noqa: N803
            response = super().get_object(Bucket=Bucket, Key=Key)
            return {"Body": io.BytesIO(b"stale")} if Key.endswith("round-trip.bin") else response

    s3 = Stale()
    results = summary(await run_storage_check(R2ObjectStore(s3, "bucket")))
    assert results["upload, download and compare"] is False
    assert results["rewrite replaces content"] is True  # one failure does not stop the others
    assert results["clean up test objects"] is True and s3.objects == {}


async def test_a_delete_that_does_not_delete_is_caught() -> None:
    class Sticky(FakeS3):
        def delete_object(self, *, Bucket: str, Key: str) -> None:  # noqa: N803
            pass

    results = summary(await run_storage_check(R2ObjectStore(Sticky(), "bucket")))
    assert results["delete, then reported missing, then delete again"] is False
    assert results["clean up test objects"] is True  # deletes "succeed"; the check above is what catches it


async def test_a_store_without_the_prefix_guard_fails_and_its_stray_objects_are_removed() -> None:
    class Unguarded:
        """An ObjectStorePort that forgot the worker's prefix rule."""

        def __init__(self) -> None:
            self.objects: dict[str, bytes] = {}

        async def get_bytes(self, key: str) -> bytes:
            if key not in self.objects:
                raise ImageDownloadError("missing")
            return self.objects[key]

        async def put_bytes(self, key: str, body: bytes, content_type: str) -> None:
            self.objects[key] = body

        async def delete(self, key: str) -> None:
            self.objects.pop(key, None)

    store = Unguarded()
    results = summary(await run_storage_check(store))
    assert results["keys outside users/, vendors/, tmp/ refused"] is False
    assert store.objects == {}  # the accepted out-of-scope object was cleaned up too


async def test_provider_errors_are_reported_by_type_and_code_without_the_message() -> None:
    class Denied(FakeS3):
        def put_object(self, **kwargs) -> None:  # noqa: ANN003
            raise client_error("AccessDenied", "PutObject")

    results = await run_storage_check(R2ObjectStore(Denied(), "bucket"))
    round_trip = next(r for r in results if r.name == "upload, download and compare")
    assert not round_trip.passed
    assert "StorageUploadError" in round_trip.detail  # the adapter's own wrapping of the upload failure
    assert all("users/u1" not in r.detail and "secret" not in r.detail for r in results)


async def test_a_dropped_connection_is_reported_as_a_failed_check_not_a_crash() -> None:
    # Seen against a local S3 stand-in: botocore raises ConnectionClosedError, whose `response` is None.
    from botocore.exceptions import ConnectionClosedError

    class Dropping(FakeS3):
        def put_object(self, **kwargs) -> None:  # noqa: ANN003
            raise ConnectionClosedError(endpoint_url="http://localhost:9090/bucket/key")

    results = await run_storage_check(R2ObjectStore(Dropping(), "bucket"))
    round_trip = next(r for r in results if r.name == "upload, download and compare")
    assert not round_trip.passed and "ConnectionClosedError" in round_trip.detail
    assert "localhost" not in round_trip.detail  # the endpoint is never echoed
    assert results[-1].name == "clean up test objects"


async def test_every_rejected_key_is_actually_outside_the_worker_scope() -> None:
    store = R2ObjectStore(FakeS3(), "bucket")
    for key in REJECTED_KEYS:
        with pytest.raises(ValueError):
            await store.put_bytes(key, b"x", "application/octet-stream")


# ── the command ──────────────────────────────────────────────────────────────

def load_command():  # noqa: ANN201
    spec = importlib.util.spec_from_file_location("verify_object_store", ROOT / "scripts/verify_object_store.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def test_the_command_exits_2_and_names_only_the_missing_setting(monkeypatch, capsys) -> None:  # noqa: ANN001
    for name in ("R2_ENDPOINT_URL", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "do-not-print-me")
    assert load_command().main() == 2
    out = capsys.readouterr().out
    assert "R2_ENDPOINT_URL" in out and "do-not-print-me" not in out


def test_the_command_exits_0_when_every_check_passes(monkeypatch, capsys) -> None:  # noqa: ANN001
    command = load_command()
    monkeypatch.setattr(command, "build_object_store", lambda settings: R2ObjectStore(FakeS3(), "bucket"))
    assert command.main() == 0
    assert "6/6 checks passed" in capsys.readouterr().out


def test_the_command_exits_1_when_a_check_fails(monkeypatch) -> None:  # noqa: ANN001
    class Sticky(FakeS3):
        def delete_object(self, *, Bucket: str, Key: str) -> None:  # noqa: N803
            pass

    command = load_command()
    monkeypatch.setattr(command, "build_object_store", lambda settings: R2ObjectStore(Sticky(), "bucket"))
    assert command.main() == 1
