"""Database tables (plan Part 2.3), plus the columns the platform needs to run scans
safely: worker id and heartbeat (crash detection), stop request, retry link."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(300))
    # The user's own OpenRouter key (Fernet-encrypted) and a short hint to show them which one it is.
    openrouter_key_encrypted: Mapped[str | None] = mapped_column(Text)
    openrouter_key_hint: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    projects: Mapped[list[Project]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    base_url: Mapped[str] = mapped_column(String(2000))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verification_token: Mapped[str | None] = mapped_column(String(100))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # GitHub issues (Phase 8): the repository, and optionally a token to create issues directly
    github_repo: Mapped[str | None] = mapped_column(String(200))
    github_token_encrypted: Mapped[str | None] = mapped_column(Text)
    github_repo_private: Mapped[bool | None] = mapped_column(Boolean)  # known only with a token
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)  # the public demo project
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[User] = relationship(back_populates="projects")
    runs: Mapped[list[Run]] = relationship(back_populates="project", cascade="all, delete-orphan")
    credentials: Mapped[list[Credential]] = relationship(back_populates="project", cascade="all, delete-orphan")

    @property
    def github_connected(self) -> bool:
        return bool(self.github_token_encrypted)


class Credential(Base):
    """A test account the user gives GhostQA (e.g. user A and user B for access-control checks)."""

    __tablename__ = "credentials"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(100))
    username: Mapped[str] = mapped_column(String(320))
    password_encrypted: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project: Mapped[Project] = relationship(back_populates="credentials")


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(20), default="qa")  # qa | security
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # see ghostqa_api.runs
    model: Mapped[str] = mapped_column(String(200))
    max_steps: Mapped[int] = mapped_column(Integer, default=100)
    max_cost_usd: Mapped[float] = mapped_column(Float, default=0.5)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pages_visited: Mapped[int] = mapped_column(Integer, default=0)
    steps_taken: Mapped[int] = mapped_column(Integer, default=0)
    findings_count: Mapped[int] = mapped_column(Integer, default=0)
    llm_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    stop_reason: Mapped[str | None] = mapped_column(String(50))
    error: Mapped[str | None] = mapped_column(Text)
    worker_id: Mapped[str | None] = mapped_column(String(200))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    stop_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    retry_of: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    artifacts_prefix: Mapped[str | None] = mapped_column(String(300))  # storage key prefix for video, HAR, ...
    files_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # see ghostqa_api.cleanup
    notes: Mapped[list] = mapped_column(JSON, default=list)  # e.g. security checks skipped, and why

    project: Mapped[Project] = relationship(back_populates="runs")
    steps: Mapped[list[Step]] = relationship(back_populates="run", cascade="all, delete-orphan", order_by="Step.index")
    findings: Mapped[list[Finding]] = relationship(back_populates="run", cascade="all, delete-orphan")


class Step(Base):
    __tablename__ = "steps"
    __table_args__ = (UniqueConstraint("run_id", "index"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    index: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(20))
    target: Mapped[str | None] = mapped_column(Text)  # element description, URL or key
    url: Mapped[str] = mapped_column(String(2000))
    screenshot_key: Mapped[str | None] = mapped_column(String(300))
    llm_reasoning: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped[Run] = relationship(back_populates="steps")


class Finding(Base):
    __tablename__ = "findings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    ref: Mapped[str] = mapped_column(String(20))  # F-001 within the run
    type: Mapped[str] = mapped_column(String(50))  # detector, e.g. broken_link
    category: Mapped[str] = mapped_column(String(20), default="bug")  # bug | security
    severity: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    page: Mapped[str] = mapped_column(String(2000))
    details: Mapped[dict] = mapped_column(JSON, default=dict)  # request, status, href, element, ...
    evidence_step_ids: Mapped[list] = mapped_column(JSON, default=list)
    evidence_files: Mapped[list] = mapped_column(JSON, default=list)  # storage keys
    repro_steps: Mapped[list] = mapped_column(JSON, default=list)
    fix_suggestion: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | dismissed | filed
    github_issue_url: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped[Run] = relationship(back_populates="findings")


class AuditLog(Base):
    """Safety rule R6: every scan records who ran it, on what URL, when."""

    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(50))
    target_url: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
