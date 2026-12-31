"""Limits that keep a public server usable: sign-in attempts, new accounts, and scans per user.

Attempts are counted in Redis, in fixed windows, so every API process shares the same counts.
Scans are counted in the database: active ones from `runs`, daily ones from the audit log,
which keeps its rows when a project is deleted (deleting a project does not give scans back).

| Variable                       | Hosted | Self-hosted | Meaning                                       |
|--------------------------------|--------|-------------|-----------------------------------------------|
| GHOSTQA_LOGIN_FAILURES         | 10     | 10          | wrong passwords per account and address, 15 min |
| GHOSTQA_LOGIN_FAILURES_PER_IP  | 50     | 50          | wrong passwords per address, 15 min           |
| GHOSTQA_SIGNUPS_PER_HOUR       | 5      | 0           | new accounts per address                      |
| GHOSTQA_ACTIVE_SCANS_PER_USER  | 1      | 0           | scans queued or running at once               |
| GHOSTQA_SCANS_PER_DAY          | 5      | 0           | scans started in the last 24 hours            |
| GHOSTQA_MAX_STEPS              | 100    | 0           | steps in one scan                             |

0 means no limit. The public demo has its own limits (demo.py).
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import math
import os
from datetime import timedelta

from fastapi import HTTPException, Request, status
from redis import Redis, RedisError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ghostqa_api.models import AuditLog, Project, Run, User
from ghostqa_api.runs import QUEUED, RUNNING, now
from worker.security.targets import hosted

log = logging.getLogger(__name__)

LOGIN_WINDOW_S = 15 * 60
SIGNUP_WINDOW_S = 3600


def _limit(name: str, hosted_default: int, self_hosted_default: int = 0) -> int:
    value = os.environ.get(name, "").strip()
    return int(value) if value else (hosted_default if hosted() else self_hosted_default)


def client_address(request: Request) -> str:
    """The visitor's address. Behind a proxy, uvicorn fills it in from X-Forwarded-For, but only when
    FORWARDED_ALLOW_IPS says the proxy is trusted. IPv6 users own a whole /64, so that counts as one."""
    host = request.client.host if request.client else "unknown"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    if ip.version == 6:
        return str(ip.ipv4_mapped or ipaddress.ip_network(f"{ip}/64", strict=False).network_address)
    return host


def _too_many(message: str, wait_s: int) -> HTTPException:
    minutes = max(1, math.ceil(wait_s / 60))
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"{message} Try again in {minutes} minute{'s' if minutes > 1 else ''}.",
        headers={"Retry-After": str(max(1, wait_s))},
    )


def _hit(redis: Redis, key: str, limit: int, window_s: int, message: str) -> None:
    """Count one attempt, and refuse it if that goes over the limit."""
    if limit <= 0:
        return
    try:
        pipe = redis.pipeline()  # one transaction, so a counter never exists without an expiry
        pipe.set(key, 0, ex=window_s, nx=True)
        pipe.incr(key)
        pipe.ttl(key)
        _, count, ttl = pipe.execute()
    except RedisError:
        log.warning("Rate limiter unavailable; allowing the request", exc_info=True)
        return
    if count > limit:
        raise _too_many(message, ttl)


# --- signing in and signing up ------------------------------------------------------------------


class LoginAttempt:
    """Counted before the password is checked, so parallel guesses cannot slip through together.

    The tight limit is per account *and* address: someone guessing your password from elsewhere
    is stopped without locking you out."""

    MESSAGE = "Too many sign-in attempts."

    def __init__(self, redis: Redis, address: str, email: str):
        self.redis = redis
        # Hashed, so Redis holds no email addresses.
        who = hashlib.sha256(f"{address}|{email.lower()}".encode()).hexdigest()[:32]
        self.account_key = f"ghostqa:limit:login:{who}"
        self.address_key = f"ghostqa:limit:login-ip:{address}"

    def start(self) -> None:
        _hit(self.redis, self.account_key, _limit("GHOSTQA_LOGIN_FAILURES", 10, 10), LOGIN_WINDOW_S, self.MESSAGE)
        _hit(
            self.redis, self.address_key, _limit("GHOSTQA_LOGIN_FAILURES_PER_IP", 50, 50), LOGIN_WINDOW_S, self.MESSAGE
        )

    def succeeded(self) -> None:
        """A correct password is not a failure: clear the account's count and take back this one."""
        try:
            self.redis.delete(self.account_key)
            if self.redis.exists(self.address_key):
                self.redis.decr(self.address_key)
        except RedisError:
            pass


def check_signup(redis: Redis, address: str) -> None:
    limit = _limit("GHOSTQA_SIGNUPS_PER_HOUR", 5)
    _hit(redis, f"ghostqa:limit:signup:{address}", limit, SIGNUP_WINDOW_S, "Too many new accounts from your network.")


# --- scans --------------------------------------------------------------------------------------


def check_scan(db: Session, user: User, max_steps: int) -> None:
    """Refuse a scan that goes over the user's limits. Call it in the transaction that adds the run."""
    step_limit = _limit("GHOSTQA_MAX_STEPS", 100)
    if step_limit > 0 and max_steps > step_limit:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"A scan can have at most {step_limit} steps on this server.")

    active_limit, daily_limit = _limit("GHOSTQA_ACTIVE_SCANS_PER_USER", 1), _limit("GHOSTQA_SCANS_PER_DAY", 5)
    if active_limit <= 0 and daily_limit <= 0:
        return
    # Lock the user's row until the run is committed, so two requests at once cannot both pass.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())

    if active_limit > 0:
        active = db.scalar(
            select(func.count(Run.id))
            .join(Project)
            .where(Project.user_id == user.id, Run.status.in_((QUEUED, RUNNING)))
        )
        if active >= active_limit:
            what = "a scan" if active == 1 else f"{active} scans"
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"You already have {what} queued or running. Wait for it to finish, or stop it first.",
            )

    if daily_limit > 0:
        started = select(AuditLog.created_at).where(
            AuditLog.user_id == user.id,
            AuditLog.action.like("start\\_%", escape="\\"),
            AuditLog.created_at >= now() - timedelta(days=1),
        )
        if db.scalar(select(func.count()).select_from(started.subquery())) >= daily_limit:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"You have used your {daily_limit} scans for the last 24 hours. Try again later.",
            )
