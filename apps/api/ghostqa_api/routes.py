"""API routes: auth, projects, test accounts, runs, findings."""

from __future__ import annotations

import os
import uuid

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ghostqa_api import events
from ghostqa_api.deps import (
    DB,
    CurrentUser,
    QueueDep,
    RedisDep,
    StorageDep,
    not_found,
    own_finding,
    own_project,
    own_run,
)
from ghostqa_api.files import signed_url
from ghostqa_api.models import AuditLog, Credential, Finding, Project, Run, Step, User
from ghostqa_api.queue import enqueue_run
from ghostqa_api.report import report_markdown
from ghostqa_api.runs import FINISHED, QUEUED, RUNNING, STOPPED, now, transition
from ghostqa_api.schemas import (
    ArtifactOut,
    CredentialIn,
    CredentialOut,
    FindingOut,
    FindingPatch,
    LoginIn,
    ProjectIn,
    ProjectOut,
    ProjectPatch,
    RegisterIn,
    RunFilesOut,
    RunIn,
    RunOut,
    StepOut,
    TokenOut,
    UserOut,
    VerificationOut,
    VerifyIn,
)
from ghostqa_api.security import create_token, encrypt_secret, hash_password, verify_password
from ghostqa_api.verification import check_dns, check_file, instructions, new_token, security_allowed
from worker.security.targets import is_local_target

router = APIRouter()

DEFAULT_MODEL = os.environ.get("GHOSTQA_MODEL", "nvidia/nemotron-3.5-super-vl:free")


# --- auth -------------------------------------------------------------------------


