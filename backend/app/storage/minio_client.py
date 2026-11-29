"""MinIO client and bucket-setup helper."""

from __future__ import annotations

from functools import lru_cache

import boto3
from botocore.client import BaseClient
from botocore.exceptions import ClientError

from app.config import get_settings


@lru_cache(maxsize=1)
def get_minio_client() -> BaseClient:
    """Return a cached boto3 S3 client pointing at MinIO."""
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=f"http{'s' if settings.MINIO_SECURE else ''}://{settings.MINIO_ENDPOINT}",
        aws_access_key_id=settings.MINIO_ACCESS_KEY,
        aws_secret_access_key=settings.MINIO_SECRET_KEY,
        region_name="us-east-1",  # MinIO ignores region but boto3 requires one
    )


def ensure_buckets() -> None:
    """Create the three buckets if they do not exist.  Idempotent."""
    settings = get_settings()
    client = get_minio_client()
    for bucket in (
        settings.MINIO_BUCKET_EVIDENCE,
        settings.MINIO_BUCKET_REPORTS,
        settings.MINIO_BUCKET_IMPORTS,
    ):
        try:
            client.head_bucket(Bucket=bucket)
        except ClientError as exc:
            if exc.response["Error"]["Code"] in ("404", "NoSuchBucket"):
                client.create_bucket(Bucket=bucket)
            else:
                raise
