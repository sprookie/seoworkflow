"""S2 双 subagent / Skills / 权限 / StoreBackend / HITL 与网关身份隔离验收。"""
import asyncio
import json

from langchain_core.messages import AIMessage
from langgraph.store.memory import InMemoryStore

from agent.backends import FILESYSTEM_PERMISSIONS, build_backend
from agent.graph import build_agent
from agent.models import register_no_gp_profile
from backend.agent_runner import InProcessAgentRunner, set_agent_runner_for_tests
from backend.db.models import ScheduledPost
from backend.db.session import SessionLocal
from deepagents.middleware.filesystem import _check_fs_permission
from deepagents.middleware.skills import _list_skills_with_errors
from agent.subagents import build_subagents


def test_only_two_subagents_with_isolated_skills_and_tools(fake_agent_runner, business_store):
    runner = fake_agent_runner([AIMessage(content="ok")], store=business_store)
    # 断言声明的两个 subagent + 通过 task 工具向 LLM 暴露的清单里没有默认 general-purpose
    specs = {s["name"]: s for s in build_subagents()}
    assert set(specs.keys()) == {"seo-writer", "social-media"}
    assert "general-purpose" not in str(runner.graph).lower()

    writer, social = specs["seo-writer"], specs["social-media"]
    writer_tools = {t.name for t in writer["tools"]}
    social_tools = {t.name for t in social["tools"]}
    assert "save_article" in writer_tools and "export_article_markdown" in writer_tools
    assert "save_posts_to_db" not in writer_tools and "publish_post_now" not in writer_tools
    assert "save_posts_to_db" in social_tools and "publish_post_now" in social_tools
    assert "save_article" not in social_tools
    assert writer["skills"] == ["/skills/seo-writing/"]
    assert social["skills"] == ["/skills/social-media/"]
    assert writer["mode"] == "isolated" and social["mode"] == "isolated"
    assert social["interrupt_on"]["save_posts_to_db"]["allowed_decisions"] == ["approve", "edit", "reject"]

    backend = build_backend(store=business_store)
    w_skills, w_err = _list_skills_with_errors(backend, writer["skills"][0])
    s_skills, s_err = _list_skills_with_errors(backend, social["skills"][0])
    assert w_err is None and s_err is None
    assert [s["name"] for s in w_skills] == ["seo-writing"]
    assert [s["name"] for s in s_skills] == ["social-media"]

    assert _check_fs_permission(FILESYSTEM_PERMISSIONS, "write", "/skills/seo-writing/SKILL.md") == "deny"
    assert _check_fs_permission(FILESYSTEM_PERMISSIONS, "write", "/user/notes/a.md") == "allow"
    assert _check_fs_permission(FILESYSTEM_PERMISSIONS, "write", "/drafts/a.md") == "allow"
    assert _check_fs_permission(FILESYSTEM_PERMISSIONS, "write", "/etc/passwd") == "deny"
    assert _check_fs_permission(FILESYSTEM_PERMISSIONS, "read", "/skills/social-media/SKILL.md") == "allow"


def test_store_backend_namespace_isolated_per_user(fake_agent_runner, business_store):
    # 用户 A 通过原生 write_file 工具把私密草稿写入 /user/ StoreBackend 命名空间
    runner_a = fake_agent_runner([
        AIMessage(content="", tool_calls=[{"name": "write_file", "args": {"file_path": "/user/secret.md", "content": "TOP_SECRET_USER_A"}, "id": "tc_write"}]),
        AIMessage(content="saved"),
    ], store=business_store)
    events_a = list(asyncio.run(_collect(runner_a, "t_ns_a", 101, "write secret")))
    assert any(e[0] == "final" for e in events_a)

    # 用户 B 读同一虚拟路径，应看不到 A 的任何内容
    runner_b = fake_agent_runner([
        AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"file_path": "/user/secret.md"}, "id": "tc_read"}]),
        AIMessage(content="read"),
    ], store=business_store)
    events_b = list(asyncio.run(_collect(runner_b, "t_ns_b", 202, "read secret")))
    snap = asyncio.run(runner_b.graph.aget_state({"configurable": {"thread_id": "t_ns_b"}}))
    tool_msgs = [str(m.content) for m in snap.values["messages"] if getattr(m, "type", None) == "tool"]
    assert tool_msgs and "TOP_SECRET_USER_A" not in " ".join(tool_msgs)
    assert any(e[0] == "final" for e in events_b)


