"""ObjectStorePort backed by Cloudflare R2 through its S3-compatible API (boto3)."""
from __future__ import annotations

import asyncio
from typing import Any

from botocore.exceptions import ClientError

from shared.exceptions import ImageDownloadError, StorageUploadError

# The worker's credential is scoped to these prefixes (CONTRACTS_AND_EVENTS.md §6); public/ is off limits.
ALLOWED_PREFIXES = ("users/", "vendors/", "tmp/")
_MISSING = {"NoSuchKey", "404", "NotFound"}


def _check_key(key: str) -> None:
    if not key.startswith(ALLOWED_PREFIXES) or ".." in key.split("/"):
        # The key itself is not echoed: it embeds user ids.
        raise ValueError("Object key is outside the worker's allowed prefixes")


def _skip_expect_continue(client: Any) -> None:
    """Send uploads without ``Expect: 100-continue`` (local plain-HTTP S3 stand-ins only).

    The local stand-in (adobe/s3mock, Tomcat) answers the expect check with ``HTTP/1.1 100`` and no
    reason phrase; botocore only accepts ``HTTP/1.1 100 Continue``, misreads the reply and drops the
    connection, so every upload fails. Real R2 (https) is left exactly as it is.
    """
    from botocore.handlers import add_expect_header

    client.meta.events.unregister("before-call.s3", add_expect_header)


class R2ObjectStore:
    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    @classmethod
    def from_settings(cls, *, endpoint_url: str, access_key_id: str, secret_access_key: str,
                      bucket: str, region: str = "auto") -> "R2ObjectStore":
        import boto3  # imported lazily: unit tests and the HTTP-only paths never need it

        client = boto3.client("s3", endpoint_url=endpoint_url, aws_access_key_id=access_key_id,
                              aws_secret_access_key=secret_access_key, region_name=region)
        if endpoint_url.startswith("http://"):
            _skip_expect_continue(client)
        return cls(client, bucket)

    async def get_bytes(self, key: str) -> bytes:
        _check_key(key)
        try:
            response = await asyncio.to_thread(self._client.get_object, Bucket=self._bucket, Key=key)
            return await asyncio.to_thread(response["Body"].read)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in _MISSING:
                raise ImageDownloadError("Object not found") from None
            raise

    async def put_bytes(self, key: str, body: bytes, content_type: str) -> None:
        _check_key(key)
        try:
            await asyncio.to_thread(self._client.put_object, Bucket=self._bucket, Key=key,
                                    Body=body, ContentType=content_type)
        except ClientError:
            raise StorageUploadError("Object upload failed") from None

    async def delete(self, key: str) -> None:
        _check_key(key)
        await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=key)
