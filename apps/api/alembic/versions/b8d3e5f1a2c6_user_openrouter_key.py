"""Each user's own OpenRouter key (encrypted)

Revision ID: b8d3e5f1a2c6
Revises: a4f1c2d9e8b7
Create Date: 2026-12-08 10:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8d3e5f1a2c6"
down_revision: str | Sequence[str] | None = "a4f1c2d9e8b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("openrouter_key_encrypted", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("openrouter_key_hint", sa.String(40), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "openrouter_key_hint")
    op.drop_column("users", "openrouter_key_encrypted")
