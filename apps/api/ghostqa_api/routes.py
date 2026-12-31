"""API routes: auth, projects, test accounts, runs, findings."""

from __future__ import annotations

import os
import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ghostqa_api import events, github, limits, llm_keys
from ghostqa_api.cleanup import delete_run_files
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
    GitHubIn,
    GitHubIssueOut,
    LoginIn,
    OpenRouterKeyIn,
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
from ghostqa_api.security import create_token, decrypt_secret, encrypt_secret, hash_password, verify_password
from ghostqa_api.verification import (
    check_dns,
    check_file,
    instructions,
    new_token,
    scan_blocked_reason,
    security_allowed,
)
from worker.security.targets import hosted, is_local_target

router = APIRouter()

DEFAULT_MODEL = os.environ.get("GHOSTQA_MODEL", "nvidia/nemotron-3.5-super-vl:free")


# --- auth -------------------------------------------------------------------------


@router.post("/auth/register", response_model=TokenOut, status_code=201, tags=["auth"])
def register(body: RegisterIn, request: Request, db: DB, redis: RedisDep):
    limits.check_signup(redis, limits.client_address(request))
    user = User(email=body.email.lower(), name=body.name, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists") from None
    return TokenOut(access_token=create_token(user.id))


@router.post("/auth/login", response_model=TokenOut, tags=["auth"])
def login(body: LoginIn, request: Request, db: DB, redis: RedisDep):
    attempt = limits.LoginAttempt(redis, limits.client_address(request), body.email)
    attempt.start()
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    attempt.succeeded()
    return TokenOut(access_token=create_token(user.id))


@router.get("/auth/me", response_model=UserOut, tags=["auth"])
def me(user: CurrentUser):
    return user


OpenRouterDep = Annotated[httpx.Client, Depends(llm_keys.openrouter_client)]


@router.put("/auth/me/openrouter-key", response_model=UserOut, tags=["auth"])
def set_openrouter_key(body: OpenRouterKeyIn, db: DB, user: CurrentUser, client: OpenRouterDep):
    """Save your own OpenRouter key. It is checked with OpenRouter first, then stored encrypted."""
    try:
        llm_keys.check_key(client, body.key)
    except llm_keys.KeyCheckError as e:
        raise HTTPException(e.status, e.message) from None
    user.openrouter_key_encrypted = encrypt_secret(body.key)
    user.openrouter_key_hint = llm_keys.key_hint(body.key)
    db.add(AuditLog(user_id=user.id, action="openrouter_key_saved"))
    db.commit()
    db.refresh(user)
    return user


@router.delete("/auth/me/openrouter-key", response_model=UserOut, tags=["auth"])
def delete_openrouter_key(db: DB, user: CurrentUser):
    user.openrouter_key_encrypted = None
    user.openrouter_key_hint = None
    db.add(AuditLog(user_id=user.id, action="openrouter_key_removed"))
    db.commit()
    db.refresh(user)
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
def delete_project(project_id: uuid.UUID, db: DB, user: CurrentUser, storage: StorageDep, background: BackgroundTasks):
    """Delete a project with its scans, findings and files."""
    project = own_project(db, user, project_id)
    if any(r.status in (QUEUED, RUNNING) for r in project.runs):
        raise HTTPException(status.HTTP_409_CONFLICT, "Stop this project's active scans first")
    run_ids = [r.id for r in project.runs]
    db.delete(project)
    db.commit()
    background.add_task(delete_run_files, storage, run_ids)  # after the reply: this can take a while
    return Response(status_code=204)


# --- ownership verification (safety rule R1) ---------------------------------------


def _exempt(url: str) -> bool:
    """The user's own machine needs no proof, except on the hosted service, where it is the server."""
    return is_local_target(url) and not hosted()


def _verification(project: Project) -> VerificationOut:
    local = _exempt(project.base_url)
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
    if not project.verification_token and not _exempt(project.base_url):
        project.verification_token = new_token()
        db.commit()
    return _verification(project)


@router.post("/projects/{project_id}/verify", response_model=VerificationOut, tags=["projects"])
def verify_project(project_id: uuid.UUID, body: VerifyIn, db: DB, user: CurrentUser):
    project = own_project(db, user, project_id)
    if _exempt(project.base_url):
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
    blocked = scan_blocked_reason(project.base_url, project.verified, body.mode, project.is_demo)
    if blocked:
        raise HTTPException(status.HTTP_403_FORBIDDEN, blocked)
    if body.mode == "security" and not project.is_demo:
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
    model = body.model or DEFAULT_MODEL
    if model != "crawler" and not llm_keys.can_run_ai_scan(user, project):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, llm_keys.NO_KEY)
    if not project.is_demo:  # the demo has its own limits (demo.py)
        limits.check_scan(db, user, body.max_steps)
    run = Run(
        project_id=project.id,
        mode=body.mode,
        model=model,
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
    enqueue_run(queue, run.id, first=project.is_demo)  # demo visitors do not wait behind users' scans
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


# --- GitHub issues (Phase 8) ---------------------------------------------------------

GitHubDep = Annotated[httpx.Client, Depends(github.github_client)]


@router.put("/projects/{project_id}/github", response_model=ProjectOut, tags=["github"])
def connect_github(project_id: uuid.UUID, body: GitHubIn, db: DB, user: CurrentUser, gh: GitHubDep):
    """Link a repository. With a token, GhostQA checks it can reach the repo, then stores it encrypted."""
    project = own_project(db, user, project_id)
    project.github_repo, project.github_token_encrypted, project.github_repo_private = body.repo, None, None
    if body.token:
        try:
            info = github.repo_info(gh, body.repo, body.token)
        except github.GitHubError as e:
            raise HTTPException(e.status, str(e)) from None
        finally:
            gh.close()
        if not info.has_issues:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Issues are turned off for {info.full_name}.")
        project.github_repo = info.full_name
        project.github_token_encrypted = encrypt_secret(body.token)
        project.github_repo_private = info.private
    db.commit()
    return project


@router.delete("/projects/{project_id}/github", response_model=ProjectOut, tags=["github"])
def disconnect_github(project_id: uuid.UUID, db: DB, user: CurrentUser):
    project = own_project(db, user, project_id)
    project.github_repo = project.github_token_encrypted = project.github_repo_private = None
    db.commit()
    return project


def _issue_plan(finding: Finding) -> GitHubIssueOut:
    project = finding.run.project
    if not project.github_repo:
        raise HTTPException(status.HTTP_409_CONFLICT, "Link a GitHub repository to this project first.")
    warning = None
    allowed = project.github_connected
    if finding.category == "security" and project.github_repo_private is not True:
        allowed = False
        public = project.github_repo_private is False
        warning = (
            "This is a security finding. "
            + ("The repository is public, so " if public else "If the repository is public, ")
            + "an issue would show everyone how to attack the site. Report it privately instead: "
            "GitHub's private security advisories (Security tab, 'Report a vulnerability') or your team's tracker."
        )
    return GitHubIssueOut(
        repo=project.github_repo,
        title=github.issue_title(finding),
        body=github.issue_body(finding),
        prefill_url=github.prefill_url(project.github_repo, finding),
        can_create=allowed,
        warning=warning,
    )


@router.get("/findings/{finding_id}/github-issue", response_model=GitHubIssueOut, tags=["github"])
def preview_issue(finding_id: uuid.UUID, db: DB, user: CurrentUser):
    """The issue GhostQA would file, and a prefilled GitHub link for filing it yourself."""
    return _issue_plan(own_finding(db, user, finding_id))


@router.post("/findings/{finding_id}/github-issue", response_model=FindingOut, status_code=201, tags=["github"])
def file_issue(finding_id: uuid.UUID, db: DB, user: CurrentUser, gh: GitHubDep):
    """Create the issue on GitHub (needs a token) and mark the finding as filed."""
    finding = own_finding(db, user, finding_id)
    if finding.github_issue_url:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Already filed: {finding.github_issue_url}")
    plan = _issue_plan(finding)
    if not plan.can_create:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            plan.warning or "Add a GitHub token to create issues directly, or use the prefilled link.",
        )
    project = finding.run.project
    try:
        url = github.create_issue(gh, plan.repo, decrypt_secret(project.github_token_encrypted), plan.title, plan.body)
    except github.GitHubError as e:
        raise HTTPException(e.status, str(e)) from None
    finally:
        gh.close()
    finding.github_issue_url, finding.status = url, "filed"
    db.add(AuditLog(user_id=user.id, project_id=project.id, action="github_issue_filed", target_url=url))
    db.commit()
    return finding
