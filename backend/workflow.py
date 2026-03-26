import asyncio
import hashlib
import json
import os
import tempfile
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.auth import get_current_user, get_current_user_from_cookie_or_header
from backend.config import AWS_REGION, LANGGRAPH_API_KEY, LANGGRAPH_URL, REDIS_URL, S3_BUCKET, S3_PRESIGN_EXPIRES_SECONDS
from backend.db.models import BrandProfile, Image, Organization, SocialConnection, Thread, User
from backend.db.session import SessionLocal, get_db
from backend.org import get_current_org, resolve_current_org_for_user
try:
    from backend.social import get_social_token
except Exception:
    get_social_token = None
router = APIRouter()

try:
    import anyio
except Exception:
    anyio = None

try:
    from redis import Redis
    from rq import Queue
    from rq.job import Job
except Exception:
    Redis = None
    Queue = None
    Job = None

try:
    from langgraph_sdk import get_client as get_langgraph_client
except Exception:
    get_langgraph_client = None

try:
    import boto3
except Exception:
    boto3 = None

try:
    import httpx
except Exception:
    httpx = None

lg_client = None
if get_langgraph_client:
    lg_client = (
        get_langgraph_client(url=LANGGRAPH_URL, headers={"X-Api-Key": LANGGRAPH_API_KEY})
        if LANGGRAPH_API_KEY
        else get_langgraph_client(url=LANGGRAPH_URL)
    )

_THREAD_STATE_CACHE: Dict[str, Dict[str, Any]] = {}
_THREAD_STATE_LOCKS: Dict[str, asyncio.Lock] = {}
# 追踪最近的 resume run，用于正确判断是否抑制 interrupt
# 格式: { thread_id: {"run_id": str, "created_at": float} }
_THREAD_PENDING_RESUME: Dict[str, Dict[str, Any]] = {}

_PUBLISH_TASKS_INMEM: Dict[str, Dict[str, Any]] = {}

_S3_CLIENT = None


def _s3_enabled() -> bool:
    return bool(S3_BUCKET and AWS_REGION and boto3)


def _get_s3_client():
    global _S3_CLIENT
    if _S3_CLIENT is not None:
        return _S3_CLIENT
    if not _s3_enabled():
        return None
    _S3_CLIENT = boto3.client("s3", region_name=AWS_REGION)
    return _S3_CLIENT


def _looks_like_s3_key(value: str) -> bool:
    if not value:
        return False
    if value.startswith("/"):
        return False
    if "://" in value:
        return False
    return "/" in value and not value.startswith("\\")


def _presign_get_url(key: str) -> str:
    client = _get_s3_client()
    if not client:
        raise RuntimeError("S3 not configured")
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": S3_BUCKET, "Key": key},
        ExpiresIn=S3_PRESIGN_EXPIRES_SECONDS,
    )


async def _download_s3_key_to_tempfile(key: str) -> str:
    client = _get_s3_client()
    if not client:
        raise RuntimeError("S3 not configured")
    base = os.path.basename(key) or "image"
    safe_base = base.replace(os.sep, "_").replace("/", "_")
    tmp_dir = os.path.join(tempfile.gettempdir(), "seoworkflow_publish_s3")
    os.makedirs(tmp_dir, exist_ok=True)
    local_path = os.path.join(tmp_dir, f"{uuid.uuid4().hex}_{safe_base}")

    def _do():
        client.download_file(S3_BUCKET, key, local_path)

    await asyncio.to_thread(_do)
    return local_path


async def _download_url_to_tempfile(url: str) -> str:
    if not httpx:
        raise RuntimeError("HTTP client not available")
    base = os.path.basename(url.split("?", 1)[0]) or "image"
    safe_base = base.replace(os.sep, "_").replace("/", "_")
    tmp_dir = os.path.join(tempfile.gettempdir(), "seoworkflow_publish_url")
    os.makedirs(tmp_dir, exist_ok=True)
    local_path = os.path.join(tmp_dir, f"{uuid.uuid4().hex}_{safe_base}")

    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        with open(local_path, "wb") as f:
            f.write(resp.content)
    return local_path


def _get_thread_lock(thread_id: str) -> asyncio.Lock:
    lock = _THREAD_STATE_LOCKS.get(thread_id)
    if lock is None:
        lock = asyncio.Lock()
        _THREAD_STATE_LOCKS[thread_id] = lock
    return lock


