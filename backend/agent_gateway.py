"""统一 Agent 网关（替代旧 workflow.py 的 SSE 轮询、_THREAD_* 缓存与 10s 中断抑制窗口）。

安全保证：
1. 所有接口强制校验 JWT `type=access`；
2. 所有 thread / run 查询强制 `user_id == current_user.id`，跨用户一律 404；
3. 调用 Agent 时强制注入 `context={"user_id": current_user.id}`，客户端无法伪造；
4. 并发控制用 Redis SET NX PX 租约 + `agent_runs` 表，租约随 TTL 过期自动回收；
5. HITL 暂停/恢复交给 DeepAgents `interrupt_on` + LangGraph Checkpointer，彻底无时间窗口启发式。
"""

import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from redis import Redis
from sqlalchemy.orm import Session

from backend.agent_runner import get_agent_runner
from backend.auth import get_current_user
from backend.config import REDIS_URL
from backend.db.models import AgentRun, SocialCampaign, Thread, User
from backend.db.session import SessionLocal, get_db
from backend.leases import InMemoryLeaseManager, RedisLeaseManager

router = APIRouter(prefix="/api/agent", tags=["agent"])

MAX_CONCURRENT_RUNS_PER_USER = int(os.getenv("MAX_CONCURRENT_RUNS_PER_USER", "3"))
RUN_LEASE_TTL_SECONDS = int(os.getenv("AGENT_RUN_LEASE_TTL_SECONDS", "120"))

_LEASE_MANAGER = None


def get_lease_manager():
    global _LEASE_MANAGER
    if _LEASE_MANAGER is not None:
        return _LEASE_MANAGER
    if os.getenv("AGENT_LEASE_MODE", "redis").lower() == "memory":
        _LEASE_MANAGER = InMemoryLeaseManager()
        return _LEASE_MANAGER
    try:
        r = Redis.from_url(REDIS_URL, decode_responses=True, socket_connect_timeout=1, socket_timeout=2)
        r.ping()
        _LEASE_MANAGER = RedisLeaseManager(r)
    except Exception:
        if os.getenv("ALLOW_INSECURE_DEV_SECRET", "").lower() in {"1", "true", "yes"}:
            _LEASE_MANAGER = InMemoryLeaseManager()
        else:
            raise HTTPException(status_code=503, detail="Lease manager (Redis) unavailable")
    return _LEASE_MANAGER


