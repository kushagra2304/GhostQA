"""Object storage for run artifacts (screenshots, video, HAR, reports).

S3 API: RustFS locally (infra/docker-compose.yml), Google Cloud Storage or S3 in
production. Keys look like runs/<run-id>/screenshots/step-001.jpg.
"""

from __future__ import annotations

import mimetypes
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from ghostqa_api.config import get_settings

mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("application/json", ".har")
mimetypes.add_type("text/markdown", ".md")


def _guess(key: str) -> str:
    return mimetypes.guess_type(key)[0] or "application/octet-stream"


class Storage(Protocol):
    def put_bytes(self, key: str, data: bytes, content_type: str | None = None) -> str: ...
    def put_file(self, key: str, path: Path) -> str: ...
    def get_bytes(self, key: str) -> bytes: ...
    def get_range(self, key: str, start: int, end: int) -> bytes: ...
    def head(self, key: str) -> tuple[int, str]: ...  # (size, content type)
    def url(self, key: str, expires_s: int = 3600) -> str: ...
    def delete_prefix(self, prefix: str) -> int: ...  # how many files were deleted
    def run_ids(self) -> list[str]: ...  # every run that has files
    def newest(self, prefix: str) -> datetime | None: ...  # when the last file was written


class S3Storage:
    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str):
        import boto3
        from botocore.config import Config

        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="us-east-1",
            config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 3}),
        )
        self._ensure_bucket()

    def _ensure_bucket(self) -> None:
        from botocore.exceptions import ClientError

        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError:
            self.client.create_bucket(Bucket=self.bucket)

    def put_bytes(self, key: str, data: bytes, content_type: str | None = None) -> str:
        ctype = content_type or mimetypes.guess_type(key)[0] or "application/octet-stream"
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=ctype)
        return key

    def put_file(self, key: str, path: Path) -> str:
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.client.upload_file(str(path), self.bucket, key, ExtraArgs={"ContentType": ctype})
        return key

    def get_bytes(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def get_range(self, key: str, start: int, end: int) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key, Range=f"bytes={start}-{end}")["Body"].read()

    def head(self, key: str) -> tuple[int, str]:
        meta = self.client.head_object(Bucket=self.bucket, Key=key)
        return meta["ContentLength"], meta.get("ContentType") or _guess(key)

    def url(self, key: str, expires_s: int = 3600) -> str:
        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=expires_s
        )

    def _objects(self, prefix: str):
        for page in self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix):
            yield from page.get("Contents", [])

    def delete_prefix(self, prefix: str) -> int:
        if not prefix.strip("/"):
            raise ValueError("refusing to delete everything")
        keys = [o["Key"] for o in self._objects(prefix)]  # list first: do not page through a changing list
        for key in keys:  # one by one: S3-compatible servers differ in how they handle bulk deletes
            self.client.delete_object(Bucket=self.bucket, Key=key)
        return len(keys)

    def run_ids(self) -> list[str]:
        pages = self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix="runs/", Delimiter="/")
        return [p["Prefix"].split("/")[1] for page in pages for p in page.get("CommonPrefixes", [])]

    def newest(self, prefix: str) -> datetime | None:
        return max((o["LastModified"] for o in self._objects(prefix)), default=None)


class MemoryStorage:
    """For tests."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.written: dict[str, datetime] = {}

    def put_bytes(self, key: str, data: bytes, content_type: str | None = None) -> str:
        self.objects[key] = data
        self.written[key] = datetime.now(UTC)
        return key

    def put_file(self, key: str, path: Path) -> str:
        return self.put_bytes(key, path.read_bytes())

    def get_bytes(self, key: str) -> bytes:
        return self.objects[key]

    def get_range(self, key: str, start: int, end: int) -> bytes:
        return self.objects[key][start : end + 1]

    def head(self, key: str) -> tuple[int, str]:
        return len(self.objects[key]), _guess(key)

    def url(self, key: str, expires_s: int = 3600) -> str:
        return f"memory://{key}"

    def delete_prefix(self, prefix: str) -> int:
        keys = [k for k in self.objects if k.startswith(prefix)]
        for key in keys:
            del self.objects[key], self.written[key]
        return len(keys)

    def run_ids(self) -> list[str]:
        return sorted({k.split("/")[1] for k in self.objects if k.startswith("runs/")})

    def newest(self, prefix: str) -> datetime | None:
        return max((t for k, t in self.written.items() if k.startswith(prefix)), default=None)


@lru_cache
def get_storage() -> Storage:
    s = get_settings()
    return S3Storage(s.s3_endpoint, s.s3_access_key, s.s3_secret_key, s.s3_bucket)