def _redis_client() -> Optional[Any]:
    if not Redis:
        return None
    try:
        return Redis.from_url(REDIS_URL, decode_responses=True)
    except Exception:
        return None


def _publish_queue() -> Optional[Any]:
    if not Queue:
        return None
    r = _redis_client()
    if not r:
        return None
    try:
        return Queue("publish", connection=r)
    except Exception:
        return None


def _publish_thread_key(thread_id: str) -> str:
    return f"publish:thread:{thread_id}:job_id"


def _store_publish_job_id(thread_id: str, job_id: str) -> None:
    r = _redis_client()
    if r:
        try:
            r.setex(_publish_thread_key(thread_id), 7 * 24 * 3600, job_id)
            return
        except Exception:
            pass
    _PUBLISH_TASKS_INMEM.setdefault(job_id, {})["thread_id"] = thread_id
    _PUBLISH_TASKS_INMEM.setdefault(job_id, {})["updated_at"] = datetime.utcnow().isoformat()


def _load_publish_job_id(thread_id: str) -> Optional[str]:
    r = _redis_client()
    if r:
        try:
            job_id = r.get(_publish_thread_key(thread_id))
            return job_id or None
        except Exception:
            pass
    for job_id, data in _PUBLISH_TASKS_INMEM.items():
        if data.get("thread_id") == thread_id:
            return job_id
    return None


def _get_job_status_sync(job_id: str) -> Dict[str, Any]:
    q = _publish_queue()
    if q and Job:
        try:
            job = Job.fetch(job_id, connection=q.connection)
            status = job.get_status(refresh=True)
            payload: Dict[str, Any] = {"job_id": job_id, "status": status}
            if job.is_failed:
                payload["error"] = (job.exc_info or "")[-4000:]
            if job.is_finished:
                payload["result"] = job.result
            return payload
        except Exception as e:
            return {"job_id": job_id, "status": "unknown", "error": str(e)}
    data = _PUBLISH_TASKS_INMEM.get(job_id)
    if not data:
        return {"job_id": job_id, "status": "not_found"}
    return {"job_id": job_id, "status": data.get("status") or "unknown", "error": data.get("error"), "result": data.get("result")}


async def _get_job_status(job_id: str) -> Dict[str, Any]:
    return await asyncio.to_thread(_get_job_status_sync, job_id)


def execute_publish_job(payload: Dict[str, Any]) -> Dict[str, Any]:
    thread_id = payload.get("thread_id")
    user_id = payload.get("user_id")
    publish_info = payload.get("publish_info") or {}
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return {"ok": False, "error": "user_not_found"}
        if not anyio:
            raise RuntimeError("anyio not available")
        anyio.run(_execute_publish, db, user, publish_info, thread_id)
        return {"ok": True, "thread_id": thread_id}
    finally:
        db.close()


async def _enqueue_publish(thread_id: str, user_id: int, publish_info: Dict[str, Any]) -> str:
    existing = _load_publish_job_id(thread_id)
    if existing:
        return existing

    q = _publish_queue()
    if q:
        job = await asyncio.to_thread(
            q.enqueue,
            execute_publish_job,
            {"thread_id": thread_id, "user_id": user_id, "publish_info": publish_info},
            job_timeout=600,
            result_ttl=7 * 24 * 3600,
            failure_ttl=7 * 24 * 3600,
        )
        _store_publish_job_id(thread_id, job.id)
        return job.id

    job_id = uuid.uuid4().hex
    _store_publish_job_id(thread_id, job_id)
    _PUBLISH_TASKS_INMEM[job_id] = {"status": "queued", "thread_id": thread_id, "updated_at": datetime.utcnow().isoformat()}

    async def runner():
        db = SessionLocal()
        try:
            user = db.query(User).filter(User.id == user_id).first()
            if not user:
                _PUBLISH_TASKS_INMEM[job_id] = {"status": "failed", "thread_id": thread_id, "error": "user_not_found"}
                return
            _PUBLISH_TASKS_INMEM[job_id] = {"status": "started", "thread_id": thread_id, "updated_at": datetime.utcnow().isoformat()}
            await _execute_publish(db, user, publish_info, thread_id)
            _PUBLISH_TASKS_INMEM[job_id] = {"status": "finished", "thread_id": thread_id, "result": {"ok": True}, "updated_at": datetime.utcnow().isoformat()}
        except Exception as e:
            _PUBLISH_TASKS_INMEM[job_id] = {"status": "failed", "thread_id": thread_id, "error": str(e), "updated_at": datetime.utcnow().isoformat()}
        finally:
            db.close()

    asyncio.create_task(runner())
    return job_id


