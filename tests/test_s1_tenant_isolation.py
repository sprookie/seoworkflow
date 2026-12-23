"""S1 用户级租户收口验收测试：跨用户读写全部隔离，工具从 runtime 取 user_id。"""
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from langchain_core.messages import AIMessage
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain.agents import create_agent
import pytest
from sqlalchemy.orm import Session

from backend.db.models import Article, Image, ScheduledPost, SocialCampaign, Thread
from backend.db.session import SessionLocal


class _FakeToolModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def _run_tools_as(user_id: int, tool_calls: list[dict], tools: list) -> list[str]:
    messages = [AIMessage(content="", tool_calls=[tc]) for tc in tool_calls] + [AIMessage(content="done")]
    agent = create_agent(model=_FakeToolModel(messages=iter(messages)), tools=tools, context_schema=dict)
    out = agent.invoke({"messages": [("user", "run")]}, context={"user_id": user_id})
    return [m.content for m in out["messages"] if getattr(m, "type", None) == "tool"]


def test_register_creates_no_org(client):
    r = client.post("/auth/register", json={"username": f"reg_{os.urandom(4).hex()}", "password": "Passw0rd!"})
    assert r.status_code == 200
    assert "org_id" not in r.json() and "id" in r.json()


def test_x_org_id_header_ignored_and_brand_profiles_isolated(client, make_user):
    a, b = make_user("alice"), make_user("bob")
    headers_a = {**a["headers"], "X-Org-ID": "99999"}
    r = client.post("/api/brand-profiles", json={"name": "BP-A", "profile": {"tone": "pro"}}, headers=headers_a)
    assert r.status_code == 200
    bp_id = r.json()["id"]

    # B 携带任意 X-Org-ID 也无法看到 A 的品牌档案
    b_headers = {**b["headers"], "X-Org-ID": "1"}
    assert client.get("/api/brand-profiles", headers=b_headers).json() == []
    assert client.put(f"/api/brand-profiles/{bp_id}", json={"name": "hack"}, headers=b["headers"]).status_code == 404
    assert client.delete(f"/api/brand-profiles/{bp_id}", headers=b["headers"]).status_code == 404
    assert client.put(f"/api/brand-profiles/{bp_id}", json={"name": "BP-A2"}, headers=a["headers"]).status_code == 200


def test_threads_isolated_and_thread_id_hijack_blocked(client, make_user):
    a, b = make_user(), make_user()
    tid = f"thread-{os.urandom(4).hex()}"
    assert client.post("/api/threads", json={"thread_id": tid, "product_name": "A"}, headers=a["headers"]).status_code == 200
    assert client.post("/api/threads", json={"thread_id": tid, "product_name": "B"}, headers=b["headers"]).status_code == 409

    b_threads = client.get("/api/threads", headers=b["headers"]).json()
    assert all(t["thread_id"] != tid for t in b_threads)
    assert client.delete(f"/api/threads/{tid}", headers=b["headers"]).status_code == 404
    assert client.delete(f"/api/threads/{tid}", headers=a["headers"]).status_code == 200


