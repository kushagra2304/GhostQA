"""The public demo: anyone can start a scan of BugShop and watch it, without signing up.

Set GHOSTQA_DEMO_URL (e.g. http://bugshop:3000) to turn it on. Visitors get a
read-only token for a shared demo account that owns one project: the demo shop.
They can watch scans and open findings, but cannot create projects, scan other
sites, dismiss findings or file issues (deps.current_user refuses every
non-GET request made with a demo token).

Cost and abuse limits:
- the demo uses the free no-AI crawler by default (GHOSTQA_DEMO_MODEL), with a small step budget;
- one demo scan per mode runs at a time: a second visitor watches the same scan;
- at most GHOSTQA_DEMO_PER_HOUR new scans per hour; after that, visitors see the latest finished one.
"""

from __future__ import annotations

import os
import secrets
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ghostqa_api.deps import DB, QueueDep, RedisDep
from ghostqa_api.models import Credential, Project, Run, User
from ghostqa_api.runs import DONE, QUEUED, RUNNING, now
from ghostqa_api.schemas import RunIn
from ghostqa_api.security import DEMO_SCOPE, create_token, encrypt_secret, hash_password

router = APIRouter(prefix="/demo", tags=["demo"])
DEMO_EMAIL = "demo@ghostqa.invalid"  # .invalid cannot be registered (or receive mail)
DEMO_TOKEN_HOURS = 24


class DemoInfo(BaseModel):
    enabled: bool
    target: str | None = None
    model: str | None = None
    max_steps: int | None = None


class DemoScanIn(BaseModel):
    mode: Literal["qa", "security"] = "qa"


class DemoScanOut(BaseModel):
    run_id: str
    token: str  # read-only, for the demo account
    reused: bool  # joined a scan already running (or the latest one, when the hourly limit is reached)


def _config() -> dict | None:
    url = os.environ.get("GHOSTQA_DEMO_URL", "").strip().rstrip("/")
    if not url:
        return None
    return {
        "url": url,
        "model": os.environ.get("GHOSTQA_DEMO_MODEL", "crawler"),
        "max_steps": int(os.environ.get("GHOSTQA_DEMO_MAX_STEPS", "40")),
        "max_cost": float(os.environ.get("GHOSTQA_DEMO_MAX_COST", "0")),  # the crawler and free models cost $0
        "per_hour": int(os.environ.get("GHOSTQA_DEMO_PER_HOUR", "20")),
        # user A and user B for the access-control check: "email:password,email:password"
        "accounts": [a for a in os.environ.get("GHOSTQA_DEMO_ACCOUNTS", "").split(",") if ":" in a],
    }


def _demo_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if user:
        return user
    user = User(email=DEMO_EMAIL, name="Demo visitor", password_hash=hash_password(secrets.token_urlsafe(32)))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # another visitor created it at the same moment
        db.rollback()
        user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    return user


def _demo_project(db: Session, user: User, cfg: dict) -> Project:
    project = db.scalar(select(Project).where(Project.user_id == user.id, Project.is_demo.is_(True)))
    if project is None:
        project = Project(user_id=user.id, name="BugShop (demo)", base_url=cfg["url"], is_demo=True)
        db.add(project)
    project.base_url = cfg["url"]
    if not project.credentials:
        for label, account in zip(("user A", "user B"), cfg["accounts"][:2], strict=False):
            username, _, password = account.strip().partition(":")
            project.credentials.append(
                Credential(label=label, username=username, password_encrypted=encrypt_secret(password))
            )
    db.commit()
    return project


@router.get("", response_model=DemoInfo)
def demo_info():
    cfg = _config()
    if cfg is None:
        return DemoInfo(enabled=False)
    return DemoInfo(enabled=True, target=cfg["url"], model=cfg["model"], max_steps=cfg["max_steps"])


@router.post("/scan", response_model=DemoScanOut)
def demo_scan(body: DemoScanIn, db: DB, queue: QueueDep, redis: RedisDep):
    from ghostqa_api.routes import _start  # noqa: PLC0415 (routes imports this module's router)

    cfg = _config()
    if cfg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The public demo is not enabled on this server.")
    user = _demo_user(db)
    project = _demo_project(db, user, cfg)
    token = create_token(user.id, scope=DEMO_SCOPE, ttl_hours=DEMO_TOKEN_HOURS)
    mine = select(Run).where(Run.project_id == project.id, Run.mode == body.mode)

    active = db.scalar(mine.where(Run.status.in_((QUEUED, RUNNING))).order_by(Run.created_at.desc()))
    if active:
        return DemoScanOut(run_id=str(active.id), token=token, reused=True)

    hour_ago = now() - timedelta(hours=1)
    recent = db.scalar(select(func.count()).select_from(mine.where(Run.created_at >= hour_ago).subquery()))
    if recent >= cfg["per_hour"]:
        latest = db.scalar(mine.where(Run.status == DONE).order_by(Run.created_at.desc()))
        if latest is None:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "The demo is busy. Try again in a few minutes.")
        return DemoScanOut(run_id=str(latest.id), token=token, reused=True)

    run_in = RunIn(
        mode=body.mode, accept_terms=True, model=cfg["model"], max_steps=cfg["max_steps"], max_cost_usd=cfg["max_cost"]
    )
    run = _start(db, queue, redis, user, project, run_in)
    return DemoScanOut(run_id=str(run.id), token=token, reused=False)
