from __future__ import annotations

import pytest

from shared.exceptions import ConfigurationError
from worker.adapters.r2.r2_object_store import R2ObjectStore
from worker.config import Settings
from worker.dependencies.object_store import build_object_store

CONFIGURED = {
    "R2_ENDPOINT_URL": "https://account.r2.cloudflarestorage.com",
    "R2_ACCESS_KEY_ID": "key-id",
    "R2_SECRET_ACCESS_KEY": "super-secret",
    "R2_BUCKET_NAME": "bucket",
}


def settings(**overrides: str) -> Settings:
    return Settings(_env_file=None, **{**CONFIGURED, **overrides})


def test_builds_an_r2_store_from_complete_settings() -> None:
    assert isinstance(build_object_store(settings()), R2ObjectStore)


@pytest.mark.parametrize(
    "missing", ["R2_ENDPOINT_URL", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME"]
)
def test_missing_credentials_fail_clearly_and_name_only_the_setting(missing: str) -> None:
    with pytest.raises(ConfigurationError) as raised:
        build_object_store(settings(**{missing: ""}))
    assert missing in str(raised.value)
    assert "super-secret" not in str(raised.value)


class _Captured(Exception):
    """Raised from botocore's before-send hook so no request ever leaves the test."""


def _upload_headers(endpoint_url: str) -> dict[str, str]:
    store = R2ObjectStore.from_settings(endpoint_url=endpoint_url, access_key_id="key-id",
                                        secret_access_key="super-secret", bucket="bucket")
    seen: dict[str, str] = {}

    def capture(request, **kwargs) -> None:  # noqa: ANN001, ANN003
        seen.update({name: value.decode() if isinstance(value, bytes) else value
                     for name, value in request.headers.items()})
        raise _Captured

    store._client.meta.events.register("before-send.s3.PutObject", capture)
    with pytest.raises(_Captured):
        store._client.put_object(Bucket="bucket", Key="tmp/x.bin", Body=b"x", ContentType="image/png")
    return seen


def test_a_local_plain_http_store_uploads_without_expect_continue() -> None:
    # adobe/s3mock answers the expect check with "HTTP/1.1 100" (no reason phrase), which botocore misreads.
    assert "Expect" not in _upload_headers("http://localhost:9090")


def test_real_r2_over_https_keeps_botocore_upload_behaviour() -> None:
    assert _upload_headers("https://account.r2.cloudflarestorage.com").get("Expect") == "100-continue"
