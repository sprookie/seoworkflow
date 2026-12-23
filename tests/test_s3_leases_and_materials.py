"""S3 租约、素材用户命名空间、排期领取与过期租约回收验收。"""
import io
import json
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from conftest import _run_tools_as

from backend.leases import InMemoryLeaseManager
from backend.materials import ingest_material_bytes


def test_lease_manager_mutual_exclusion_renew_release():
    m = InMemoryLeaseManager()
    lease = m.acquire("agent:lease:thread:t1", ttl_seconds=30)
    assert lease is not None
    assert m.acquire("agent:lease:thread:t1", ttl_seconds=30) is None
    assert m.renew(lease) is True
    assert m.release(lease) is True
    assert m.release(lease) is False
    assert m.acquire("agent:lease:thread:t1", ttl_seconds=30) is not None


def test_material_ingestion_safe_extract_and_namespace_isolation(business_store, make_user):
    a, b = make_user("mata"), make_user("matb")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("README.md", "Brand: Acme Instruments. Tone: precise and practical.")
        zf.writestr("../evil.txt", "SHOULD NEVER BE EXTRACTED")
    result = ingest_material_bytes(user_id=a["id"], filename="brand.zip", data=buf.getvalue(), store=business_store)
    assert result["parsed_count"] == 1
    doc_key = result["documents"][0]["doc_key"]
    assert "../" not in doc_key
    assert all("evil" not in d["filename"] for d in result["documents"])

    from agent.tools import list_materials, read_material

    out_a = _run_tools_as(a["id"], [
        {"name": "list_materials", "args": {}, "id": "tc1"},
        {"name": "read_material", "args": {"doc_key": doc_key}, "id": "tc2"},
    ], [list_materials, read_material])
    assert doc_key in out_a[0] and "Acme Instruments" in out_a[1]

    out_b = _run_tools_as(b["id"], [
        {"name": "list_materials", "args": {}, "id": "tc1"},
        {"name": "read_material", "args": {"doc_key": doc_key}, "id": "tc2"},
    ], [list_materials, read_material])
    assert json.loads(out_b[0])["count"] == 0
    assert "无权访问" in out_b[1]


def test_scheduler_claims_due_posts_once_and_reaps_expired_runs(make_user, monkeypatch):
    import backend.publishing as pub
    from backend.db.models import AgentRun, ScheduledPost
    from backend.db.session import SessionLocal

    user = make_user("sched")
    db = SessionLocal()
    try:
        due = ScheduledPost(user_id=user["id"], platform="linkedin", title="due", content="c", status="queued", scheduled_at=datetime.utcnow() - timedelta(minutes=2))
        future = ScheduledPost(user_id=user["id"], platform="linkedin", title="future", content="c", status="queued", scheduled_at=datetime.utcnow() + timedelta(days=1))
        expired = AgentRun(id="run_expired", user_id=user["id"], thread_id="t_exp", status="running", lease_expires_at=datetime.utcnow() - timedelta(minutes=10))
        db.add_all([due, future, expired])
        db.commit()
        due_id, future_id = due.id, future.id
    finally:
        db.close()

    monkeypatch.setattr(pub, "enqueue_publish_post", lambda post_id, user_id: f"job-{post_id}")
    assert pub.claim_and_enqueue_due_posts() == [f"job-{due_id}"]
    assert pub.claim_and_enqueue_due_posts() == []

    from backend.scheduler import reap_expired_agent_leases
    assert reap_expired_agent_leases() >= 1

    db = SessionLocal()
    try:
        assert db.query(ScheduledPost).filter(ScheduledPost.id == due_id).first().status == "publishing"
        assert db.query(ScheduledPost).filter(ScheduledPost.id == future_id).first().status == "queued"
        assert db.query(AgentRun).filter(AgentRun.id == "run_expired").first().status == "error"
    finally:
        db.close()
