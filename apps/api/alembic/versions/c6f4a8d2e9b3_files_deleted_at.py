"""When a run's files were deleted (retention)

Revision ID: c6f4a8d2e9b3
Revises: b8d3e5f1a2c6
Create Date: 2026-12-31 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c6f4a8d2e9b3"
down_revision: str | Sequence[str] | None = "b8d3e5f1a2c6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("runs", sa.Column("files_deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("runs", "files_deleted_at")
