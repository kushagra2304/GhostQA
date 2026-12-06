"""Shared FastAPI dependencies: the signed-in user, and loading things they own."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis import Redis
from rq import Queue
from sqlalchemy.orm import Session

from ghostqa_api.db import get_db
from ghostqa_api.models import Finding, Project, Run, User
from ghostqa_api.queue import get_queue, get_redis
from ghostqa_api.security import DEMO_SCOPE, read_token_claims
from ghostqa_api.storage import Storage, get_storage

bearer = HTTPBearer(auto_error=False)

DB = Annotated[Session, Depends(get_db)]


def redis_dep() -> Redis:
    return get_redis()


def queue_dep() -> Queue:
    return get_queue()


def storage_dep() -> Storage:
    return get_storage()


RedisDep = Annotated[Redis, Depends(redis_dep)]
QueueDep = Annotated[Queue, Depends(queue_dep)]
StorageDep = Annotated[Storage, Depends(storage_dep)]


def current_user(
    request: Request, db: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> User:
    claims = read_token_claims(creds.credentials) if creds else None
    user = db.get(User, claims[0]) if claims else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in", headers={"WWW-Authenticate": "Bearer"})
    if claims[1] == DEMO_SCOPE and request.method not in ("GET", "HEAD", "OPTIONS"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The public demo is read-only. Sign up to scan your own site.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def not_found(what: str) -> HTTPException:
    # 404 (not 403) for other users' objects, so ids cannot be probed.
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def own_project(db: Session, user: User, project_id: uuid.UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.user_id != user.id:
        raise not_found("Project")
    return project


def own_run(db: Session, user: User, run_id: uuid.UUID) -> Run:
    run = db.get(Run, run_id)
    if run is None or run.project.user_id != user.id:
        raise not_found("Run")
    return run


def own_finding(db: Session, user: User, finding_id: uuid.UUID) -> Finding:
    finding = db.get(Finding, finding_id)
    if finding is None or finding.run.project.user_id != user.id:
        raise not_found("Finding")
    return finding
