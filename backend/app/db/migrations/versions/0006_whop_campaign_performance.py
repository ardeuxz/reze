"""cross-platform campaign performance and bounded web-search usage

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("youtube_search_usage")
    op.rename_table("audience_outcomes", "campaign_performance")
    with op.batch_alter_table("campaign_performance", recreate="always") as batch:
        batch.drop_constraint("uq_audience_outcome_video", type_="unique")
        batch.alter_column("video_id", new_column_name="post_id", existing_type=sa.String(128))
        batch.alter_column("us_views_7d", existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column("project_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("clip_revision_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("post_url", sa.Text(), nullable=True))
        batch.add_column(sa.Column("total_views_7d", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("shares", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("saves", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("comments", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_campaign_performance_project", "projects", ["project_id"], ["id"])
        batch.create_foreign_key("fk_campaign_performance_revision", "clip_revisions", ["clip_revision_id"], ["id"])
        batch.create_unique_constraint("uq_campaign_post", ["platform", "post_id"])
    op.create_index("ix_campaign_performance_project_id", "campaign_performance", ["project_id"])
    op.create_index("ix_campaign_performance_clip_revision_id", "campaign_performance", ["clip_revision_id"])
    op.create_table(
        "web_search_usage",
        sa.Column("day", sa.String(10), primary_key=True),
        sa.Column("searches", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_table("web_search_usage")
    op.drop_index("ix_campaign_performance_clip_revision_id", table_name="campaign_performance")
    op.drop_index("ix_campaign_performance_project_id", table_name="campaign_performance")
    op.execute("UPDATE campaign_performance SET us_views_7d = 0 WHERE us_views_7d IS NULL")
    with op.batch_alter_table("campaign_performance", recreate="always") as batch:
        # SQLite does not reflect names for UNIQUE constraints. Preserve its
        # reflected constraint while renaming the column; other databases can
        # drop the named constraint explicitly.
        if op.get_bind().dialect.name != "sqlite":
            batch.drop_constraint("uq_campaign_post", type_="unique")
        batch.drop_constraint("fk_campaign_performance_revision", type_="foreignkey")
        batch.drop_constraint("fk_campaign_performance_project", type_="foreignkey")
        batch.drop_column("comments")
        batch.drop_column("saves")
        batch.drop_column("shares")
        batch.drop_column("total_views_7d")
        batch.drop_column("post_url")
        batch.drop_column("clip_revision_id")
        batch.drop_column("project_id")
        batch.alter_column("us_views_7d", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("post_id", new_column_name="video_id", existing_type=sa.String(128))
        if op.get_bind().dialect.name != "sqlite":
            batch.create_unique_constraint("uq_audience_outcome_video", ["platform", "video_id"])
    op.rename_table("campaign_performance", "audience_outcomes")
    op.create_table(
        "youtube_search_usage",
        sa.Column("day", sa.String(10), primary_key=True),
        sa.Column("searches", sa.Integer(), nullable=False, server_default="0"),
    )
