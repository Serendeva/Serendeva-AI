"""Wires the R2 object store (the only place that picks a concrete ObjectStorePort)."""
from __future__ import annotations

from functools import cache

from shared.exceptions import ConfigurationError
from worker.adapters.r2.r2_object_store import R2ObjectStore
from worker.config import Settings, settings
from worker.ports.outbound.object_store import ObjectStorePort

_REQUIRED = ("R2_ENDPOINT_URL", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME")


def build_object_store(config: Settings) -> ObjectStorePort:
    """Build the R2 store from settings, failing at wiring time (not mid-job) when one is empty."""
    for name in _REQUIRED:
        if not getattr(config, name):
            raise ConfigurationError(f"{name} must be set to use the object store")
    return R2ObjectStore.from_settings(
        endpoint_url=config.R2_ENDPOINT_URL,
        access_key_id=config.R2_ACCESS_KEY_ID,
        secret_access_key=config.R2_SECRET_ACCESS_KEY,
        bucket=config.R2_BUCKET_NAME,
        region=config.R2_REGION,
    )


@cache
def get_object_store() -> ObjectStorePort:
    """The process-wide store: one S3 client, reused by every job."""
    return build_object_store(settings)