@router.post("/auth/register", response_model=TokenOut, status_code=201, tags=["auth"])
def register(body: RegisterIn, db: DB):
    user = User(email=body.email.lower(), name=body.name, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists") from None
    return TokenOut(access_token=create_token(user.id))


@router.post("/auth/login", response_model=TokenOut, tags=["auth"])
def login(body: LoginIn, db: DB):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return TokenOut(access_token=create_token(user.id))


@router.get("/auth/me", response_model=UserOut, tags=["auth"])
def me(user: CurrentUser):
    return user


# --- projects ---------------------------------------------------------------------


@router.post("/projects", response_model=ProjectOut, status_code=201, tags=["projects"])
def create_project(body: ProjectIn, db: DB, user: CurrentUser):
    project = Project(user_id=user.id, name=body.name, base_url=body.base_url)
    db.add(project)
    db.commit()
    return project


@router.get("/projects", response_model=list[ProjectOut], tags=["projects"])
def list_projects(db: DB, user: CurrentUser):
    return db.scalars(select(Project).where(Project.user_id == user.id).order_by(Project.created_at.desc())).all()


@router.get("/projects/{project_id}", response_model=ProjectOut, tags=["projects"])
def get_project(project_id: uuid.UUID, db: DB, user: CurrentUser):
    return own_project(db, user, project_id)


@router.patch("/projects/{project_id}", response_model=ProjectOut, tags=["projects"])
def update_project(project_id: uuid.UUID, body: ProjectPatch, db: DB, user: CurrentUser):
    project = own_project(db, user, project_id)
    if body.name is not None:
        project.name = body.name
    if body.base_url is not None and body.base_url != project.base_url:
        project.base_url = body.base_url
        project.verified, project.verified_at = False, None  # a new domain must be verified again
    db.commit()
    return project


@router.delete("/projects/{project_id}", status_code=204, tags=["projects"])
def delete_project(project_id: uuid.UUID, db: DB, user: CurrentUser):
    project = own_project(db, user, project_id)
    if any(r.status in (QUEUED, RUNNING) for r in project.runs):
        raise HTTPException(status.HTTP_409_CONFLICT, "Stop this project's active scans first")
    db.delete(project)
    db.commit()
    return Response(status_code=204)


# --- ownership verification (safety rule R1) ---------------------------------------


def _verification(project: Project) -> VerificationOut:
    local = is_local_target(project.base_url)
    info = instructions(project.base_url, project.verification_token) if project.verification_token else None
    return VerificationOut(
        verified=project.verified,
        verified_at=project.verified_at,
        local_target=local,
        security_allowed=security_allowed(project.base_url, project.verified),
        dns_name=info.dns_name if info else None,
        dns_value=info.dns_value if info else None,
        file_url=info.file_url if info else None,
        file_content=info.file_content if info else None,
    )


@router.get("/projects/{project_id}/verification", response_model=VerificationOut, tags=["projects"])
def get_verification(project_id: uuid.UUID, db: DB, user: CurrentUser):
    """How to prove ownership. Creates the project's token the first time."""
    project = own_project(db, user, project_id)
    if not project.verification_token and not is_local_target(project.base_url):
        project.verification_token = new_token()
        db.commit()
    return _verification(project)


@router.post("/projects/{project_id}/verify", response_model=VerificationOut, tags=["projects"])
def verify_project(project_id: uuid.UUID, body: VerifyIn, db: DB, user: CurrentUser):
    project = own_project(db, user, project_id)
    if is_local_target(project.base_url):
        return _verification(project)  # nothing to prove for your own machine
    if not project.verification_token:
        raise HTTPException(status.HTTP_409_CONFLICT, "Get the verification instructions first")
    info = instructions(project.base_url, project.verification_token)
    if body.method == "dns":
        ok, detail = check_dns(info.host, project.verification_token)
    else:
        ok, detail = check_file(info.file_url, project.verification_token)
    db.add(
        AuditLog(
            user_id=user.id,
            project_id=project.id,
            action=f"verify_{body.method}_{'ok' if ok else 'failed'}",
            target_url=project.base_url,
        )
    )
    if ok:
        project.verified, project.verified_at = True, now()
    db.commit()
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Not verified yet: {detail}")
    return _verification(project)


# --- test accounts ----------------------------------------------------------------


@router.post("/projects/{project_id}/credentials", response_model=CredentialOut, status_code=201, tags=["projects"])
def add_credential(project_id: uuid.UUID, body: CredentialIn, db: DB, user: CurrentUser):
    project = own_project(db, user, project_id)
    cred = Credential(
        project_id=project.id,
        label=body.label,
        username=body.username,
        password_encrypted=encrypt_secret(body.password),
    )
    db.add(cred)
    db.commit()
    return cred


@router.get("/projects/{project_id}/credentials", response_model=list[CredentialOut], tags=["projects"])
def list_credentials(project_id: uuid.UUID, db: DB, user: CurrentUser):
    return own_project(db, user, project_id).credentials


@router.delete("/projects/{project_id}/credentials/{credential_id}", status_code=204, tags=["projects"])
def delete_credential(project_id: uuid.UUID, credential_id: uuid.UUID, db: DB, user: CurrentUser):
    project = own_project(db, user, project_id)
    cred = db.get(Credential, credential_id)
    if cred is None or cred.project_id != project.id:
        raise not_found("Credential")
    db.delete(cred)
    db.commit()
    return Response(status_code=204)


# --- runs -------------------------------------------------------------------------


def _start(db, queue, redis, user: User, project: Project, body: RunIn, retry_of: uuid.UUID | None = None) -> Run:
    if body.mode == "security":
        # Safety rule R1: only on sites the user has proven they own (local targets are exempt).
        if not security_allowed(project.base_url, project.verified):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Security scans need proof that you own this site. Verify the domain first "
                "(DNS TXT record or .well-known file).",
            )
        # Safety rule R8: the user confirms the terms of use for every security scan.
        if not body.accept_terms:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Confirm that you own this site or have written permission to test it.",
            )
    run = Run(
        project_id=project.id,
        mode=body.mode,
        model=body.model or DEFAULT_MODEL,
        max_steps=body.max_steps,
        max_cost_usd=body.max_cost_usd,
        retry_of=retry_of,
    )
    db.add(run)
    db.add(
        AuditLog(
            user_id=user.id,
            project_id=project.id,
            action=f"start_{body.mode}_scan" + ("_terms_accepted" if body.mode == "security" else ""),
            target_url=project.base_url,
        )
    )
    db.commit()
    enqueue_run(queue, run.id)
    events.publish(redis, run.id, "status", {"status": QUEUED})
    return run


@router.post("/projects/{project_id}/runs", response_model=RunOut, status_code=201, tags=["runs"])
def start_run(project_id: uuid.UUID, body: RunIn, db: DB, user: CurrentUser, queue: QueueDep, redis: RedisDep):
    return _start(db, queue, redis, user, own_project(db, user, project_id), body)


@router.get("/projects/{project_id}/runs", response_model=list[RunOut], tags=["runs"])
def list_runs(project_id: uuid.UUID, db: DB, user: CurrentUser):
    project = own_project(db, user, project_id)
    return db.scalars(select(Run).where(Run.project_id == project.id).order_by(Run.created_at.desc())).all()


@router.get("/runs/{run_id}", response_model=RunOut, tags=["runs"])
def get_run(run_id: uuid.UUID, db: DB, user: CurrentUser):
    return own_run(db, user, run_id)


