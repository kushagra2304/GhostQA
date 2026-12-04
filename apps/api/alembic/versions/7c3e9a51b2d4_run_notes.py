"""run notes (Phase 7: security checks skipped, and why)

Revision ID: 7c3e9a51b2d4
Revises: 1d2077ad06cf
Create Date: 2026-12-04 22:45:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7c3e9a51b2d4"
down_revision: str | Sequence[str] | None = "1d2077ad06cf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("runs", sa.Column("notes", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("runs", "notes")