async def _maybe_enqueue_publish_from_values(thread_id: str, user_id: int, values: Dict[str, Any]) -> Optional[str]:
    publish_info = (values or {}).get("publish_info") if isinstance(values, dict) else None
    if not publish_info or publish_info.get("action") != "publish":
        return None
    return await _enqueue_publish(thread_id=thread_id, user_id=user_id, publish_info=publish_info)


async def _publish_status_for_thread(thread_id: str) -> Optional[Dict[str, Any]]:
    job_id = _load_publish_job_id(thread_id)
    if not job_id:
        return None
    return await _get_job_status(job_id)


class WorkflowStartRequest(BaseModel):
    thread_id: str
    product_name: str
    main_keyword: str
    country: str
    language: str
    priority: str = "普通"
    user_revision_prompt: Optional[str] = None
    model_provider: Optional[str] = "openrouter_claude"
    auto_generate_images: bool = False
    auto_mode: bool = False
    image_model_name: Optional[str] = "google/gemini-3.1-flash-image-preview"


class WorkflowResumeRequest(BaseModel):
    thread_id: str
    final_article: Optional[str] = None
    user_revision_prompt: Optional[str] = None
    selected_topic: Optional[Dict[str, Any]] = None
    action: Optional[str] = None  # "confirm" / "cancel" for publish_confirmation


class WorkflowStopRequest(BaseModel):
    thread_id: str


async def get_assistant_id_by_graph(graph_id: str) -> str:
    if not lg_client:
        return graph_id
    try:
        assistants = await lg_client.assistants.search(limit=20)
        for a in assistants:
            if a.get("graph_id") == graph_id:
                return a["assistant_id"]
        if assistants:
            return assistants[0]["assistant_id"]
    except Exception as e:
        print(f"Warning: Failed to search assistants: {e}")
    return graph_id