@router.post("/runs/{run_id}/stop", response_model=RunOut, tags=["runs"])
def stop_run(run_id: uuid.UUID, db: DB, user: CurrentUser, redis: RedisDep):
    run = own_run(db, user, run_id)
    if run.status in FINISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Run is already {run.status}")
    events.request_stop(redis, run.id)
    if transition(db, run.id, STOPPED, only_from={QUEUED}, stop_reason="user_stopped"):  # never starts
        events.publish(redis, run.id, "status", {"status": STOPPED})
    else:  # running: the worker stops after its current step
        run.stop_requested = True
        db.commit()
    db.refresh(run)
    return run


@router.post("/runs/{run_id}/retry", response_model=RunOut, status_code=201, tags=["runs"])
def retry_run(run_id: uuid.UUID, db: DB, user: CurrentUser, queue: QueueDep, redis: RedisDep):
    run = own_run(db, user, run_id)
    if run.status not in FINISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a finished run can be retried")
    body = RunIn(mode=run.mode, model=run.model, max_steps=run.max_steps, max_cost_usd=run.max_cost_usd)
    return _start(db, queue, redis, user, run.project, body, retry_of=run.id)


@router.get("/runs/{run_id}/steps", response_model=list[StepOut], tags=["runs"])
def list_steps(run_id: uuid.UUID, db: DB, user: CurrentUser, after: int = Query(0, ge=0)):
    run = own_run(db, user, run_id)
    return db.scalars(select(Step).where(Step.run_id == run.id, Step.index > after).order_by(Step.index)).all()


@router.get("/runs/{run_id}/events", tags=["runs"])
def run_events(run_id: uuid.UUID, db: DB, user: CurrentUser, redis: RedisDep):
    """Recent live events (the Phase 4 live view subscribes over a WebSocket)."""
    run = own_run(db, user, run_id)
    return events.replay(redis, run.id)


@router.get("/artifacts", response_model=ArtifactOut, tags=["runs"])
def artifact_url(key: str, db: DB, user: CurrentUser, storage: StorageDep):
    """A short-lived download link for one of your runs' files (screenshot, video, HAR)."""
    parts = key.split("/")
    try:
        run_id = uuid.UUID(parts[1]) if len(parts) > 2 and parts[0] == "runs" and ".." not in parts else None
    except ValueError:
        run_id = None
    if run_id is None:
        raise not_found("Artifact")
    own_run(db, user, run_id)
    return ArtifactOut(key=key, url=signed_url(key))


@router.get("/runs/{run_id}/files", response_model=RunFilesOut, tags=["runs"])
def run_files(run_id: uuid.UUID, db: DB, user: CurrentUser, storage: StorageDep):
    run = own_run(db, user, run_id)
    prefix = run.artifacts_prefix or f"runs/{run.id}"

    def link(name: str) -> str | None:
        key = f"{prefix}/{name}"
        try:
            storage.head(key)
        except Exception:
            return None
        return signed_url(key)

    return RunFilesOut(
        video=link("video/run.webm"),
        network_har=link("network.har"),
        findings_json=link("findings.json"),
        findings_md=link("findings.md"),
        run_json=link("run.json"),
    )


@router.get("/runs/{run_id}/report.md", tags=["runs"])
def run_report(run_id: uuid.UUID, db: DB, user: CurrentUser):
    """The report as Markdown, built from the database (so dismissed findings are marked)."""
    run = own_run(db, user, run_id)
    findings = db.scalars(select(Finding).where(Finding.run_id == run.id).order_by(Finding.ref)).all()
    body = report_markdown(run, run.project, findings)
    name = f"ghostqa-report-{run.project.name.lower().replace(' ', '-')}-{str(run.id)[:8]}.md"
    return Response(
        body,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


# --- findings ---------------------------------------------------------------------


@router.get("/runs/{run_id}/findings", response_model=list[FindingOut], tags=["findings"])
def list_findings(
    run_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    severity: str | None = None,
    type: str | None = None,
    status_: str | None = Query(None, alias="status"),
):
    run = own_run(db, user, run_id)
    q = select(Finding).where(Finding.run_id == run.id)
    if severity:
        q = q.where(Finding.severity == severity)
    if type:
        q = q.where(Finding.type == type)
    if status_:
        q = q.where(Finding.status == status_)
    return db.scalars(q.order_by(Finding.ref)).all()


@router.patch("/findings/{finding_id}", response_model=FindingOut, tags=["findings"])
def update_finding(finding_id: uuid.UUID, body: FindingPatch, db: DB, user: CurrentUser):
    finding = own_finding(db, user, finding_id)
    finding.status = body.status
    if body.github_issue_url is not None:
        finding.github_issue_url = body.github_issue_url
    db.commit()
    return finding
