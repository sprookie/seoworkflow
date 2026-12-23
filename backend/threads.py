import hashlib
import json
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.db.models import Thread, User
from backend.db.session import get_db

router = APIRouter()


class ThreadCreate(BaseModel):
    thread_id: str
    product_name: Optional[str] = ""
    app_type: Optional[str] = "agent_chat"
    model_provider: Optional[str] = "openrouter"


class ThreadResponse(BaseModel):
    id: int
    thread_id: str
    product_name: Optional[str] = None
    app_type: Optional[str] = "agent_chat"
    model_provider: Optional[str] = "openrouter"
    status: Optional[str] = "active"
    created_at: datetime


def _if_none_match_matches(if_none_match_value: Optional[str], etag: str) -> bool:
    if not if_none_match_value:
        return False
    if if_none_match_value.strip() == "*":
        return True
    parts = [p.strip() for p in if_none_match_value.split(",") if p.strip()]
    return etag in parts or f"W/{etag}" in parts


def _cache_headers(etag: str) -> dict:
    return {
        "ETag": etag,
        "Cache-Control": "private, max-age=0, must-revalidate",
        "Vary": "Authorization",
    }


@router.get("/api/threads", response_model=List[ThreadResponse])
def get_user_threads(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Thread).filter(Thread.user_id == current_user.id)

    count_val, max_created, max_state_updated = q.with_entities(
        func.count(Thread.id),
        func.max(Thread.created_at),
        func.max(Thread.last_state_updated_at),
    ).one()
    etag_seed = json.dumps(
        {
            "scope": "threads",
            "user_id": current_user.id,
            "count": int(count_val or 0),
            "max_created_at": (max_created.isoformat() if max_created else None),
            "max_state_updated_at": (max_state_updated.isoformat() if max_state_updated else None),
        },
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    etag = f"\"{hashlib.sha1(etag_seed.encode('utf-8')).hexdigest()}\""

    if _if_none_match_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers=_cache_headers(etag))

    threads = q.order_by(Thread.created_at.desc()).all()
    response.headers.update(_cache_headers(etag))
    return threads


@router.post("/api/threads")
def create_user_thread(
    thread_in: ThreadCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    active_count = (
        db.query(Thread)
        .filter(Thread.user_id == current_user.id, Thread.status == "active")
        .count()
    )
    if active_count >= 50:
        raise HTTPException(status_code=400, detail="Maximum 50 active threads allowed per user")

    # thread_id 全局唯一索引：若已被他人占用同样拒绝，防止会话劫持
    existing = db.query(Thread).filter(Thread.thread_id == thread_in.thread_id).first()
    if existing:
        raise HTTPException(status_code=409, detail="Thread ID already exists")

    db_thread = Thread(
        thread_id=thread_in.thread_id,
        user_id=current_user.id,
        product_name=thread_in.product_name or "",
        app_type=thread_in.app_type or "agent_chat",
        model_provider=thread_in.model_provider or "openrouter",
        status="active",
    )
    db.add(db_thread)
    db.commit()
    db.refresh(db_thread)
    return db_thread


@router.delete("/api/threads/{thread_id}")
def delete_thread(
    thread_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db_thread = (
        db.query(Thread)
        .filter(Thread.thread_id == thread_id, Thread.user_id == current_user.id)
        .first()
    )
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")

    db.delete(db_thread)
    db.commit()
    return {"status": "deleted"}