def set_lease_manager_for_tests(manager: Any) -> None:
    global _LEASE_MANAGER
    _LEASE_MANAGER = manager


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _owned_thread(db: Session, thread_id: str, user_id: int) -> Thread:
    t = db.query(Thread).filter(Thread.thread_id == thread_id, Thread.user_id == user_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Thread not found")
    return t


class ThreadCreateBody(BaseModel):
    title: Optional[str] = "新会话"
    thread_id: Optional[str] = None


class AgentRunBody(BaseModel):
    message: str = Field(min_length=1, max_length=50000)
    run_kind: Literal["chat", "campaign"] = "chat"
    campaign_id: Optional[int] = None
    campaign_name: Optional[str] = None


class ResumeBody(BaseModel):
    decisions: list[dict[str, Any]]
    interrupt_id: Optional[str] = None


class CancelBody(BaseModel):
    run_id: Optional[str] = None


def _validate_decisions(decisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    allowed_types = {"approve", "edit", "reject", "respond"}
    out = []
    for d in decisions or []:
        if not isinstance(d, dict) or d.get("type") not in allowed_types:
            raise HTTPException(status_code=400, detail=f"Invalid HITL decision type: {d}")
        out.append(d)
    if not out:
        raise HTTPException(status_code=400, detail="decisions must not be empty")
    return out


def _check_and_count_user_concurrency(db: Session, user_id: int) -> None:
    # 先把租约已过期的遗留 running/queued 记录回收为 error，防止崩溃残留占满并发额度
    stale_cutoff = _utcnow() - timedelta(seconds=RUN_LEASE_TTL_SECONDS)
    stale_runs = (
        db.query(AgentRun)
        .filter(
            AgentRun.user_id == user_id,
            AgentRun.status.in_(["queued", "running"]),
            AgentRun.lease_expires_at.isnot(None),
            AgentRun.lease_expires_at < stale_cutoff,
        )
        .all()
    )
    for r in stale_runs:
        r.status = "error"
        r.error = "Run lease expired (worker unavailable or crashed)"
    if stale_runs:
        db.commit()

    active = (
        db.query(AgentRun)
        .filter(AgentRun.user_id == user_id, AgentRun.status.in_(["queued", "running"]))
        .count()
    )
    if active >= MAX_CONCURRENT_RUNS_PER_USER:
        raise HTTPException(status_code=429, detail=f"Too many concurrent runs (limit {MAX_CONCURRENT_RUNS_PER_USER})")


def _touch_run(db: Session, run_id: str, **fields: Any) -> None:
    r = db.query(AgentRun).filter(AgentRun.id == run_id).first()
    if r:
        for k, v in fields.items():
            setattr(r, k, v)
        r.updated_at = _utcnow()
        db.commit()


async def _heartbeat_loop(db: Session, run_id: str, lease, manager, cancel_flag: dict[str, bool]) -> None:
    try:
        while not cancel_flag["stop"]:
            await asyncio.sleep(min(10.0, RUN_LEASE_TTL_SECONDS / 3))
            if cancel_flag["stop"]:
                break
            manager.renew(lease)
            _touch_run(db, run_id, lease_expires_at=_utcnow() + timedelta(seconds=RUN_LEASE_TTL_SECONDS))
            fresh = db.query(AgentRun).filter(AgentRun.id == run_id).first()
            if fresh and fresh.cancel_requested and not cancel_flag.get("cancelled"):
                cancel_flag["cancelled"] = True
                cancel_flag["stop"] = True
                runner = get_agent_runner()
                try:
                    await runner.cancel(fresh.thread_id)
                except Exception:
                    pass
                break
    except asyncio.CancelledError:
        return
    except Exception:
        return


async def _iter_turn(
    *,
    thread_id: str,
    user_id: int,
    run_id: str,
    message: Optional[str],
    resume: Any,
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    manager = get_lease_manager()
    lease = manager.acquire(f"agent:lease:thread:{thread_id}", ttl_seconds=RUN_LEASE_TTL_SECONDS)
    if lease is None:
        busy_db = SessionLocal()
        try:
            _touch_run(busy_db, run_id, status="error", error="Thread lease busy")
        finally:
            busy_db.close()
        yield ("error", {"message": "Another turn is already running on this thread (lease held)"})
        return

    db = SessionLocal()
    cancel_flag = {"stop": False, "cancelled": False}
    hb_task = asyncio.create_task(_heartbeat_loop(db, run_id, lease, manager, cancel_flag))
    runner = get_agent_runner()
    final_status = "done"
    final_payload: dict[str, Any] = {}
    try:
        _touch_run(db, run_id, status="running", lease_owner=lease.token, lease_expires_at=_utcnow() + timedelta(seconds=RUN_LEASE_TTL_SECONDS))
        async for ev, data in runner.stream_turn(thread_id, user_id=user_id, message=message, resume=resume):
            yield (ev, data)
            if ev in {"final", "error", "interrupt"}:
                if ev == "final":
                    final_status = "done"
                    final_payload = {"result_preview": (data.get("reply") or "")[:4000]}
                    if data.get("external_run_id"):
                        final_payload["external_run_id"] = data["external_run_id"]
                elif ev == "interrupt":
                    final_status = "interrupted"
                    final_payload = {"result_preview": json.dumps(data.get("interrupts", []), ensure_ascii=False, default=str)[:4000]}
                else:
                    final_status = "error"
                    final_payload = {"error": str(data.get("message") or "agent error")[:4000]}
                break
            if cancel_flag["stop"]:
                break

        # 若因取消跳出而未收到 final，再查一次当前中断状态
        if not final_payload:
            pending = await runner.get_pending_interrupts(thread_id)
            final_status = "interrupted" if pending else "cancelled"
    except asyncio.CancelledError:
        final_status = "cancelled"
        try:
            await runner.cancel(thread_id)
        except Exception:
            pass
        yield ("cancelled", {"status": "cancelled"})
    finally:
        cancel_flag["stop"] = True
        hb_task.cancel()
        if final_status == "cancelled" or cancel_flag["cancelled"]:
            final_status = "cancelled"
        _touch_run(db, run_id, status=final_status, lease_owner=None, lease_expires_at=None, **final_payload)
        t = db.query(Thread).filter(Thread.thread_id == thread_id, Thread.user_id == user_id).first()
        if t:
            t.last_state_updated_at = _utcnow()
            t.run_status = final_status
            if final_status in {"done", "interrupted", "cancelled"}:
                t.status = "active" if final_status != "cancelled" else "stopped"
            db.commit()
        db.close()
        manager.release(lease)


@router.post("/threads")
async def create_agent_thread(
    body: ThreadCreateBody,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thread_id = body.thread_id or f"th_{uuid.uuid4().hex}"
    existing = db.query(Thread).filter(Thread.thread_id == thread_id).first()
    if existing:
        if existing.user_id != current_user.id:
            raise HTTPException(status_code=409, detail="Thread ID already in use")
        return {"thread_id": existing.thread_id, "status": existing.status, "created_at": existing.created_at.isoformat()}

    runner = get_agent_runner()
    await runner.ensure_thread(thread_id)
    t = Thread(
        thread_id=thread_id,
        user_id=current_user.id,
        product_name=body.title or "新会话",
        app_type="content_agent",
        status="active",
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return {"thread_id": t.thread_id, "status": t.status, "created_at": t.created_at.isoformat()}


@router.get("/threads")
def list_agent_threads(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Thread)
        .filter(Thread.user_id == current_user.id)
        .order_by(Thread.created_at.desc())
        .limit(100)
        .all()
    )
    return {
        "threads": [
            {"thread_id": t.thread_id, "title": t.product_name or "", "status": t.status, "run_status": t.run_status, "created_at": t.created_at.isoformat()}
            for t in rows
        ]
    }


@router.get("/threads/{thread_id}/messages")
async def get_thread_messages(
    thread_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_thread(db, thread_id, current_user.id)
    runner = get_agent_runner()
    messages = await runner.get_messages(thread_id)
    interrupts = await runner.get_pending_interrupts(thread_id)
    return {"thread_id": thread_id, "messages": messages, "interrupts": interrupts}


def _sse_stream(aiter: AsyncIterator[tuple[str, dict[str, Any]]]) -> StreamingResponse:
    async def gen():
        async for ev, data in aiter:
            yield f"event: {ev}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/threads/{thread_id}/stream")
async def stream_agent_turn(
    thread_id: str,
    body: AgentRunBody,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_thread(db, thread_id, current_user.id)
    _check_and_count_user_concurrency(db, current_user.id)
    run = AgentRun(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        thread_id=thread_id,
        run_kind=body.run_kind,
        status="queued",
        campaign_id=body.campaign_id,
    )
    db.add(run)
    db.commit()
    return _sse_stream(_iter_turn(thread_id=thread_id, user_id=current_user.id, run_id=run.id, message=body.message, resume=None))


@router.post("/threads/{thread_id}/resume")
async def resume_agent_hitl(
    thread_id: str,
    body: ResumeBody,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_thread(db, thread_id, current_user.id)
    decisions = _validate_decisions(body.decisions)
    pending = await get_agent_runner().get_pending_interrupts(thread_id)
    if not pending:
        raise HTTPException(status_code=409, detail="No pending HITL interrupt on this thread")
    resume_cmd: Any = {"decisions": decisions}
    if body.interrupt_id:
        if not any(p.get("interrupt_id") == body.interrupt_id for p in pending):
            raise HTTPException(status_code=404, detail="Interrupt ID not found")
        resume_cmd = {body.interrupt_id: {"decisions": decisions}}
    elif len(pending) > 1:
        resume_cmd = {str(pending[0]["interrupt_id"]): {"decisions": decisions}}
    run = AgentRun(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        thread_id=thread_id,
        run_kind="resume",
        status="queued",
    )
    db.add(run)
    db.commit()
    return _sse_stream(_iter_turn(thread_id=thread_id, user_id=current_user.id, run_id=run.id, message=None, resume=resume_cmd))


async def run_agent_turn_sync(
    *,
    thread_id: str,
    user_id: int,
    message: Optional[str] = None,
    resume: Any = None,
    run_kind: str = "chat",
    campaign_id: Optional[int] = None,
) -> dict[str, Any]:
    """非流式执行一轮 Agent（供 campaign 后台任务与 API 同步调用）。"""
    db = SessionLocal()
    try:
        _check_and_count_user_concurrency(db, user_id)
        run = AgentRun(
            id=str(uuid.uuid4()),
            user_id=user_id,
            thread_id=thread_id,
            run_kind=run_kind,
            status="queued",
            campaign_id=campaign_id,
        )
        db.add(run)
        db.commit()
        run_id = run.id
    finally:
        db.close()

    events: list[dict[str, Any]] = []
    result: dict[str, Any] = {"run_id": run_id, "thread_id": thread_id, "status": "done", "reply": ""}
    async for ev, data in _iter_turn(thread_id=thread_id, user_id=user_id, run_id=run_id, message=message, resume=resume):
        if ev in {"final", "interrupt", "error", "cancelled"}:
            events.append({"event": ev, "data": data})
            if ev == "final":
                result.update({"status": "done", "reply": data.get("reply", "")})
            elif ev == "interrupt":
                result.update({"status": "interrupted", "interrupts": data.get("interrupts", [])})
            elif ev == "error":
                result.update({"status": "error", "error": data.get("message")})
            else:
                result.update({"status": "cancelled"})
            break
    return result


@router.post("/runs/{run_id}/cancel")
async def cancel_agent_run(
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    r = db.query(AgentRun).filter(AgentRun.id == run_id, AgentRun.user_id == current_user.id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Run not found")
    r.cancel_requested = True
    if r.status in {"queued", "running"}:
        r.status = "cancelled"
    db.commit()
    try:
        await get_agent_runner().cancel(r.thread_id)
    except Exception:
        pass
    return {"run_id": run_id, "status": "cancelled"}


@router.get("/runs/{run_id}")
def get_agent_run(
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    r = db.query(AgentRun).filter(AgentRun.id == run_id, AgentRun.user_id == current_user.id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Run not found")
    return {
        "run_id": r.id,
        "thread_id": r.thread_id,
        "status": r.status,
        "run_kind": r.run_kind,
        "cancel_requested": r.cancel_requested,
        "result_preview": r.result_preview,
        "error": r.error,
        "created_at": r.created_at.isoformat(),
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }
