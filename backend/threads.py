import hashlib
import json
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.db.models import Organization, Thread, User
from backend.db.session import get_db
from backend.org import get_current_org

router = APIRouter()


class ThreadCreate(BaseModel):
    thread_id: str
    product_name: str
    app_type: Optional[str] = "seo_blog"
    model_provider: Optional[str] = "deepseek"


class ThreadResponse(BaseModel):
    id: int
    thread_id: str
    product_name: str
    app_type: str
    model_provider: str
    status: str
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
        "Vary": "Authorization, X-Org-ID",
    }


@router.get("/api/threads", response_model=List[ThreadResponse])
def get_user_threads(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    q = db.query(Thread).filter(
        (Thread.organization_id == current_org.id) | ((Thread.organization_id == None) & (Thread.user_id == current_user.id))
    )

    stats = q.with_entities(
        func.count(Thread.id),
        func.max(Thread.created_at),
        func.max(Thread.last_state_updated_at),
    ).one()
    count_val, max_created, max_state_updated = stats
    etag_seed = json.dumps(
        {
            "scope": "threads",
            "org_id": current_org.id,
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
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    active_count = (
        db.query(Thread)
        .filter(Thread.organization_id == current_org.id, Thread.status == "active")
        .count()
    )

    if active_count == 0:
        active_count = db.query(Thread).filter(Thread.user_id == current_user.id, Thread.status == "active").count()

    if active_count >= 5:
        raise HTTPException(status_code=400, detail="Maximum 5 active threads allowed per workspace")

    db_thread = Thread(
        thread_id=thread_in.thread_id,
        user_id=current_user.id,
        organization_id=current_org.id,
        product_name=thread_in.product_name,
        app_type=thread_in.app_type,
        model_provider=thread_in.model_provider,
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
        raise HTTPException(status_code=403, detail="Not authorized to delete this thread")

    db.delete(db_thread)
    db.commit()
    return {"status": "deleted"}

