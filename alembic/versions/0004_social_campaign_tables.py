"""add social campaign and scheduled post tables

Revision ID: 0004_social_campaign_tables
Revises: 0003_refresh_sessions
Create Date: 2026-02-27
"""

from alembic import op
import sqlalchemy as sa


revision = "0004_social_campaign_tables"
down_revision = "0003_refresh_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "social_campaigns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("agent_log", sa.Text(), nullable=True),
        sa.Column("material_dir", sa.String(), nullable=True),
        sa.Column("brand_context_json", sa.Text(), nullable=True),
        sa.Column("target_platforms", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
    )
    op.create_index("ix_social_campaigns_id", "social_campaigns", ["id"])
    op.create_index("ix_social_campaigns_name", "social_campaigns", ["name"])

    op.create_table(
        "scheduled_posts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("campaign_id", sa.Integer(), nullable=True),
        sa.Column("platform", sa.String(), nullable=True),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(), nullable=True),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("publish_result", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["campaign_id"], ["social_campaigns.id"]),
    )
    op.create_index("ix_scheduled_posts_id", "scheduled_posts", ["id"])


def downgrade() -> None:
    op.drop_index("ix_scheduled_posts_id", table_name="scheduled_posts")
    op.drop_table("scheduled_posts")

    op.drop_index("ix_social_campaigns_name", table_name="social_campaigns")
    op.drop_index("ix_social_campaigns_id", table_name="social_campaigns")
    op.drop_table("social_campaigns")
