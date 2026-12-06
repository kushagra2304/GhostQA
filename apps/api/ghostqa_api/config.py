"""Platform settings from environment variables (defaults match infra/docker-compose.yml on localhost)."""

from __future__ import annotations

import base64
import hashlib
import os
import warnings
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

DEV_SECRET = "dev-only-insecure-secret-change-me-in-production"


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str
    s3_endpoint: str
    s3_access_key: str
    s3_secret_key: str
    s3_bucket: str
    jwt_secret: str
    credentials_key: bytes  # Fernet key for stored test-account passwords
    token_ttl_hours: int
    heartbeat_s: int
    stale_after_s: int  # a running run with no heartbeat for this long is marked failed
    queue_name: str
    dashboard_url: str  # for links in GitHub issues
    public_api_url: str  # signed file links outside the dashboard (GitHub issues)


@lru_cache
def get_settings() -> Settings:
    secret = os.environ.get("GHOSTQA_SECRET", DEV_SECRET)
    if secret == DEV_SECRET:
        warnings.warn("GHOSTQA_SECRET is not set; using an insecure development secret.", stacklevel=2)
    cred_key = (
        os.environ.get("GHOSTQA_CREDENTIALS_KEY")
        or base64.urlsafe_b64encode(hashlib.sha256(f"credentials:{secret}".encode()).digest()).decode()
    )
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "postgresql+psycopg://ghostqa:ghostqa@localhost:5433/ghostqa"),
        redis_url=os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
        s3_endpoint=os.environ.get("S3_ENDPOINT", "http://localhost:9000"),
        s3_access_key=os.environ.get("S3_ACCESS_KEY", "ghostqa"),
        s3_secret_key=os.environ.get("S3_SECRET_KEY", "ghostqa-secret"),
        s3_bucket=os.environ.get("S3_BUCKET", "ghostqa"),
        jwt_secret=secret,
        credentials_key=cred_key.encode(),
        token_ttl_hours=int(os.environ.get("GHOSTQA_TOKEN_TTL_HOURS", "168")),
        heartbeat_s=int(os.environ.get("GHOSTQA_HEARTBEAT_S", "10")),
        stale_after_s=int(os.environ.get("GHOSTQA_STALE_AFTER_S", "45")),
        queue_name=os.environ.get("GHOSTQA_QUEUE", "ghostqa"),
        dashboard_url=os.environ.get("GHOSTQA_DASHBOARD_URL", "http://localhost:3200").rstrip("/"),
        public_api_url=os.environ.get("GHOSTQA_PUBLIC_API_URL", "http://localhost:8100").rstrip("/"),
    )
