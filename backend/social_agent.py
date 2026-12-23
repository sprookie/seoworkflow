"""社媒 Campaign、日历帖子与只读 Skills API（用户级隔离，无自研进程内租约字典）。

后台 Agent 执行统一走 `agent_runner`（LangGraph Server 或本地 DeepAgent 图），
状态落 `agent_runs` 表，并发互斥与取消走租约 + `cancel_requested` + 原生 run cancel。
"""

import asyncio
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.agent_gateway import run_agent_turn_sync
from backend.agent_runner import get_agent_runner
from backend.auth import get_current_user
from backend.db.models import AgentRun, ScheduledPost, SocialCampaign, Thread, User
from backend.db.session import SessionLocal, get_db
from backend.materials import ingest_material_bytes
from backend.store_provider import get_business_store

router = APIRouter(prefix="/api/social", tags=["social_agent"])

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
_SAFE_SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_VALID_POST_TYPES = {"产品", "案例", "公司文化", "公司介绍", "展会", "其他"}


def _append_log(campaign_id: int, message: str) -> None:
    db = SessionLocal()
    try:
        c = db.query(SocialCampaign).filter(SocialCampaign.id == campaign_id).first()
        if c:
            ts = datetime.utcnow().strftime("%H:%M:%S")
            c.agent_log = (c.agent_log or "") + f"\n[{ts}] {message}"
            db.commit()
    finally:
        db.close()


