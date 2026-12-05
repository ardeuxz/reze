"""campaign requirements and append-only compliance decisions

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("campaign_rules", sa.JSON(), nullable=False, server_default="{}"))
    op.create_table(
        "compliance_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(64), nullable=False, server_default="local"),
        sa.Column("clip_id", sa.String(36), sa.ForeignKey("clips.id"), nullable=False),
        sa.Column("clip_revision_id", sa.String(36), sa.ForeignKey("clip_revisions.id"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("findings", sa.JSON(), nullable=False),
        sa.Column("actor", sa.String(16), nullable=False, server_default="system"),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", sa.String(32), nullable=False),
    )
    op.create_index("ix_compliance_reviews_clip_id", "compliance_reviews", ["clip_id"])
    op.create_index("ix_compliance_reviews_clip_revision_id", "compliance_reviews", ["clip_revision_id"])
    op.execute("CREATE TRIGGER compliance_reviews_no_update BEFORE UPDATE ON compliance_reviews "
               "BEGIN SELECT RAISE(ABORT, 'compliance reviews are append-only'); END;")
    op.execute("CREATE TRIGGER compliance_reviews_no_delete BEFORE DELETE ON compliance_reviews "
               "BEGIN SELECT RAISE(ABORT, 'compliance reviews are append-only'); END;")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS compliance_reviews_no_update")
    op.execute("DROP TRIGGER IF EXISTS compliance_reviews_no_delete")
    op.drop_index("ix_compliance_reviews_clip_revision_id", table_name="compliance_reviews")
    op.drop_index("ix_compliance_reviews_clip_id", table_name="compliance_reviews")
    op.drop_table("compliance_reviews")
    with op.batch_alter_table("projects") as batch:
        batch.drop_column("campaign_rules")
