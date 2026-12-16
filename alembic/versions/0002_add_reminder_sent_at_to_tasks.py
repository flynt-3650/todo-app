"""add reminder_sent_at to tasks

Хранит момент отправки напоминания о сроке задачи; NULL означает, что
напоминание ещё не отправлено.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tasks",
        sa.Column(
            "reminder_sent_at", sa.DateTime(timezone=True), nullable=True
        ),
    )


def downgrade() -> None:
    op.drop_column("tasks", "reminder_sent_at")
