"""job details: model, prompt version, pages, demo cache source, approval time; webhook error

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("extraction_jobs") as batch:
        batch.add_column(sa.Column("model", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("prompt_version", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("pages_json", JSONType, nullable=True))
        batch.add_column(sa.Column("cached_from_job_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("webhooks") as batch:
        batch.add_column(sa.Column("error", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("webhooks") as batch:
        batch.drop_column("error")
    with op.batch_alter_table("extraction_jobs") as batch:
        batch.drop_column("approved_at")
        batch.drop_column("cached_from_job_id")
        batch.drop_column("pages_json")
        batch.drop_column("prompt_version")
        batch.drop_column("model")
