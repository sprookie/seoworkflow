"""add agent_runs table for native lease/run tracking

Revision ID: 0007_agent_runs
Revises: 0006_user_tenant
Create Date: 2026-12-24
"""

from alembic import op
import sqlalchemy as sa

revision = "0007_agent_runs"
down_revision = "0006_user_tenant"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "agent_runs" not in inspector.get_table_names():
        op.create_table(
            "agent_runs",
            sa.Column("id", sa.String(length=64), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("thread_id", sa.String(length=128), nullable=False),
            sa.Column("run_kind", sa.String(length=32), nullable=False, server_default="chat"),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
            sa.Column("campaign_id", sa.Integer(), sa.ForeignKey("social_campaigns.id"), nullable=True),
            sa.Column("external_run_id", sa.String(length=128), nullable=True),
            sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("lease_owner", sa.String(length=128), nullable=True),
            sa.Column("lease_expires_at", sa.DateTime(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("result_preview", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_agent_runs_id", "agent_runs", ["id"])
        op.create_index("idx_agent_runs_user_created", "agent_runs", ["user_id", "created_at"])
        op.create_index("idx_agent_runs_thread_status", "agent_runs", ["thread_id", "status"])


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "agent_runs" in inspector.get_table_names():
        op.drop_index("idx_agent_runs_thread_status", table_name="agent_runs")
        op.drop_index("idx_agent_runs_user_created", table_name="agent_runs")
        op.drop_index("ix_agent_runs_id", table_name="agent_runs")
        op.drop_table("agent_runs")