def _owned_campaign(db: Session, campaign_id: int, user_id: int) -> SocialCampaign:
    c = db.query(SocialCampaign).filter(SocialCampaign.id == campaign_id, SocialCampaign.user_id == user_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Campaign 不存在")
    return c


async def _run_campaign_background(campaign_id: int, user_id: int, thread_id: str, prompt: str) -> None:
    _append_log(campaign_id, "DeepAgent（social-media 子代理）开始处理素材")
    db = SessionLocal()
    try:
        c = db.query(SocialCampaign).filter(SocialCampaign.id == campaign_id, SocialCampaign.user_id == user_id).first()
        if c:
            c.status = "running"
            db.commit()
    finally:
        db.close()

    result = await run_agent_turn_sync(
        thread_id=thread_id,
        user_id=user_id,
        message=prompt,
        run_kind="campaign",
        campaign_id=campaign_id,
    )

    db = SessionLocal()
    try:
        c = db.query(SocialCampaign).filter(SocialCampaign.id == campaign_id, SocialCampaign.user_id == user_id).first()
        if c:
            status = result.get("status")
            if status == "done":
                c.status = "done"
                _msg = f"Agent 完成：{(result.get('reply') or '')[:1500]}"
            elif status == "interrupted":
                c.status = "interrupted"  # 等待用户 HITL 审批后 resume
                _msg = "Agent 触发人工审批中断，请审批后恢复执行"
            elif status == "cancelled":
                c.status = "stopped"
                _msg = "任务已被取消"
            else:
                c.status = "error"
                _msg = f"Agent 执行失败: {result.get('error')}"
            c.agent_log = (c.agent_log or "") + "\n" + _msg
            db.commit()
    finally:
        db.close()


@router.post("/campaigns/upload")
async def upload_and_create_campaign(
    name: str,
    target_platforms: str = "linkedin",
    start_date: Optional[str] = None,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    data = await file.read()
    store = get_business_store()
    ingest = ingest_material_bytes(
        user_id=current_user.id,
        filename=file.filename or "upload.zip",
        data=data,
        store=store,
    )
    if not ingest["parsed_count"]:
        raise HTTPException(status_code=400, detail="压缩包内未解析出可用文本文档")

    campaign = SocialCampaign(
        user_id=current_user.id,
        name=name[:200] if name else (file.filename or "素材 Campaign"),
        status="pending",
        target_platforms=target_platforms or "linkedin",
        material_dir=f"store://materials/{ingest['batch_id']}",  # 仅作引用标识，不再是磁盘路径
        agent_log=f"[系统] 已解析 {ingest['parsed_count']} 份素材文档到用户隔离 Store",
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)

    thread_id = f"camp_{campaign.id}_{uuid.uuid4().hex[:12]}"
    t = Thread(
        thread_id=thread_id,
        user_id=current_user.id,
        product_name=f"[Campaign] {campaign.name}",
        app_type="social_campaign",
        status="active",
    )
    db.add(t)
    db.commit()

    prompt = (
        f"请使用 social-media skill 处理当前用户刚上传的品牌素材（已通过 list_materials / read_material 可读取，"
        f"batch_id={ingest['batch_id']}）。\n"
        f"- 关联 campaign_id: {campaign.id}\n"
        f"- 目标平台: {target_platforms}\n"
        f"- 排期起始日期参考: {start_date or '最近工作日'}\n\n"
        "请先 get_brand_profile、list_materials/read_material 了解素材，再 get_campaign_posts 查已有标题去重，"
        "生成至少 7 条高质量帖子（每条含 title/post_type/platform/content/scheduled_at），"
        "调用 save_posts_to_db(campaign_id=" + str(campaign.id) + ") 保存并排期。"
    )
    asyncio.create_task(_run_campaign_background(campaign.id, current_user.id, thread_id, prompt))

    return {
        "campaign_id": campaign.id,
        "thread_id": thread_id,
        "status": "pending",
        "parsed_documents": ingest["parsed_count"],
        "message": "素材已解析入库，Agent 正在后台生成帖子。",
    }


def _serialize_posts(posts: List[ScheduledPost]) -> List[Dict[str, Any]]:
    return [
        {
            "id": p.id,
            "campaign_id": p.campaign_id,
            "title": p.title,
            "post_type": p.post_type,
            "platform": p.platform,
            "content": p.content,
            "status": p.status,
            "scheduled_at": p.scheduled_at.isoformat() if p.scheduled_at else None,
        }
        for p in posts
    ]


@router.get("/campaigns")
def list_campaigns(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    campaigns = (
        db.query(SocialCampaign)
        .filter(SocialCampaign.user_id == current_user.id)
        .order_by(SocialCampaign.created_at.desc())
        .limit(100)
        .all()
    )
    return {
        "campaigns": [
            {
                "id": c.id,
                "name": c.name,
                "status": c.status,
                "queue": None,
                "target_platforms": c.target_platforms,
                "post_count": db.query(ScheduledPost).filter(ScheduledPost.campaign_id == c.id, ScheduledPost.user_id == current_user.id).count(),
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in campaigns
        ]
    }


@router.get("/campaigns/{campaign_id}")
def get_campaign(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    campaign = _owned_campaign(db, campaign_id, current_user.id)
    posts = db.query(ScheduledPost).filter(ScheduledPost.campaign_id == campaign.id, ScheduledPost.user_id == current_user.id).all()
    run = (
        db.query(AgentRun)
        .filter(AgentRun.campaign_id == campaign.id, AgentRun.user_id == current_user.id)
        .order_by(AgentRun.created_at.desc())
        .first()
    )
    thread_id = run.thread_id if run else None
    return {
        "id": campaign.id,
        "name": campaign.name,
        "status": campaign.status,
        "target_platforms": campaign.target_platforms,
        "agent_log": campaign.agent_log or "",
        "thread_id": thread_id,
        "active_run_id": run.id if run and run.status in {"queued", "running"} else None,
        "posts": _serialize_posts(posts),
        "created_at": campaign.created_at.isoformat() if campaign.created_at else None,
    }


@router.get("/campaigns/{campaign_id}/trace")
def get_campaign_trace(
    campaign_id: int,
    limit: int = 500,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    campaign = _owned_campaign(db, campaign_id, current_user.id)
    runs = (
        db.query(AgentRun)
        .filter(AgentRun.campaign_id == campaign.id, AgentRun.user_id == current_user.id)
        .order_by(AgentRun.created_at.desc())
        .limit(max(1, min(limit, 1000)))
        .all()
    )
    events = [
        {
            "event_type": f"run_{r.status}",
            "run_id": r.id,
            "ts": (r.updated_at or r.created_at).isoformat() if (r.updated_at or r.created_at) else None,
            "preview": r.result_preview or r.error or "",
        }
        for r in runs
    ]
    posts = db.query(ScheduledPost).filter(ScheduledPost.campaign_id == campaign.id, ScheduledPost.user_id == current_user.id).all()
    return {
        "campaign_id": campaign.id,
        "status": campaign.status,
        "summary": {"tool_calls": len(events), "post_count": len(posts)},
        "events": events,
    }


@router.post("/campaigns/{campaign_id}/stop")
async def stop_campaign(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    campaign = _owned_campaign(db, campaign_id, current_user.id)
    active_runs = (
        db.query(AgentRun)
        .filter(
            AgentRun.campaign_id == campaign.id,
            AgentRun.user_id == current_user.id,
            AgentRun.status.in_(["queued", "running"]),
        )
        .all()
    )
    runner = get_agent_runner()
    for r in active_runs:
        r.cancel_requested = True
        r.status = "cancelled"
        try:
            await runner.cancel(r.thread_id)
        except Exception:
            pass
    if campaign.status not in {"done", "error", "stopped"}:
        campaign.status = "stopped"
    db.commit()
    return {"campaign_id": campaign.id, "status": campaign.status, "cancelled_runs": len(active_runs)}


# ─────────────────────────── 日历帖子 CRUD ─────────────────────────────────

class PostUpdateRequest(BaseModel):
    title: Optional[str] = None
    post_type: Optional[str] = None
    content: str
    scheduled_at: str


@router.get("/posts")
def list_all_posts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    posts = (
        db.query(ScheduledPost)
        .filter(ScheduledPost.user_id == current_user.id)
        .order_by(ScheduledPost.scheduled_at.asc())
        .all()
    )
    campaign_names = {c.id: c.name for c in db.query(SocialCampaign).filter(SocialCampaign.user_id == current_user.id).all()}
    out = _serialize_posts(posts)
    for item, p in zip(out, posts):
        item["campaign_name"] = campaign_names.get(p.campaign_id, "独立帖子")
    return {"posts": out}


@router.put("/posts/{post_id}")
def update_post(
    post_id: int,
    req: PostUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    post = db.query(ScheduledPost).filter(ScheduledPost.id == post_id, ScheduledPost.user_id == current_user.id).first()
    if not post:
        raise HTTPException(status_code=404, detail="帖子不存在")
    if post.status in {"publishing", "published"}:
        raise HTTPException(status_code=409, detail="正在发布或已发布的帖子不可修改")

    if req.title is not None:
        post.title = req.title.strip() or post.title
    if req.post_type is not None:
        pt = req.post_type.strip()
        if pt not in _VALID_POST_TYPES:
            raise HTTPException(status_code=422, detail="post_type 必须是 产品/案例/公司文化/公司介绍/展会/其他")
        post.post_type = pt
    post.content = req.content
    try:
        dt = datetime.fromisoformat(req.scheduled_at.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.replace(tzinfo=None)
        post.scheduled_at = dt
    except Exception:
        raise HTTPException(status_code=422, detail="scheduled_at 必须是 ISO 8601 时间格式")
    # 修改后若原为 failed，恢复 queued 等待调度
    if post.status == "failed":
        post.status = "queued"
    db.commit()
    return {"status": "success"}


@router.delete("/posts/{post_id}")
def delete_post(
    post_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    post = db.query(ScheduledPost).filter(ScheduledPost.id == post_id, ScheduledPost.user_id == current_user.id).first()
    if not post:
        raise HTTPException(status_code=404, detail="帖子不存在")
    db.delete(post)
    db.commit()
    return {"status": "success", "post_id": post_id}


# ─────────────────────────── 只读 Skills 查询 ──────────────────────────────

def _parse_frontmatter(content: str) -> Dict[str, str]:
    if not content.startswith("---"):
        return {}
    end = content.find("\n---", 3)
    if end == -1:
        return {}
    result: Dict[str, str] = {}
    for line in content[3:end].strip().splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            result[k.strip()] = v.strip()
    return result


@router.get("/skills")
def list_skills(current_user: User = Depends(get_current_user)) -> Dict[str, Any]:
    skills_dir = PROJECT_ROOT / "skills"
    result = []
    if skills_dir.exists():
        for d in sorted(skills_dir.iterdir()):
            if not d.is_dir() or not (d / "SKILL.md").is_file():
                continue
            fm = _parse_frontmatter((d / "SKILL.md").read_text(encoding="utf-8"))
            result.append({
                "name": fm.get("name", d.name),
                "description": fm.get("description", ""),
                "directory": d.name,
            })
    return {"skills": result, "count": len(result)}


@router.get("/skills/{skill_name}")
def get_skill_detail(skill_name: str, current_user: User = Depends(get_current_user)) -> Dict[str, Any]:
    if not _SAFE_SKILL_NAME_RE.fullmatch(skill_name):
        raise HTTPException(status_code=400, detail="Invalid skill name")
    root = (PROJECT_ROOT / "skills").resolve()
    md = (root / skill_name / "SKILL.md").resolve()
    if root not in md.parents or not md.is_file():
        raise HTTPException(status_code=404, detail="Skill 不存在")
    content = md.read_text(encoding="utf-8")
    return {"name": skill_name, "frontmatter": _parse_frontmatter(content), "content": content}
