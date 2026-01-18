"""initial schema

Revision ID: 0001_initial
Revises: 
Create Date: 2026-01-14

"""

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_organizations_id", "organizations", ["id"])
    op.create_index("ix_organizations_name", "organizations", ["name"])

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(), nullable=True),
        sa.Column("hashed_password", sa.String(), nullable=True),
    )
    op.create_index("ix_users_id", "users", ["id"])
    op.create_index("ix_users_username", "users", ["username"], unique=True)

    op.create_table(
        "organization_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("role", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
    )
    op.create_index("ix_organization_members_id", "organization_members", ["id"])

    op.create_table(
        "threads",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("thread_id", sa.String(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("product_name", sa.String(), nullable=True),
        sa.Column("app_type", sa.String(), nullable=True),
        sa.Column("model_provider", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("run_id", sa.String(), nullable=True),
        sa.Column("run_status", sa.String(), nullable=True),
        sa.Column("last_values_json", sa.Text(), nullable=True),
        sa.Column("last_next_json", sa.Text(), nullable=True),
        sa.Column("last_interrupt_json", sa.Text(), nullable=True),
        sa.Column("last_state_updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
    )
    op.create_index("ix_threads_id", "threads", ["id"])
    op.create_index("ix_threads_thread_id", "threads", ["thread_id"], unique=True)
    op.create_index("idx_threads_org_created_at", "threads", ["organization_id", "created_at"])
    op.create_index("idx_threads_user_created_at", "threads", ["user_id", "created_at"])
    op.create_index("idx_threads_org_status", "threads", ["organization_id", "status"])

    op.create_table(
        "images",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("filepath", sa.String(), nullable=True),
        sa.Column("prompt", sa.String(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
    )
    op.create_index("ix_images_id", "images", ["id"])
    op.create_index("idx_images_org_created_at", "images", ["organization_id", "created_at"])
    op.create_index("idx_images_user_created_at", "images", ["user_id", "created_at"])

    op.create_table(
        "social_connections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("platform", sa.String(), nullable=True),
        sa.Column("access_token", sa.String(), nullable=True),
        sa.Column("refresh_token", sa.String(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("account_id", sa.String(), nullable=True),
        sa.Column("account_name", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
    )
    op.create_index("ix_social_connections_id", "social_connections", ["id"])
    op.create_index("idx_social_user_platform", "social_connections", ["user_id", "platform"])

    op.create_table(
        "brand_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("profile_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
    )
    op.create_index("ix_brand_profiles_id", "brand_profiles", ["id"])
    op.create_index("ix_brand_profiles_name", "brand_profiles", ["name"])
    op.create_index("idx_brand_profiles_org_created_at", "brand_profiles", ["organization_id", "created_at"])
    op.create_index("idx_brand_profiles_user_created_at", "brand_profiles", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("idx_brand_profiles_user_created_at", table_name="brand_profiles")
    op.drop_index("idx_brand_profiles_org_created_at", table_name="brand_profiles")
    op.drop_index("ix_brand_profiles_name", table_name="brand_profiles")
    op.drop_index("ix_brand_profiles_id", table_name="brand_profiles")
    op.drop_table("brand_profiles")

    op.drop_index("idx_social_user_platform", table_name="social_connections")
    op.drop_index("ix_social_connections_id", table_name="social_connections")
    op.drop_table("social_connections")

    op.drop_index("idx_images_user_created_at", table_name="images")
    op.drop_index("idx_images_org_created_at", table_name="images")
    op.drop_index("ix_images_id", table_name="images")
    op.drop_table("images")

    op.drop_index("idx_threads_org_status", table_name="threads")
    op.drop_index("idx_threads_user_created_at", table_name="threads")
    op.drop_index("idx_threads_org_created_at", table_name="threads")
    op.drop_index("ix_threads_thread_id", table_name="threads")
    op.drop_index("ix_threads_id", table_name="threads")
    op.drop_table("threads")

    op.drop_index("ix_organization_members_id", table_name="organization_members")
    op.drop_table("organization_members")

    op.drop_index("ix_users_username", table_name="users")
    op.drop_index("ix_users_id", table_name="users")
    op.drop_table("users")

    op.drop_index("ix_organizations_name", table_name="organizations")
    op.drop_index("ix_organizations_id", table_name="organizations")
    op.drop_table("organizations")

