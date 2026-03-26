from datetime import datetime, timedelta
from typing import Any, Dict, List, Tuple

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.analytics import get_analytics_provider
from backend.auth import get_current_user
from backend.db.models import ScheduledPost, SocialCampaign, SocialConnection, User
from backend.db.session import get_db

router = APIRouter()


def _month_bounds(now: datetime) -> Tuple[datetime, datetime, datetime, datetime]:
    current_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    prev_end = current_start
    prev_start = (current_start - timedelta(days=1)).replace(day=1)
    next_month = (current_start + timedelta(days=32)).replace(day=1)
    return current_start, next_month, prev_start, prev_end


def _build_local_planning_data(db: Session, user_id: int) -> Dict[str, Any]:
    campaigns = db.query(SocialCampaign).filter(SocialCampaign.user_id == user_id).all()
    campaign_ids = [campaign.id for campaign in campaigns]
    posts = db.query(ScheduledPost).filter(ScheduledPost.campaign_id.in_(campaign_ids)).all() if campaign_ids else []

    month_start, month_end, _, _ = _month_bounds(datetime.utcnow())
    month_posts = [post for post in posts if post.scheduled_at and month_start <= post.scheduled_at < month_end]

    categories = ["产品", "公司文化", "案例", "公司介绍", "展会", "其他"]
    targets = {
        "产品": 4,
        "公司文化": 4,
        "案例": 3,
        "公司介绍": 2,
        "展会": 2,
        "其他": 2,
    }
    display_names = {
        "产品": "产品介绍",
        "公司文化": "企业文化",
        "案例": "案例展示",
        "公司介绍": "公司介绍",
        "展会": "展会动态",
        "其他": "其他",
    }
    segment_colors = {
        "产品介绍": "#f59e0b",
        "企业文化": "#fbbf24",
        "案例展示": "#f97316",
        "公司介绍": "#fde68a",
        "展会动态": "#fed7aa",
        "其他": "#d1d5db",
    }
    posted_statuses = {"queued", "published"}

    pending_content: List[Dict[str, Any]] = []
    goal_segments: List[Dict[str, Any]] = []
    total_done = 0
    total_target = 0

    for category in categories:
        category_posts = [post for post in month_posts if (post.post_type or "其他") == category]
        done = len([post for post in category_posts if post.status in posted_statuses])
        total = targets.get(category, max(len(category_posts), 1))
        title = display_names.get(category, category)
        total_done += done
        total_target += total
        pending_content.append({"title": title, "done": done, "total": total, "source": "local"})
        goal_segments.append({"title": title, "done": done, "total": total, "color": segment_colors.get(title, "#d1d5db")})

    calendar_items = [
        {
            "id": post.id,
            "title": post.title or post.platform,
            "post_type": post.post_type or "其他",
            "status": post.status,
            "platform": post.platform,
            "scheduled_at": post.scheduled_at.isoformat() if post.scheduled_at else None,
        }
        for post in sorted(month_posts, key=lambda item: item.scheduled_at or datetime.utcnow())
    ]

    return {
        "pending_content": pending_content,
        "goal": {"current": total_done, "target": total_target or 1, "source": "local", "segments": goal_segments},
        "calendar_items": calendar_items,
    }


@router.get("/dashboard")
async def get_social_dashboard(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    linkedin_conn = (
        db.query(SocialConnection)
        .filter(SocialConnection.user_id == current_user.id, SocialConnection.platform == "linkedin")
        .first()
    )

    if not linkedin_conn:
        return {"has_connection": False, "platform": "linkedin", "reason": "linkedin_not_connected"}

    analytics_provider = get_analytics_provider()
    analytics_snapshot = await analytics_provider.get_snapshot(linkedin_conn)
    local_data = _build_local_planning_data(db, int(current_user.id))

    return {
        "has_connection": True,
        "platform": "linkedin",
        "username": getattr(linkedin_conn, "account_name", None) or current_user.username,
        "analytics": {
            "provider": analytics_snapshot.provider,
            "is_live": analytics_snapshot.is_live,
            "connected": analytics_snapshot.connected,
            "message": analytics_snapshot.message,
            "meta": analytics_snapshot.meta,
        },
        "stats": analytics_snapshot.stats,
        "pending_content": local_data["pending_content"],
        "goal": local_data["goal"],
        "calendar_items": local_data["calendar_items"],
    }
