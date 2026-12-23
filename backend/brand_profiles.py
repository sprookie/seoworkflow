import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.db.models import BrandProfile, User
from backend.db.session import get_db

router = APIRouter()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class BrandProfileCreate(BaseModel):
    name: str
    profile: Dict[str, Any]


class BrandProfileUpdate(BaseModel):
    name: Optional[str] = None
    profile: Optional[Dict[str, Any]] = None


class BrandProfileOut(BaseModel):
    id: int
    name: str
    profile: Dict[str, Any]
    created_at: datetime
    updated_at: datetime


def _to_out(it: BrandProfile) -> BrandProfileOut:
    try:
        profile = json.loads(it.profile_json) if it.profile_json else {}
    except Exception:
        profile = {}
    return BrandProfileOut(
        id=it.id,
        name=it.name,
        profile=profile,
        created_at=it.created_at,
        updated_at=it.updated_at or it.created_at,
    )


def _owned_query(db: Session, user_id: int):
    return db.query(BrandProfile).filter(BrandProfile.user_id == user_id)


@router.get("/api/brand-profiles", response_model=List[BrandProfileOut])
def list_brand_profiles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items = _owned_query(db, current_user.id).order_by(BrandProfile.created_at.desc()).all()
    return [_to_out(it) for it in items]


@router.post("/api/brand-profiles", response_model=BrandProfileOut)
def create_brand_profile(
    req: BrandProfileCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bp = BrandProfile(
        user_id=current_user.id,
        name=req.name,
        profile_json=json.dumps(req.profile, ensure_ascii=False, default=str),
    )
    db.add(bp)
    db.commit()
    db.refresh(bp)
    return _to_out(bp)


@router.put("/api/brand-profiles/{brand_profile_id}", response_model=BrandProfileOut)
def update_brand_profile(
    brand_profile_id: int,
    req: BrandProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bp = _owned_query(db, current_user.id).filter(BrandProfile.id == brand_profile_id).first()
    if not bp:
        raise HTTPException(status_code=404, detail="Brand profile not found")

    if req.name is not None:
        bp.name = req.name
    if req.profile is not None:
        bp.profile_json = json.dumps(req.profile, ensure_ascii=False, default=str)
    bp.updated_at = _utcnow()
    db.commit()
    db.refresh(bp)
    return _to_out(bp)


@router.delete("/api/brand-profiles/{brand_profile_id}")
def delete_brand_profile(
    brand_profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bp = _owned_query(db, current_user.id).filter(BrandProfile.id == brand_profile_id).first()
    if not bp:
        raise HTTPException(status_code=404, detail="Brand profile not found")

    db.delete(bp)
    db.commit()
    return {"status": "deleted"}