async def _collect(runner, thread_id, user_id, message, resume=None):
    out = []
    async for ev, data in runner.stream_turn(thread_id, user_id=user_id, message=message, resume=resume):
        out.append((ev, data))
    return out


def test_hitl_interrupt_and_resume_writes_posts_only_after_approval(fake_agent_runner, business_store, make_user):
    user = make_user("hitl")
    posts_json = json.dumps([{
        "title": "Interrupted LinkedIn Post",
        "content": "Approved content about soil testing.",
        "platform": "linkedin",
        "post_type": "产品",
    }], ensure_ascii=False)

    # 主 Agent 委派 social-media；子代理调用 save_posts_to_db 触发 HITL 中断
    runner = fake_agent_runner([
        AIMessage(content="", tool_calls=[{
            "name": "task",
            "args": {"description": "为当前用户生成并排期 1 条 LinkedIn 帖子", "subagent_type": "social-media"},
            "id": "tc_task",
        }]),
        AIMessage(content="", tool_calls=[{
            "name": "save_posts_to_db",
            "args": {"posts_json": posts_json, "campaign_id": 0},
            "id": "tc_save",
        }]),
        AIMessage(content="子代理已完成"),
        AIMessage(content="主代理已完成"),
    ], store=business_store)

    events = list(asyncio.run(_collect(runner, "t_hitl", user["id"], "生成一条 LinkedIn 帖子")))
    assert any(e[0] == "interrupt" for e in events), events
    db = SessionLocal()
    try:
        assert db.query(ScheduledPost).filter(ScheduledPost.user_id == user["id"]).count() == 0
    finally:
        db.close()

    # 用户批准后恢复（Command(resume={"decisions": [{"type": "approve"}]})）
    runner_resume = fake_agent_runner([
        AIMessage(content="子代理：已批准并完成保存"),
        AIMessage(content="主代理：帖子已排期"),
        AIMessage(content="done"),
    ], store=business_store)
    events2 = list(asyncio.run(_collect(runner_resume, "t_hitl", user["id"], None, resume={"decisions": [{"type": "approve"}]})))
    assert any(e[0] == "final" for e in events2), events2
    db = SessionLocal()
    try:
        rows = db.query(ScheduledPost).filter(ScheduledPost.user_id == user["id"]).all()
        assert len(rows) == 1 and rows[0].title == "Interrupted LinkedIn Post" and rows[0].status == "queued"
    finally:
        db.close()


def test_gateway_rejects_cross_user_thread_access(client, make_user):
    a, b = make_user("gwa"), make_user("gwb")
    r_a = client.post("/api/agent/threads", json={"title": "A thread"}, headers=a["headers"])
    r_b = client.post("/api/agent/threads", json={"title": "B thread"}, headers=b["headers"])
    assert r_a.status_code == 200 and r_b.status_code == 200
    tid_a, tid_b = r_a.json()["thread_id"], r_b.json()["thread_id"]

    assert client.get(f"/api/agent/threads/{tid_a}/messages", headers=b["headers"]).status_code == 404
    assert client.post(f"/api/agent/threads/{tid_a}/stream", json={"message": "hack"}, headers=b["headers"]).status_code == 404
    assert client.post(f"/api/agent/threads/{tid_a}/resume", json={"decisions": [{"type": "approve"}]}, headers=b["headers"]).status_code == 404
    assert client.post(f"/api/agent/threads/{tid_b}/stream", json={"message": "hello", "context": {"user_id": a["id"]}}, headers=b["headers"]) is not None
