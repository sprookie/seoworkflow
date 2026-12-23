"""switch to user-level tenancy: drop organizations, enforce user_id NOT NULL, add articles

Revision ID: 0006_user_tenant
Revises: 0005_post_title_type
Create Date: 2026-12-24
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_user_tenant"
down_revision = "0005_post_title_type"
branch_labels = None
depends_on = None

ORG_TABLES = ("threads", "images", "brand_profiles", "social_campaigns")


def _first_user_id(conn) -> int | None:
    row = conn.execute(sa.text("SELECT id FROM users ORDER BY id ASC LIMIT 1")).first()
    return int(row[0]) if row and row[0] is not None else None


def _org_owner_map(conn) -> dict[int, int]:
    if not sa.inspect(conn).get_table_names() or "organization_members" not in sa.inspect(conn).get_table_names():
        return {}
    rows = conn.execute(
        sa.text(
            "SELECT organization_id, user_id FROM organization_members "
            "WHERE organization_id IS NOT NULL AND user_id IS NOT NULL "
            "ORDER BY CASE WHEN role = 'owner' THEN 0 ELSE 1 END, id ASC"
        )
    ).fetchall()
    mapping: dict[int, int] = {}
    for org_id, uid in rows:
        mapping.setdefault(int(org_id), int(uid))
    return mapping


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())
    fallback_uid = _first_user_id(conn)
    org_owners = _org_owner_map(conn)

    # 1. 数据回填：无 user_id 的行归属其组织 owner，再兜底到首个用户；绝不静默丢数据
    for table in ORG_TABLES:
        if table not in tables:
            continue
        for org_id, uid in org_owners.items():
            conn.execute(
                sa.text(f"UPDATE {table} SET user_id = :uid WHERE user_id IS NULL AND organization_id = :org_id"),
                {"uid": uid, "org_id": org_id},
            )
        if fallback_uid is not None:
            conn.execute(sa.text(f"UPDATE {table} SET user_id = :uid WHERE user_id IS NULL"), {"uid": fallback_uid})

    # 2. scheduled_posts 增加 user_id 并从所属 campaign 回填
    if "scheduled_posts" in tables:
        sp_cols = {c["name"] for c in inspector.get_columns("scheduled_posts")}
        if "user_id" not in sp_cols:
            with op.batch_alter_table("scheduled_posts") as batch_op:
                batch_op.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        conn.execute(
            sa.text(
                "UPDATE scheduled_posts SET user_id = ("
                "  SELECT sc.user_id FROM social_campaigns sc WHERE sc.id = scheduled_posts.campaign_id"
                ") WHERE user_id IS NULL"
            )
        )
        if fallback_uid is not None:
            conn.execute(sa.text("UPDATE scheduled_posts SET user_id = :uid WHERE user_id IS NULL"), {"uid": fallback_uid})

    # 3. 删除组织外键/索引/列，收紧 user_id NOT NULL
    for table in ORG_TABLES:
        if table not in tables:
            continue
        all_idx = sa.inspect(conn).get_indexes(table)
        drop_idx_names = {ix["name"] for ix in all_idx if ix["name"] and ("organization" in ix["name"] or "org_" in ix["name"])}
        keep_idx_names = {ix["name"] for ix in all_idx if ix["name"] and ix["name"] not in drop_idx_names}
        with op.batch_alter_table(table, recreate="always") as batch_op:
            for name in drop_idx_names:
                batch_op.drop_index(name)
            for fk in sa.inspect(conn).get_foreign_keys(table):
                if fk.get("name") and ("organization" in str(fk.get("referred_table")) or "organization_id" in fk.get("constrained_columns", [])):
                    batch_op.drop_constraint(fk["name"], type_="foreignkey")
            if "organization_id" in {c["name"] for c in sa.inspect(conn).get_columns(table)}:
                batch_op.drop_column("organization_id")
            batch_op.alter_column("user_id", existing_type=sa.Integer(), nullable=False)
            user_idx = f"idx_{table}_user_created_at"
            if user_idx not in keep_idx_names:
                batch_op.create_index(user_idx, ["user_id", "created_at"], unique=False)

    if "scheduled_posts" in tables:
        sp_keep_idx = {ix["name"] for ix in sa.inspect(conn).get_indexes("scheduled_posts")}
        with op.batch_alter_table("scheduled_posts", recreate="always") as batch_op:
            batch_op.alter_column("user_id", existing_type=sa.Integer(), nullable=False)
            if "idx_scheduled_posts_user_status_sched" not in sp_keep_idx:
                batch_op.create_index("idx_scheduled_posts_user_status_sched", ["user_id", "status", "scheduled_at"], unique=False)

    # 4. 删除组织表
    if "organization_members" in tables:
        op.drop_table("organization_members")
    if "organizations" in tables:
        op.drop_table("organizations")

    # 5. 长文产物表
    if "articles" not in tables:
        op.create_table(
            "articles",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("thread_id", sa.String(), nullable=True),
            sa.Column("title", sa.String(length=300), nullable=False),
            sa.Column("slug", sa.String(length=200), nullable=True),
            sa.Column("main_keyword", sa.String(length=300), nullable=True),
            sa.Column("language", sa.String(length=16), nullable=True, server_default="en"),
            sa.Column("content_md", sa.Text(), nullable=False),
            sa.Column("meta_json", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_articles_id", "articles", ["id"])
        op.create_index("ix_articles_thread_id", "articles", ["thread_id"])
        op.create_index("idx_articles_user_created_at", "articles", ["user_id", "created_at"])


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())

    if "articles" in tables:
        op.drop_index("idx_articles_user_created_at", table_name="articles")
        op.drop_index("ix_articles_thread_id", table_name="articles")
        op.drop_index("ix_articles_id", table_name="articles")
        op.drop_table("articles")

    if "organizations" not in tables:
        op.create_table(
            "organizations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_organizations_id", "organizations", ["id"])
        op.create_index("ix_organizations_name", "organizations", ["name"])
    if "organization_members" not in tables:
        op.create_table(
            "organization_members",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=True),
            sa.Column("role", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_organization_members_id", "organization_members", ["id"])

    for table in ORG_TABLES:
        if table not in tables:
            continue
        with op.batch_alter_table(table, recreate="always") as batch_op:
            cols = {c["name"] for c in sa.inspect(conn).get_columns(table)}
            if "organization_id" not in cols:
                batch_op.add_column(sa.Column("organization_id", sa.Integer(), nullable=True))
                batch_op.create_foreign_key(
                    f"fk_{table}_organization_id", "organizations", ["organization_id"], ["id"]
                )
            batch_op.alter_column("user_id", existing_type=sa.Integer(), nullable=True)

    if "scheduled_posts" in tables:
        with op.batch_alter_table("scheduled_posts", recreate="always") as batch_op:
            batch_op.alter_column("user_id", existing_type=sa.Integer(), nullable=True)
