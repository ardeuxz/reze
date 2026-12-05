"""local audience outcome imports and bounded YouTube reference discovery

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audience_outcomes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(64), nullable=False, server_default="local"),
        sa.Column("platform", sa.String(32), nullable=False),
        sa.Column("video_id", sa.String(128), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("published_at", sa.String(32), nullable=False),
        sa.Column("topic", sa.String(120)),
        sa.Column("format", sa.String(80)),
        sa.Column("us_views_7d", sa.Integer(), nullable=False),
        sa.Column("us_avg_view_duration_seconds", sa.Float()),
        sa.Column("us_avg_view_percentage", sa.Float()),
        sa.Column("source", sa.String(80), nullable=False),
        sa.Column("created_at", sa.String(32), nullable=False),
        sa.UniqueConstraint("platform", "video_id", name="uq_audience_outcome_video"),
    )
    op.create_table(
        "youtube_search_usage",
        sa.Column("day", sa.String(10), primary_key=True),
        sa.Column("searches", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_table("youtube_search_usage")
    op.drop_table("audience_outcomes")
