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
