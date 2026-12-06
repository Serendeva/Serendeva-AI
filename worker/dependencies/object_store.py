"""Wires the R2 object store (the only place that picks a concrete ObjectStorePort)."""
from __future__ import annotations

from functools import cache

from shared.exceptions import ConfigurationError
from worker.adapters.r2.r2_object_store import R2ObjectStore
from worker.config import Settings, settings
from worker.ports.outbound.object_store import ObjectStorePort

_REQUIRED = ("R2_ENDPOINT_URL", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME")
_REQUIRED_WITH_ASSETS = ("R2_ASSETS_ACCESS_KEY_ID", "R2_ASSETS_SECRET_ACCESS_KEY")


def build_object_store(config: Settings) -> ObjectStorePort:
    """Build the R2 store from settings, failing at wiring time (not mid-job) when one is empty."""
    for name in _REQUIRED:
        if not getattr(config, name):
            raise ConfigurationError(f"{name} must be set to use the object store")
    assets_bucket = config.R2_ASSETS_BUCKET_NAME or None
    if assets_bucket is not None:
        for name in _REQUIRED_WITH_ASSETS:
            if not getattr(config, name):
                raise ConfigurationError(f"{name} must be set when R2_ASSETS_BUCKET_NAME is set")
        # The point of the split is a read-only user for the assets bucket and a different one for writes.
        if assets_bucket == config.R2_BUCKET_NAME:
            raise ConfigurationError("R2_ASSETS_BUCKET_NAME must differ from R2_BUCKET_NAME")
        if config.R2_ASSETS_ACCESS_KEY_ID == config.R2_ACCESS_KEY_ID:
            raise ConfigurationError("R2_ASSETS_ACCESS_KEY_ID must differ from R2_ACCESS_KEY_ID")
    return R2ObjectStore.from_settings(
        endpoint_url=config.R2_ENDPOINT_URL,
        access_key_id=config.R2_ACCESS_KEY_ID,
        secret_access_key=config.R2_SECRET_ACCESS_KEY,
        bucket=config.R2_BUCKET_NAME,
        region=config.R2_REGION,
        assets_bucket=assets_bucket,
        assets_access_key_id=config.R2_ASSETS_ACCESS_KEY_ID or None,
        assets_secret_access_key=config.R2_ASSETS_SECRET_ACCESS_KEY or None,
    )


@cache
def get_object_store() -> ObjectStorePort:
    """The process-wide store: one S3 client, reused by every job."""
    return build_object_store(settings)
