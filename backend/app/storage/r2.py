"""Cloudflare R2, through its S3-compatible API."""

from typing import Any, BinaryIO

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings
from app.storage.base import (
    Link,
    ObjectMissingError,
    StorageError,
    check_key,
    content_disposition,
    new_key,
)

_MISSING = {"NoSuchKey", "NotFound", "404"}


def create_r2_client(settings: Settings) -> Any:
    return boto3.client(
        "s3",
        endpoint_url=settings.r2_endpoint_url,
        region_name=settings.r2_region,
        aws_access_key_id=settings.r2_access_key_id.get_secret_value(),
        aws_secret_access_key=settings.r2_secret_access_key.get_secret_value(),
        config=Config(
            signature_version="s3v4",
            connect_timeout=5,
            read_timeout=30,
            # Including the first, so that all of them fit in UPLOAD_TIMEOUT_SECONDS.
            retries={"mode": "standard", "total_max_attempts": 3},
            s3={"addressing_style": "path"},
            # Newer SDK versions add checksums that S3-compatible services may not accept.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


class R2Storage:
    provider = "r2"

    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    def _call(self, operation: str, key: str, **options: Any) -> Any:
        try:
            method = getattr(self._client, operation)
            return method(Bucket=self._bucket, Key=check_key(key), **options)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code"))
            if code in _MISSING:
                raise ObjectMissingError("Object not found") from exc
            # The code, such as AccessDenied or NoSuchBucket, but never the message.
            raise StorageError(f"R2 {operation} failed: {code[:40]}") from exc
        except BotoCoreError as exc:
            raise StorageError(f"R2 {operation} failed: {type(exc).__name__}") from exc

    def save(self, key: str, source: BinaryIO, content_type: str) -> None:
        # An upload becomes visible only once it is complete. No ACL: the bucket stays private.
        self._call("put_object", key, Body=source, ContentType=content_type)

    def open(self, key: str) -> BinaryIO:
        return self._call("get_object", key)["Body"]

    def delete(self, key: str) -> None:
        try:
            self._call("delete_object", key)
        except ObjectMissingError:
            pass

    def exists(self, key: str) -> bool:
        try:
            self._call("head_object", key)
        except ObjectMissingError:
            return False
        return True

    def upload_link(self, key: str, content_type: str, size: int, seconds: int) -> Link:
        # Signed with its length, so R2 refuses any other size, and with "only if there is none", so
        # nobody can replace the file after it was checked.
        url = self._client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self._bucket,
                "Key": check_key(key),
                "ContentType": content_type,
                "ContentLength": size,
                "IfNoneMatch": "*",
            },
            ExpiresIn=seconds,
        )
        # Browsers set Content-Length themselves.
        return Link(url, {"Content-Type": content_type, "If-None-Match": "*"})

    def download_link(self, key: str, filename: str, content_type: str, seconds: int) -> Link:
        url = self._client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self._bucket,
                "Key": check_key(key),
                # Always saved, never displayed: the content came from a user.
                "ResponseContentDisposition": content_disposition(filename),
                "ResponseContentType": content_type,
                "ResponseCacheControl": "no-store",
            },
            ExpiresIn=seconds,
        )
        return Link(url, {})

    def read_ending(self, key: str, length: int) -> tuple[int, bytes]:
        answer = self._call("get_object", key, Range=f"bytes=-{length}")
        try:
            with answer["Body"] as body:
                ending = body.read()
        except (BotoCoreError, OSError) as exc:
            raise StorageError(f"R2 get_object failed: {type(exc).__name__}") from exc
        # "bytes 100-199/200". An object shorter than that may come without it.
        total = str(answer.get("ContentRange", "")).rpartition("/")[2]
        return int(total) if total.isdigit() else answer["ContentLength"], ending

    def check(self) -> None:
        # Asking for a missing object needs only the permissions the application has anyway, and
        # unlike a HEAD request it tells a missing object from a missing bucket.
        try:
            self.open(new_key("txt")).close()
        except ObjectMissingError:
            pass