@router.post("/workflow/start")
async def start_workflow(
    req: WorkflowStartRequest,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    if not lg_client:
        raise HTTPException(status_code=500, detail="LangGraph SDK not available")
    db_thread = db.query(Thread).filter(Thread.thread_id == req.thread_id).first()
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")

    is_owner = False
    if db_thread.organization_id == current_org.id:
        is_owner = True
    elif db_thread.organization_id is None and db_thread.user_id == current_user.id:
        is_owner = True
    if not is_owner:
        raise HTTPException(status_code=403, detail="Not authorized")

    db_thread.status = "running"
    db.commit()

    language_norm = (req.language or "").strip()
    if not language_norm:
        language_norm = "en"
    language_norm = language_norm.lower()

    provider_norm = (req.model_provider or "openrouter_claude").strip().lower()
    allowed_providers = {"openrouter_claude", "claude", "deepseek", "deepseek_chat", "openai", "openai_gpt5mini", "google", "google_flash", "grok"}
    if provider_norm not in allowed_providers:
        provider_norm = "openrouter_claude"

    input_state = {
        "schema_version": 1,
        "product_name": req.product_name,
        "main_keyword": req.main_keyword,
        "country": req.country,
        "language": language_norm,
        "priority": req.priority,
        "user_revision_prompt": req.user_revision_prompt,
        "model_provider": provider_norm,
        "auto_generate_images": req.auto_generate_images,
        "auto_mode": req.auto_mode,
        "image_model_name": req.image_model_name,
        "user_id": current_user.id,
        "organization_id": current_org.id,
    }

    assistant_id = await get_assistant_id_by_graph("seo_workflow")

    try:
        await lg_client.threads.get(thread_id=req.thread_id)
    except Exception:
        try:
            await lg_client.threads.create(thread_id=req.thread_id, if_exists="do_nothing")
        except Exception as create_exc:
            print(f"Warning: Failed to create thread {req.thread_id}: {create_exc}")

    run = await lg_client.runs.create(
        thread_id=req.thread_id,
        assistant_id=assistant_id,
        input=input_state,
        multitask_strategy="reject",
    )

    db_thread.run_id = run.get("run_id") or run.get("id")
    db_thread.run_status = run.get("status")
    db_thread.last_values_json = None
    db_thread.last_next_json = None
    db_thread.last_interrupt_json = None
    db_thread.last_state_updated_at = datetime.utcnow()
    db.commit()

    return {"status": "started", "run_id": (run.get("run_id") or run.get("id")), "thread_id": req.thread_id}


def _json_dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _json_loads(value: Optional[str], default):
    if not value:
        return default
    try:
        return json.loads(value)
    except Exception:
        return default


def _extract_interrupt_value(tasks):
    if not tasks:
        return None
    for task in tasks:
        interrupts = task.get("interrupts")
        if interrupts:
            return interrupts[0].get("value")
    return None


def _normalize_runs(runs):
    if isinstance(runs, dict) and "runs" in runs:
        runs = runs["runs"]
    if isinstance(runs, list):
        return runs
    return []


def _pick_latest_run(runs_list):
    if not runs_list:
        return None
    return runs_list[0]


def _derive_status(db_status: str, run_status: Optional[str], interrupt_value) -> str:
    if interrupt_value is not None:
        return "interrupted"
    if run_status:
        s = str(run_status).lower()
        if s in {"succeeded", "success", "completed", "complete", "finished", "done"}:
            return "completed"
        if s in {"cancelled", "canceled"}:
            return "stopped"
        if s in {"failed", "error"}:
            return "error"
        if s in {"running", "pending"}:
            return "running"
    return db_status


async def _compute_workflow_state_snapshot(thread_id: str, current_user: User, current_org: Organization, db: Session) -> dict:
    try:
        if not lg_client:
            return {"values": {}, "next": [], "interrupt": None, "status": "not_found"}
        db_thread = db.query(Thread).filter(Thread.thread_id == thread_id).first()
        if not db_thread:
            return {"values": {}, "next": [], "interrupt": None, "status": "not_found"}

        is_owner = False
        if db_thread.organization_id == current_org.id:
            is_owner = True
        elif db_thread.organization_id is None and db_thread.user_id == current_user.id:
            is_owner = True
        if not is_owner:
            raise HTTPException(status_code=403, detail="Not authorized")

        loop = asyncio.get_event_loop()
        now = loop.time()
        cached = _THREAD_STATE_CACHE.get(thread_id)
        if cached and cached.get("expires_at", 0) > now:
            return cached.get("snapshot") or {"values": {}, "next": [], "interrupt": None, "status": db_thread.status}

        terminal = db_thread.status in {"completed", "error", "stopped"}
        if terminal:
            values = _json_loads(db_thread.last_values_json, {})
            next_steps = _json_loads(db_thread.last_next_json, [])
            interrupt_value = _json_loads(db_thread.last_interrupt_json, None)
            if db_thread.status == "completed" and isinstance(values, dict):
                await _maybe_enqueue_publish_from_values(thread_id=thread_id, user_id=db_thread.user_id, values=values)
            publish_status = await _publish_status_for_thread(thread_id)
            snapshot = {
                "values": _json_loads(db_thread.last_values_json, {}),
                "next": _json_loads(db_thread.last_next_json, []),
                "interrupt": _json_loads(db_thread.last_interrupt_json, None),
                "status": db_thread.status,
                "run_id": db_thread.run_id,
                "run_status": db_thread.run_status,
                "publish": publish_status,
            }
            _THREAD_STATE_CACHE[thread_id] = {"expires_at": now + 1.0, "snapshot": snapshot}
            return snapshot

        if db_thread.status == "active" and not db_thread.run_id:
            publish_status = await _publish_status_for_thread(thread_id)
            snapshot = {
                "values": _json_loads(db_thread.last_values_json, {}),
                "next": _json_loads(db_thread.last_next_json, []),
                "interrupt": _json_loads(db_thread.last_interrupt_json, None),
                "status": "active",
                "run_id": db_thread.run_id,
                "run_status": db_thread.run_status,
                "publish": publish_status,
            }
            _THREAD_STATE_CACHE[thread_id] = {"expires_at": now + 1.0, "snapshot": snapshot}
            return snapshot

        lock = _get_thread_lock(thread_id)
        async with lock:
            now = loop.time()
            cached = _THREAD_STATE_CACHE.get(thread_id)
            if cached and cached.get("expires_at", 0) > now:
                return cached.get("snapshot") or {"values": {}, "next": [], "interrupt": None, "status": db_thread.status}

            state = await lg_client.threads.get_state(thread_id)

            next_steps = state.get("next", [])
            values = state.get("values", {})
            tasks = state.get("tasks", [])
            interrupt_value = _extract_interrupt_value(tasks)

            if isinstance(values, dict):
                await _maybe_enqueue_publish_from_values(
                    thread_id=thread_id,
                    user_id=db_thread.user_id,
                    values=values,
                )

            # 获取 runs 列表
            runs_list = []
            try:
                runs_list = _normalize_runs(await lg_client.runs.list(thread_id=thread_id))
            except Exception:
                runs_list = []

            # 检查是否有 pending resume run
            pending_resume = _THREAD_PENDING_RESUME.get(thread_id)
            pending_run_id = pending_resume.get("run_id") if pending_resume else None
            pending_created_at = pending_resume.get("created_at", 0) if pending_resume else 0
            
            # 如果有 pending resume run，优先检查它的状态
            target_run = None
            if pending_run_id and runs_list:
                # 在 runs 列表中找到 pending resume run
                for r in runs_list:
                    rid = r.get("run_id") or r.get("id")
                    if rid == pending_run_id:
                        target_run = r
                        break
            
            # 如果没找到 pending run 或没有 pending run，使用最新的 run
            if not target_run and runs_list:
                target_run = _pick_latest_run(runs_list)
            
            if target_run:
                db_thread.run_id = target_run.get("run_id") or target_run.get("id") or db_thread.run_id
                db_thread.run_status = target_run.get("status") or db_thread.run_status
            
            run_status_lower = str(db_thread.run_status or "").lower()
            
            # 关键修复：基于 pending resume run 的状态来决定是否抑制 interrupt
            # 加入时间窗口保护：resume 后 10 秒内一律抑制旧 interrupt
            if pending_run_id:
                try:
                    time_since_resume = asyncio.get_event_loop().time() - pending_created_at
                except Exception:
                    time_since_resume = 0
                
                # Case 1: 在时间窗口内，或 run 仍在执行 → 抑制旧 interrupt
                if time_since_resume < 10.0 or run_status_lower in ("pending", "running"):
                    if interrupt_value is not None:
                        print(f"[DEBUG] Suppressing interrupt (pending_run={pending_run_id}, run_status={run_status_lower}, time_since={time_since_resume:.1f}s, thread={thread_id})")
                        interrupt_value = None
                else:
                    # Case 2: 时间窗口过了且 run 不在执行 → 清除 pending，允许新 interrupt
                    _THREAD_PENDING_RESUME.pop(thread_id, None)
                    print(f"[DEBUG] Cleared pending resume (run_id={pending_run_id}, final_status={run_status_lower}, time={time_since_resume:.1f}s, thread={thread_id})")
            elif interrupt_value is not None:
                print(f"[DEBUG] Showing interrupt (no pending resume, run_status={run_status_lower}, thread={thread_id})")

            derived_status = _derive_status(db_thread.status, db_thread.run_status, interrupt_value)
            if derived_status == "completed" and len(next_steps) > 0:
                derived_status = "running"

            db_thread.last_values_json = _json_dumps(values)
            db_thread.last_next_json = _json_dumps(next_steps)
            db_thread.last_interrupt_json = _json_dumps(interrupt_value)
            db_thread.last_state_updated_at = datetime.utcnow()
            db_thread.status = derived_status
            db.commit()

            if derived_status == "completed" and isinstance(values, dict):
                await _maybe_enqueue_publish_from_values(thread_id=thread_id, user_id=db_thread.user_id, values=values)

            publish_status = await _publish_status_for_thread(thread_id)
            snapshot = {
                "values": values,
                "next": next_steps,
                "interrupt": interrupt_value,
                "status": derived_status,
                "run_id": db_thread.run_id,
                "run_status": db_thread.run_status,
                "publish": publish_status,
            }
            _THREAD_STATE_CACHE[thread_id] = {"expires_at": now + 1.0, "snapshot": snapshot}
            return snapshot
    except Exception as e:
        error_msg = str(e)
        if "404" in error_msg:
            return {"values": {}, "next": [], "interrupt": None, "status": "not_found"}
        return {"values": {}, "next": [], "interrupt": None, "error": error_msg}


@router.get("/workflow/state/{thread_id}")
async def get_workflow_state(
    thread_id: str,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    return await _compute_workflow_state_snapshot(thread_id=thread_id, current_user=current_user, current_org=current_org, db=db)


@router.get("/workflow/publish/status/{thread_id}")
async def get_publish_status(
    thread_id: str,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    db_thread = db.query(Thread).filter(Thread.thread_id == thread_id).first()
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    is_owner = False
    if db_thread.organization_id == current_org.id:
        is_owner = True
    elif db_thread.organization_id is None and db_thread.user_id == current_user.id:
        is_owner = True
    if not is_owner:
        raise HTTPException(status_code=403, detail="Not authorized")
    status = await _publish_status_for_thread(thread_id)
    return {"thread_id": thread_id, "publish": status}


@router.get("/workflow/stream/{thread_id}")
async def stream_workflow_state(
    thread_id: str,
    request: Request,
    org_id: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    current_user = await get_current_user_from_cookie_or_header(request=request, authorization=authorization, db=db)
    current_org = resolve_current_org_for_user(db, current_user, org_id)

    async def event_gen():
        last_digest = None
        last_sent_at = 0.0
        yield "retry: 2000\n\n"
        while True:
            if await request.is_disconnected():
                break
            snapshot = await _compute_workflow_state_snapshot(thread_id=thread_id, current_user=current_user, current_org=current_org, db=db)
            stable_payload = {"type": "state", "thread_id": thread_id, "data": snapshot}
            digest = hashlib.sha1(json.dumps(stable_payload, sort_keys=True).encode("utf-8")).hexdigest()
            payload = {"type": "state", "thread_id": thread_id, "ts": datetime.utcnow().isoformat(), "data": snapshot}
            now = asyncio.get_event_loop().time()
            should_send = digest != last_digest
            should_ping = (now - last_sent_at) >= 15.0
            if should_send:
                last_digest = digest
                last_sent_at = now
                yield f"event: state\ndata: {json.dumps(payload)}\n\n"
            elif should_ping:
                last_sent_at = now
                yield f"event: ping\ndata: {json.dumps({'type': 'ping', 'ts': payload['ts']})}\n\n"
            status_val = snapshot.get("status")
            if status_val in {"completed", "error", "stopped", "not_found"}:
                break
            await asyncio.sleep(1.0)

    headers = {"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    return StreamingResponse(event_gen(), media_type="text/event-stream", headers=headers)


@router.post("/workflow/resume")
async def resume_workflow(
    req: WorkflowResumeRequest,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    if not lg_client:
        raise HTTPException(status_code=500, detail="LangGraph SDK not available")
    db_thread = db.query(Thread).filter(Thread.thread_id == req.thread_id).first()
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")

    is_owner = False
    if db_thread.organization_id == current_org.id:
        is_owner = True
    elif db_thread.organization_id is None and db_thread.user_id == current_user.id:
        is_owner = True
    if not is_owner:
        raise HTTPException(status_code=403, detail="Not authorized")

    assistant_id = await get_assistant_id_by_graph("seo_workflow")
    resume_input: Dict[str, Any] = {}
    if req.final_article is not None:
        resume_input["final_article"] = req.final_article
    if req.user_revision_prompt is not None:
        resume_input["user_revision_prompt"] = req.user_revision_prompt
    if req.selected_topic is not None:
        resume_input["selected_topic"] = req.selected_topic
    if req.action is not None:
        resume_input["action"] = req.action
    if not resume_input:
        raise HTTPException(status_code=400, detail="No resume payload provided")

    try:
        run = await lg_client.runs.create(thread_id=req.thread_id, assistant_id=assistant_id, command={"resume": resume_input})
        db_thread.status = "running"
        new_run_id = run.get("run_id") or run.get("id")
        db_thread.run_id = new_run_id
        db_thread.run_status = run.get("status") or "running"
        db_thread.last_state_updated_at = datetime.utcnow()
        db.commit()
        
        # 记录这个 resume run，用于后续状态检查时正确抑制 interrupt
        try:
            _THREAD_PENDING_RESUME[req.thread_id] = {
                "run_id": new_run_id,
                "created_at": asyncio.get_event_loop().time()
            }
        except Exception:
            _THREAD_PENDING_RESUME[req.thread_id] = {"run_id": new_run_id, "created_at": 0.0}
        print(f"[DEBUG] Resume created run_id={new_run_id} for thread={req.thread_id}")
        
        # 清除状态缓存，确保下次获取最新状态
        _THREAD_STATE_CACHE.pop(req.thread_id, None)
        return {"status": "resumed", "run_status": db_thread.run_status, "run_id": db_thread.run_id}
    except Exception as e:
        print(f"Error resuming workflow: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to resume workflow: {str(e)}")


async def _execute_publish(db: Session, user: User, publish_info: dict, thread_id: Optional[str] = None):
    if not get_social_token:
        raise HTTPException(status_code=500, detail="Social token helper not available")

    try:
        from seoworkflow.utils.social_publisher import publish_to_linkedin, publish_to_notion
    except Exception:
        raise HTTPException(status_code=500, detail="Social publisher not available")

    platforms = publish_info.get("platforms", [])
    content = publish_info.get("content", {})
    text_content = content.get("text", "")
    image_path = content.get("image_path")
    title = content.get("title", "")

    connections = db.query(SocialConnection).filter(SocialConnection.user_id == user.id).all()
    tokens = {c.platform: c for c in connections}

    resolved_key: Optional[str] = None
    resolved_local: Optional[str] = None
    resolved_url: Optional[str] = None

    if image_path:
        if isinstance(image_path, str) and image_path.startswith("http"):
            resolved_url = image_path
        elif isinstance(image_path, str) and os.path.exists(image_path):
            resolved_local = image_path
        elif isinstance(image_path, str) and _looks_like_s3_key(image_path):
            owned = db.query(Image).filter(Image.user_id == user.id, Image.filepath == image_path).first()
            if owned:
                resolved_key = image_path
        elif isinstance(image_path, str):
            filename = os.path.basename(image_path)
            if filename:
                owned = (
                    db.query(Image)
                    .filter(Image.user_id == user.id, Image.filepath.like(f"%{filename}"))
                    .order_by(Image.created_at.desc())
                    .first()
                )
                if owned and owned.filepath:
                    fp = owned.filepath
                    if _looks_like_s3_key(fp):
                        resolved_key = fp
                    elif os.path.exists(fp):
                        resolved_local = fp
                    elif isinstance(fp, str) and fp.startswith("http"):
                        resolved_url = fp

    for platform in platforms:
        try:
            if platform == "linkedin" and "linkedin" in tokens:
                tmp_path = None
                try:
                    final_local = resolved_local
                    if not final_local and resolved_key:
                        tmp_path = await _download_s3_key_to_tempfile(resolved_key)
                        final_local = tmp_path
                    elif not final_local and resolved_url:
                        tmp_path = await _download_url_to_tempfile(resolved_url)
                        final_local = tmp_path
                    await publish_to_linkedin(
                        access_token=get_social_token(db, tokens["linkedin"], "access_token"),
                        text=text_content[:3000],
                        image_path=final_local,
                    )
                finally:
                    if tmp_path:
                        try:
                            os.remove(tmp_path)
                        except Exception:
                            pass
            elif platform == "notion" and "notion" in tokens:
                conn = tokens["notion"]
                notion_image = resolved_url
                if not notion_image and resolved_key:
                    try:
                        notion_image = _presign_get_url(resolved_key)
                    except Exception:
                        notion_image = None
                await publish_to_notion(
                    access_token=get_social_token(db, conn, "access_token"),
                    parent_id=conn.account_id,
                    title=title,
                    content=text_content,
                    image_path=notion_image,
                )
        except Exception as e:
            print(f"Publish failed for {platform}: {e}")


@router.post("/workflow/stop")
async def stop_workflow(
    req: WorkflowStopRequest,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    if not lg_client:
        raise HTTPException(status_code=500, detail="LangGraph SDK not available")
    db_thread = db.query(Thread).filter(Thread.thread_id == req.thread_id).first()
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")

    is_owner = False
    if db_thread.organization_id == current_org.id:
        is_owner = True
    elif db_thread.organization_id is None and db_thread.user_id == current_user.id:
        is_owner = True
    if not is_owner:
        raise HTTPException(status_code=403, detail="Not authorized")

    try:
        runs = _normalize_runs(await lg_client.runs.list(thread_id=req.thread_id))
        active_runs = [r for r in runs if r.get("status") in ["running", "pending"]]
        for run in active_runs:
            run_id = run.get("run_id") or run.get("id")
            if run_id:
                await lg_client.runs.cancel(thread_id=req.thread_id, run_id=run_id)
        db_thread.status = "stopped"
        db_thread.run_status = "cancelled"
        db.commit()
        return {"status": "stopped", "cancelled_runs": len(active_runs)}
    except Exception as e:
        print(f"Error stopping workflow: {e}")
        raise HTTPException(status_code=500, detail=str(e))