def test_image_ownership_and_no_filesystem_leak(client, make_user, tmp_path, monkeypatch):
    import backend.images as img_mod

    monkeypatch.setattr(img_mod, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(img_mod, "GENERATED_DIR", str(tmp_path))

    a, b = make_user(), make_user()
    a_file = tmp_path / f"user_{a['id']}_secret.png"
    a_file.write_bytes(b"a-image-bytes")
    orphan_file = tmp_path / "generated_img_unowned.png"
    orphan_file.write_bytes(b"orphan")

    db = SessionLocal()
    try:
        row = Image(user_id=a["id"], filepath=str(a_file), prompt="secret")
        db.add(row)
        db.commit()
    finally:
        db.close()

    # B 图库为空，即使磁盘上有孤儿文件也不返回
    assert client.get("/api/gallery", headers=b["headers"]).json() == []
    assert client.get(f"/image/{a_file.name}", headers=b["headers"]).status_code == 404
    assert client.get(f"/image/{orphan_file.name}", headers=b["headers"]).status_code == 404
    assert client.delete("/delete", params={"filename": a_file.name}, headers=b["headers"]).status_code == 404
    assert a_file.exists()

    # A 本人可读、可删
    assert client.get(f"/image/{a_file.name}", headers=a["headers"]).status_code == 200
    assert client.delete("/delete", params={"filename": a_file.name}, headers=a["headers"]).status_code == 200
    assert not a_file.exists()


def test_social_posts_and_campaigns_isolated_including_standalone(client, make_user):
    a, b = make_user(), make_user()
    db = SessionLocal()
    try:
        camp_a = SocialCampaign(user_id=a["id"], name="A-Camp", status="done")
        db.add(camp_a)
        db.commit()
        db.refresh(camp_a)
        p_a = ScheduledPost(user_id=a["id"], campaign_id=camp_a.id, platform="linkedin", title="A post", content="A content", status="draft")
        db.add(p_a)
        db.commit()
        camp_a_id, post_a_id = camp_a.id, p_a.id
    finally:
        db.close()

    assert client.get(f"/api/social/campaigns/{camp_a_id}", headers=b["headers"]).status_code == 404

    # B 调工具写入 A 的 campaign_id 必须被拒绝
    from backend.tools import save_posts_to_db, get_campaign_posts
    out_b = _run_tools_as(b["id"], [
        {"name": "save_posts_to_db", "args": {"posts_json": '[{"title":"evil","content":"x"}]', "campaign_id": camp_a_id}, "id": "tc1"},
        {"name": "get_campaign_posts", "args": {"campaign_id": camp_a_id}, "id": "tc2"},
    ], [save_posts_to_db, get_campaign_posts])
    assert "不属于当前用户" in out_b[0]
    assert "无权访问" in out_b[1]

    # B 自己写独立帖子并正常在日历中可见、可改、可删
    out_standalone = _run_tools_as(b["id"], [
        {"name": "save_posts_to_db", "args": {"posts_json": '[{"title":"B standalone","content":"b body","platform":"linkedin"}]', "campaign_id": 0}, "id": "tc1"}
    ], [save_posts_to_db])
    saved_b_id = json.loads(out_standalone[0])["post_ids"][0]

    b_posts = client.get("/api/social/posts", headers=b["headers"]).json()["posts"]
    b_post_ids = {p["id"] for p in b_posts}
    assert saved_b_id in b_post_ids and post_a_id not in b_post_ids

    assert client.put(f"/api/social/posts/{post_a_id}", json={"content": "hack", "scheduled_at": "2027-01-01T10:00:00"}, headers=b["headers"]).status_code == 404
    assert client.delete(f"/api/social/posts/{post_a_id}", headers=b["headers"]).status_code == 404
    assert client.delete(f"/api/social/posts/{saved_b_id}", headers=b["headers"]).status_code == 200


def test_articles_and_markdown_export_isolated(client, make_user):
    from backend.tools import save_article, export_article_markdown

    a, b = make_user(), make_user()
    out_a = _run_tools_as(a["id"], [
        {"name": "save_article", "args": {"title": "Precision Soil pH Guide", "content_md": "## Why pH matters\n\nSoil acidity basics.", "main_keyword": "soil ph"}, "id": "tc1"}
    ], [save_article])
    article_id = json.loads(out_a[0])["article_id"]

    # 跨用户工具读取与导出被拒
    from backend.tools import get_article
    cross = _run_tools_as(b["id"], [
        {"name": "get_article", "args": {"article_id": article_id}, "id": "tc1"},
        {"name": "export_article_markdown", "args": {"article_id": article_id}, "id": "tc2"},
    ], [get_article, export_article_markdown])
    assert "无权访问" in cross[0] and "无权访问" in cross[1]

    # API 导出 Markdown
    r_exp = client.get(f"/api/articles/{article_id}/export", headers=a["headers"])
    assert r_exp.status_code == 200
    assert r_exp.headers["content-type"].startswith("text/markdown")
    assert ".md" in r_exp.headers["content-disposition"]
    assert r_exp.text.startswith("---") and 'title: "Precision Soil pH Guide"' in r_exp.text
    assert "## Why pH matters" in r_exp.text

    assert client.get(f"/api/articles/{article_id}/export", headers=b["headers"]).status_code == 404
    assert client.get(f"/api/articles/{article_id}", headers=b["headers"]).status_code == 404
    assert all(a_item["id"] != article_id for a_item in client.get("/api/articles", headers=b["headers"]).json())


def test_alembic_legacy_org_upgrade_and_downgrade():
    tmpdir = tempfile.mkdtemp(prefix="s1_alembic_")
    db_path = Path(tmpdir) / "legacy.db"
    env = dict(os.environ)
    env["POSTGRES_URI"] = ""
    env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    py = sys.executable
    repo_root = str(Path(__file__).resolve().parents[1])

    subprocess.run([py, "-m", "alembic", "upgrade", "0005_post_title_type"], env=env, cwd=repo_root, check=True, capture_output=True)
    import sqlite3
    conn = sqlite3.connect(str(db_path))
    conn.executescript("""
        INSERT INTO users (id, username, hashed_password) VALUES (1, 'u1', 'x'), (2, 'u2', 'y');
        INSERT INTO organizations (id, name) VALUES (10, 'orgA'), (20, 'orgB');
        INSERT INTO organization_members (user_id, organization_id, role) VALUES (2, 20, 'owner');
        INSERT INTO threads (thread_id, user_id, organization_id) VALUES ('t-null', NULL, 20), ('t-1', 1, 10);
        INSERT INTO brand_profiles (organization_id, user_id, name) VALUES (20, NULL, 'bp20');
        INSERT INTO social_campaigns (user_id, organization_id, name) VALUES (1, 10, 'c1');
        INSERT INTO scheduled_posts (campaign_id, platform, content) VALUES (1, 'linkedin', 'hi');
    """)
    conn.commit()
    conn.close()

    subprocess.run([py, "-m", "alembic", "upgrade", "head"], env=env, cwd=repo_root, check=True, capture_output=True)
    conn = sqlite3.connect(str(db_path))
    assert conn.execute("SELECT user_id FROM threads WHERE thread_id='t-null'").fetchone()[0] == 2
    assert conn.execute("SELECT user_id FROM brand_profiles WHERE name='bp20'").fetchone()[0] == 2
    assert conn.execute("SELECT user_id FROM scheduled_posts").fetchone()[0] == 1
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "organizations" not in tables and "organization_members" not in tables and "articles" in tables
    conn.close()

    subprocess.run([py, "-m", "alembic", "downgrade", "0005_post_title_type"], env=env, cwd=repo_root, check=True, capture_output=True)
    conn = sqlite3.connect(str(db_path))
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "organizations" in tables and "articles" not in tables
    conn.close()
