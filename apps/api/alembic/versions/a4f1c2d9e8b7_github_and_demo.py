"""GitHub issues and the public demo (Phase 8)

Revision ID: a4f1c2d9e8b7
Revises: 7c3e9a51b2d4
Create Date: 2026-12-06 10:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4f1c2d9e8b7"
down_revision: str | Sequence[str] | None = "7c3e9a51b2d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("github_repo", sa.String(200), nullable=True))
    op.add_column("projects", sa.Column("github_token_encrypted", sa.Text(), nullable=True))
    op.add_column("projects", sa.Column("github_repo_private", sa.Boolean(), nullable=True))
    op.add_column("projects", sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("projects", "is_demo")
    op.drop_column("projects", "github_repo_private")
    op.drop_column("projects", "github_token_encrypted")
    op.drop_column("projects", "github_repo")
