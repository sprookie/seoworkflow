import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.db.models import BrandProfile, Organization, OrganizationMember, User
from backend.db.session import get_db

router = APIRouter()


async def get_current_org(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_org_id: Optional[str] = Header(None, alias="X-Org-ID"),
) -> Organization:
    membership = None

    if x_org_id is not None:
        try:
            org_id = int(x_org_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid X-Org-ID")

        membership = (
            db.query(OrganizationMember)
            .filter(
                OrganizationMember.user_id == current_user.id,
                OrganizationMember.organization_id == org_id,
            )
            .first()
        )
        if not membership:
            raise HTTPException(status_code=403, detail="Not authorized")
        return membership.organization

    membership = (
        db.query(OrganizationMember)
        .filter(OrganizationMember.user_id == current_user.id)
        .order_by(OrganizationMember.created_at.asc())
        .first()
    )
    if membership:
        return membership.organization

    try:
        org = Organization(name=f"{current_user.username}'s Workspace")
        db.add(org)
        db.commit()
        db.refresh(org)

        mem = OrganizationMember(user_id=current_user.id, organization_id=org.id, role="owner")
        db.add(mem)
        db.commit()
        return org
    except Exception as e:
        print(f"Failed to create default org: {e}")
        raise HTTPException(status_code=500, detail="Organization context missing")


def resolve_current_org_for_user(db: Session, current_user: User, org_id: Optional[str]) -> Organization:
    if org_id is not None:
        try:
            parsed_org_id = int(org_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid org_id")

        membership = (
            db.query(OrganizationMember)
            .filter(
                OrganizationMember.user_id == current_user.id,
                OrganizationMember.organization_id == parsed_org_id,
            )
            .first()
        )
        if not membership:
            raise HTTPException(status_code=403, detail="Not authorized")
        return membership.organization

    membership = (
        db.query(OrganizationMember)
        .filter(OrganizationMember.user_id == current_user.id)
        .order_by(OrganizationMember.created_at.asc())
        .first()
    )
    if membership:
        return membership.organization

    org = Organization(name=f"{current_user.username}'s Workspace")
    db.add(org)
    db.commit()
    db.refresh(org)

    mem = OrganizationMember(user_id=current_user.id, organization_id=org.id, role="owner")
    db.add(mem)
    db.commit()
    return org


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


@router.get("/api/brand-profiles", response_model=List[BrandProfileOut])
def list_brand_profiles(
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    items = (
        db.query(BrandProfile)
        .filter(
            (BrandProfile.organization_id == current_org.id)
            | ((BrandProfile.organization_id == None) & (BrandProfile.user_id == current_user.id))
        )
        .order_by(BrandProfile.created_at.desc())
        .all()
    )
    out: List[BrandProfileOut] = []
    for it in items:
        try:
            profile = json.loads(it.profile_json) if it.profile_json else {}
        except Exception:
            profile = {}
        out.append(
            BrandProfileOut(
                id=it.id,
                name=it.name,
                profile=profile,
                created_at=it.created_at,
                updated_at=it.updated_at or it.created_at,
            )
        )
    return out


@router.post("/api/brand-profiles", response_model=BrandProfileOut)
def create_brand_profile(
    req: BrandProfileCreate,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    bp = BrandProfile(
        organization_id=current_org.id,
        user_id=current_user.id,
        name=req.name,
        profile_json=json.dumps(req.profile, ensure_ascii=False, default=str),
    )
    db.add(bp)
    db.commit()
    db.refresh(bp)
    return BrandProfileOut(
        id=bp.id,
        name=bp.name,
        profile=req.profile,
        created_at=bp.created_at,
        updated_at=bp.updated_at or bp.created_at,
    )


@router.put("/api/brand-profiles/{brand_profile_id}", response_model=BrandProfileOut)
def update_brand_profile(
    brand_profile_id: int,
    req: BrandProfileUpdate,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    bp = db.query(BrandProfile).filter(BrandProfile.id == brand_profile_id).first()
    if not bp:
        raise HTTPException(status_code=404, detail="Brand profile not found")

    is_owner = bp.organization_id == current_org.id or (bp.organization_id is None and bp.user_id == current_user.id)
    if not is_owner:
        raise HTTPException(status_code=403, detail="Not authorized")

    if req.name is not None:
        bp.name = req.name
    if req.profile is not None:
        bp.profile_json = json.dumps(req.profile, ensure_ascii=False, default=str)
    bp.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(bp)

    try:
        profile = json.loads(bp.profile_json) if bp.profile_json else {}
    except Exception:
        profile = {}
    return BrandProfileOut(
        id=bp.id,
        name=bp.name,
        profile=profile,
        created_at=bp.created_at,
        updated_at=bp.updated_at or bp.created_at,
    )


@router.delete("/api/brand-profiles/{brand_profile_id}")
def delete_brand_profile(
    brand_profile_id: int,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    bp = db.query(BrandProfile).filter(BrandProfile.id == brand_profile_id).first()
    if not bp:
        raise HTTPException(status_code=404, detail="Brand profile not found")

    is_owner = bp.organization_id == current_org.id or (bp.organization_id is None and bp.user_id == current_user.id)
    if not is_owner:
        raise HTTPException(status_code=403, detail="Not authorized")

    db.delete(bp)
    db.commit()
    return {"status": "deleted"}
