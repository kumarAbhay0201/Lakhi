"""Object storage (S3 compatible, Cloudflare R2): presigned URLs and object housekeeping.

Object keys are always built here from server-side ids, never from client input:
    staging/<user>/<job>/clip-<n>.<ext>
    staging/<user>/<job>/inspiration.<ext>
    users/<user>/videos/<video>.mp4
"""

from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from uuid import UUID

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from .config import get_settings


class StorageNotConfiguredError(RuntimeError):
    """Raised when the S3 settings are incomplete."""


class StorageError(RuntimeError):
    """Raised when storage is reachable but the call failed."""


@dataclass(frozen=True)
class ObjectInfo:
    size_bytes: int
    content_type: str | None


def staging_prefix(user_id: UUID, job_id: UUID) -> str:
    return f"staging/{user_id}/{job_id}/"


def input_key(user_id: UUID, job_id: UUID, *, clip_number: int | None, extension: str) -> str:
    name = "inspiration" if clip_number is None else f"clip-{clip_number}"
    return f"{staging_prefix(user_id, job_id)}{name}{extension}"


def output_key(user_id: UUID, video_id: UUID) -> str:
    return f"users/{user_id}/videos/{video_id}.mp4"


def base_key(user_id: UUID, video_id: UUID) -> str:
    """The clean video (no captions burned in) that the review room plays and Export renders from."""
    return f"users/{user_id}/base/{video_id}.mp4"


@lru_cache
def _client(endpoint: str, region: str, key_id: str, secret: str) -> Any:
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=key_id,
        aws_secret_access_key=secret,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"max_attempts": 3, "mode": "standard"},
            connect_timeout=5,
            read_timeout=15,
        ),
    )


@lru_cache
def _patient_client(endpoint: str, region: str, key_id: str, secret: str) -> Any:
    """For the worker, which moves whole videos. The web API's client gives up after 15 s, which a
    slow home or office upload link can exceed for a single 8 MB part."""
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=key_id,
        aws_secret_access_key=secret,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"max_attempts": 8, "mode": "standard"},
            connect_timeout=15,
            read_timeout=300,
        ),
    )


def get_transfer_client() -> Any:
    s = get_settings()
    if not (s.s3_endpoint_url and s.s3_access_key_id and s.s3_secret_access_key):
        raise StorageNotConfiguredError("Object storage is not configured.")
    return _patient_client(s.s3_endpoint_url, s.s3_region, s.s3_access_key_id, s.s3_secret_access_key)


def get_bucket() -> str:
    bucket = get_settings().s3_bucket
    if not bucket:
        raise StorageNotConfiguredError("S3_BUCKET is not configured.")
    return bucket


def get_client() -> Any:
    s = get_settings()
    if not (s.s3_endpoint_url and s.s3_access_key_id and s.s3_secret_access_key):
        raise StorageNotConfiguredError("Object storage is not configured.")
    return _client(s.s3_endpoint_url, s.s3_region, s.s3_access_key_id, s.s3_secret_access_key)


def presign_upload(key: str, *, content_type: str, size_bytes: int) -> str:
    """A short-lived PUT URL whose signature pins the key, content type and length.

    Pinning Content-Length means a client cannot upload a different size than it
    declared. The API still HEADs the object afterwards and does not rely on this.
    """
    return get_client().generate_presigned_url(
        "put_object",
        Params={
            "Bucket": get_bucket(),
            "Key": key,
            "ContentType": content_type,
            "ContentLength": size_bytes,
        },
        ExpiresIn=get_settings().s3_upload_url_ttl_seconds,
        HttpMethod="PUT",
    )


def presign_download(
    key: str, *, filename: str, inline: bool = False, expires_in: int | None = None
) -> str:
    """A short-lived GET link. `inline` lets a <video> element play it instead of saving it."""
    disposition = "inline" if inline else "attachment"
    return get_client().generate_presigned_url(
        "get_object",
        Params={
            "Bucket": get_bucket(),
            "Key": key,
            "ResponseContentDisposition": f'{disposition}; filename="{filename}"',
        },
        ExpiresIn=expires_in or get_settings().s3_download_url_ttl_seconds,
    )


def head_object(key: str) -> ObjectInfo | None:
    """Object metadata, or None if it does not exist."""
    try:
        response = get_client().head_object(Bucket=get_bucket(), Key=key)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}:
            return None
        raise StorageError("could not read object metadata") from exc
    return ObjectInfo(
        size_bytes=int(response["ContentLength"]), content_type=response.get("ContentType")
    )


def delete_object(key: str) -> None:
    """Delete one object. Deleting a missing key is not an error."""
    try:
        get_client().delete_object(Bucket=get_bucket(), Key=key)
    except ClientError as exc:
        raise StorageError("could not delete object") from exc


def delete_prefix(prefix: str) -> int:
    """Delete every object under a prefix (staging cleanup). Returns the number removed."""
    client, bucket = get_client(), get_bucket()
    removed = 0
    try:
        paginator = client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
            keys = [{"Key": obj["Key"]} for obj in page.get("Contents", [])]
            if keys:
                client.delete_objects(Bucket=bucket, Delete={"Objects": keys, "Quiet": True})
                removed += len(keys)
    except ClientError as exc:
        raise StorageError("could not delete staging objects") from exc
    return removed


def list_objects(prefix: str, *, limit: int = 1000) -> list[dict[str, Any]]:
    """Up to `limit` objects under a prefix as {key, last_modified}."""
    client, bucket = get_client(), get_bucket()
    found: list[dict[str, Any]] = []
    try:
        for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                found.append({"key": obj["Key"], "last_modified": obj["LastModified"]})
                if len(found) >= limit:
                    return found
    except ClientError as exc:
        raise StorageError("could not list objects") from exc
    return found


def bucket_usage(*, max_objects: int) -> dict[str, Any]:
    """Total bytes and object count in the bucket, split into staging and saved videos
    (saved videos are further split into clean videos and finished exports).

    Reads at most `max_objects` listing entries (1000 per request); `truncated` is
    true if the bucket had more, in which case the numbers are a lower bound.
    """
    client, bucket = get_client(), get_bucket()
    totals = {
        "total_bytes": 0, "objects": 0, "staging_bytes": 0, "users_bytes": 0,
        "base_bytes": 0, "exports_bytes": 0,
    }
    truncated = False
    try:
        for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket):
            for obj in page.get("Contents", []):
                if totals["objects"] >= max_objects:
                    truncated = True
                    break
                size = int(obj["Size"])
                totals["objects"] += 1
                totals["total_bytes"] += size
                if obj["Key"].startswith("staging/"):
                    totals["staging_bytes"] += size
                elif obj["Key"].startswith("users/"):
                    totals["users_bytes"] += size
                    if "/base/" in obj["Key"]:
                        totals["base_bytes"] += size
                    elif "/videos/" in obj["Key"]:
                        totals["exports_bytes"] += size
            if truncated:
                break
    except ClientError as exc:
        raise StorageError("could not measure storage") from exc
    return {**totals, "truncated": truncated}
