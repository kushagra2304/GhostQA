"""Request and response bodies."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field, field_validator


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- auth -------------------------------------------------------------------------


class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(ORM):
    id: uuid.UUID
    email: str
    name: str
    created_at: datetime
    openrouter_key_hint: str | None = None  # e.g. "sk-or-v1-…a1b2"; the key itself is never sent back

    @computed_field
    @property
    def server_key_available(self) -> bool:
        """AI scans work without a key of your own (the server shares its key)."""
        from ghostqa_api.llm_keys import server_key, server_key_shared

        return server_key_shared() and server_key() is not None


class OpenRouterKeyIn(BaseModel):
    key: str = Field(min_length=10, max_length=300)

    @field_validator("key")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = v.strip()
        if any(c.isspace() for c in v):
            raise ValueError("the key must not contain spaces")
        return v


# --- projects -----------------------------------------------------------------------


def _check_url(v: str) -> str:
    p = urlparse(v)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise ValueError("must be an http(s) URL, e.g. https://staging.example.com")
    return v.rstrip("/")


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    base_url: str

    _url = field_validator("base_url")(_check_url)


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    base_url: str | None = None

    @field_validator("base_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return _check_url(v) if v else v


class ProjectOut(ORM):
    id: uuid.UUID
    name: str
    base_url: str
    verified: bool
    created_at: datetime
    github_repo: str | None = None
    github_connected: bool = False
    github_repo_private: bool | None = None

    @computed_field
    @property
    def security_allowed(self) -> bool:
        from ghostqa_api.verification import security_allowed

        return security_allowed(self.base_url, self.verified)


class GitHubIn(BaseModel):
    repo: str = Field(description='"owner/repository" or its github.com URL')
    token: str | None = Field(
        default=None,
        max_length=500,
        description='Optional fine-grained token with "Issues: read and write" on this repository. '
        "Without one, findings open a prefilled GitHub issue for you to submit.",
    )

    @field_validator("repo")
    @classmethod
    def _repo(cls, v: str) -> str:
        from ghostqa_api.github import parse_repo

        return parse_repo(v)


class GitHubIssueOut(BaseModel):
    """What would be filed for a finding."""

    repo: str
    title: str
    body: str
    prefill_url: str  # GitHub's new-issue page with title and body filled in
    can_create: bool  # GhostQA can create it directly (a token is set and it is allowed)
    warning: str | None  # e.g. a security finding and a public (or unknown) repository


class CredentialIn(BaseModel):
    label: str = Field(min_length=1, max_length=100, description='e.g. "user A"')
    username: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=500)


class CredentialOut(ORM):
    """Never includes the password."""

    id: uuid.UUID
    label: str
    username: str
    created_at: datetime


# --- runs ---------------------------------------------------------------------------


class VerificationOut(BaseModel):
    verified: bool
    verified_at: datetime | None
    local_target: bool  # localhost / private network: security mode allowed without verification
    security_allowed: bool
    dns_name: str | None
    dns_value: str | None
    file_url: str | None
    file_content: str | None


class VerifyIn(BaseModel):
    method: Literal["dns", "file"]


class RunIn(BaseModel):
    mode: Literal["qa", "security"] = "qa"
    accept_terms: bool = Field(
        default=False, description="Security mode: I own this site or have written permission to test it."
    )
    model: str | None = Field(default=None, description='OpenRouter model id, or "crawler" (no LLM, free)')
    max_steps: int = Field(default=100, ge=1, le=500)
    max_cost_usd: float = Field(default=0.50, ge=0, le=20)


class RunOut(ORM):
    id: uuid.UUID
    project_id: uuid.UUID
    mode: str
    status: str
    model: str
    max_steps: int
    max_cost_usd: float
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    pages_visited: int
    steps_taken: int
    findings_count: int
    llm_cost_usd: float
    stop_reason: str | None
    error: str | None
    worker_id: str | None
    heartbeat_at: datetime | None
    stop_requested: bool
    retry_of: uuid.UUID | None
    files_deleted_at: datetime | None = None  # screenshots and video were deleted because they were old
    notes: list[str] | None = None  # e.g. security checks skipped, and why


class StepOut(ORM):
    index: int
    action: str
    target: str | None
    url: str
    screenshot_key: str | None
    llm_reasoning: str | None
    outcome: str | None
    duration_ms: int

    @computed_field
    @property
    def screenshot_url(self) -> str | None:
        from ghostqa_api.files import signed_url

        return signed_url(self.screenshot_key)


class FindingOut(ORM):
    id: uuid.UUID
    run_id: uuid.UUID
    ref: str
    type: str
    category: str
    severity: str
    title: str
    description: str
    page: str
    details: dict
    evidence_step_ids: list
    evidence_files: list
    repro_steps: list
    fix_suggestion: str
    status: str
    github_issue_url: str | None
    created_at: datetime

    @computed_field
    @property
    def evidence_urls(self) -> list[str]:
        from ghostqa_api.files import signed_url

        return [signed_url(k) for k in self.evidence_files]


class FindingPatch(BaseModel):
    status: Literal["open", "dismissed", "filed"]
    github_issue_url: str | None = None


class ArtifactOut(BaseModel):
    key: str
    url: str


class RunFilesOut(BaseModel):
    """Signed links to a finished run's files (None if the file does not exist)."""

    video: str | None
    network_har: str | None
    findings_json: str | None
    findings_md: str | None
    run_json: str | None
