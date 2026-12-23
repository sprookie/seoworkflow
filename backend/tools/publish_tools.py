"""
社媒帖子持久化工具
所有写库/查询均强制绑定 runtime context 中的 user_id，campaign_id 仅作归属校验后的关联。
"""

import json
import re
from datetime import datetime, timedelta
from typing import List, Optional

from langchain.tools import ToolRuntime
from langchain_core.tools import tool

from backend.tools.runtime_identity import runtime_user_id

VALID_POST_TYPES = {"产品", "案例", "公司文化", "公司介绍", "展会", "其他"}


@tool
def save_posts_to_db(posts_json: str, campaign_id: int = 0, runtime: ToolRuntime = None) -> str:
    """
    将生成的社媒帖子保存到当前用户的数据库排期队列（默认 status=queued）。
    每条帖子包含 title、post_type（产品/案例/公司文化/公司介绍/展会/其他）、platform、content、scheduled_at。

    参数:
      posts_json: 帖子列表 JSON 字符串
      campaign_id: 当前用户名下的 SocialCampaign ID；0 表示不关联 campaign 的独立帖子
    """
    uid = runtime_user_id(runtime)
    try:
        posts = json.loads(posts_json) if isinstance(posts_json, str) else posts_json
    except json.JSONDecodeError as exc:
        return json.dumps({"error": f"posts_json 格式错误: {exc}"}, ensure_ascii=False)

    if not isinstance(posts, list) or not posts:
        return json.dumps({"error": "posts 列表为空或不是数组"}, ensure_ascii=False)

    try:
        saved_posts = _persist_posts(posts, user_id=uid, campaign_id=campaign_id)
        return json.dumps({
            "success": True,
            "saved_count": len(saved_posts),
            "post_ids": [p["id"] for p in saved_posts],
            "posts": saved_posts,
            "message": f"已保存 {len(saved_posts)} 条帖子到当前用户排期队列。",
        }, ensure_ascii=False)
    except ValueError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"error": f"数据库写入失败: {exc}"}, ensure_ascii=False)


@tool
def get_campaign_posts(campaign_id: int, runtime: ToolRuntime = None) -> str:
    """
    查询当前用户指定 Campaign 下已生成的帖子，避免标题重复。跨用户 Campaign 不可见。

    参数:
      campaign_id: SocialCampaign ID
    """
    uid = runtime_user_id(runtime)
    try:
        from backend.db.session import SessionLocal
        from backend.db.models import ScheduledPost, SocialCampaign

        db = SessionLocal()
        try:
            if campaign_id:
                owned_campaign = (
                    db.query(SocialCampaign)
                    .filter(SocialCampaign.id == campaign_id, SocialCampaign.user_id == uid)
                    .first()
                )
                if not owned_campaign:
                    return json.dumps({"error": "Campaign 不存在或无权访问"}, ensure_ascii=False)
                posts = (
                    db.query(ScheduledPost)
                    .filter(ScheduledPost.campaign_id == campaign_id, ScheduledPost.user_id == uid)
                    .all()
                )
            else:
                posts = (
                    db.query(ScheduledPost)
                    .filter(ScheduledPost.campaign_id.is_(None), ScheduledPost.user_id == uid)
                    .all()
                )
        finally:
            db.close()

        return json.dumps({
            "campaign_id": campaign_id,
            "post_count": len(posts),
            "existing_titles": [p.title for p in posts if p.title],
            "posts": [
                {
                    "id": p.id,
                    "title": p.title,
                    "post_type": p.post_type,
                    "platform": p.platform,
                    "status": p.status,
                    "content_preview": (p.content or "")[:100],
                    "scheduled_at": p.scheduled_at.isoformat() if p.scheduled_at else None,
                }
                for p in posts
            ],
        }, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


def _persist_posts(posts: list, user_id: int, campaign_id: int = 0) -> list:
    """将帖子写入数据库；校验 campaign 归属当前用户，所有记录强制写 user_id。"""
    from backend.db.session import SessionLocal
    from backend.db.models import ScheduledPost, SocialCampaign

    db = SessionLocal()
    saved_posts = []
    now = datetime.utcnow()
    try:
        effective_campaign_id: Optional[int] = None
        if campaign_id:
            owned_campaign = (
                db.query(SocialCampaign)
                .filter(SocialCampaign.id == campaign_id, SocialCampaign.user_id == user_id)
                .first()
            )
            if not owned_campaign:
                raise ValueError(f"Campaign {campaign_id} 不存在或不属于当前用户，拒绝写入")
            effective_campaign_id = campaign_id

        schedule_plan = _build_schedule_plan(posts=posts, now=now)
        existing_q = db.query(ScheduledPost).filter(ScheduledPost.user_id == user_id)
        if effective_campaign_id is not None:
            existing_q = existing_q.filter(ScheduledPost.campaign_id == effective_campaign_id)
        existing_titles = {_normalize_title_key(p.title) for p in existing_q.all() if p.title}

        for idx, post in enumerate(posts):
            platform = (post.get("platform") or "linkedin").lower()
            title = _make_unique_title(
                _normalize_title(post.get("title"), post.get("content", "")),
                existing_titles,
            )
            post_type = _normalize_post_type(post.get("post_type"))
            content = (post.get("content") or "").strip()
            scheduled_at = schedule_plan[idx]

            record = ScheduledPost(
                user_id=user_id,
                campaign_id=effective_campaign_id,
                platform=platform,
                title=title,
                post_type=post_type,
                content=content,
                status="queued",
                scheduled_at=scheduled_at,
            )
            db.add(record)
            db.flush()
            saved_posts.append({"id": record.id, "title": title, "post_type": post_type, "platform": platform})

        db.commit()
        return saved_posts
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _parse_scheduled_at(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.replace(tzinfo=None)
        return parsed
    except ValueError:
        return None


def _normalize_title(title: Optional[str], content: Optional[str]) -> str:
    raw = (title or "").strip()
    if raw:
        return re.sub(r"\s+", " ", raw)[:120]
    fallback = (content or "").strip().splitlines()[0] if (content or "").strip() else "未命名帖子"
    fallback = re.sub(r"\s+", " ", fallback)
    return fallback[:120] or "未命名帖子"


def _normalize_title_key(title: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (title or "").strip()).lower()


def _make_unique_title(title: str, existing_titles: set[str]) -> str:
    base = title[:110].strip() or "未命名帖子"
    candidate = base
    suffix = 2
    while _normalize_title_key(candidate) in existing_titles:
        candidate = f"{base[:100]} ({suffix})"
        suffix += 1
    existing_titles.add(_normalize_title_key(candidate))
    return candidate


def _normalize_post_type(value: Optional[str]) -> str:
    raw = re.sub(r"\s+", "", str(value or ""))
    if raw in VALID_POST_TYPES:
        return raw
    mapping = {
        "product": "产品",
        "products": "产品",
        "case": "案例",
        "case_study": "案例",
        "companyculture": "公司文化",
        "culture": "公司文化",
        "companyintroduction": "公司介绍",
        "companyintro": "公司介绍",
        "introduction": "公司介绍",
        "tradeshow": "展会",
        "event": "展会",
        "other": "其他",
    }
    return mapping.get(raw.lower(), "其他")


def _build_schedule_plan(posts: list, now: datetime) -> List[datetime]:
    parsed_times: List[Optional[datetime]] = [_parse_scheduled_at(p.get("scheduled_at")) for p in posts]
    valid_times = [dt for dt in parsed_times if dt and dt > now + timedelta(minutes=5)]

    should_rebalance = True
    if len(valid_times) >= 2 and _per_platform_span_ok(posts=posts, parsed_times=parsed_times, now=now):
        should_rebalance = False

    if not should_rebalance:
        fallback_slot = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        result: List[datetime] = []
        for dt in parsed_times:
            if dt and dt > now + timedelta(minutes=5):
                result.append(dt)
            else:
                result.append(fallback_slot)
                fallback_slot = fallback_slot + timedelta(hours=4)
        return result

    return _rebalance_schedule_per_platform(posts=posts, now=now, valid_times=valid_times)


def _per_platform_span_ok(posts: list, parsed_times: List[Optional[datetime]], now: datetime) -> bool:
    grouped: dict[str, List[datetime]] = {}
    for idx, post in enumerate(posts):
        platform = str(post.get("platform") or "linkedin").lower()
        dt = parsed_times[idx]
        if not dt or dt <= now + timedelta(minutes=5):
            return False
        grouped.setdefault(platform, []).append(dt)

    for times in grouped.values():
        if len(times) >= 2 and (max(times) - min(times)) < timedelta(days=20):
            return False
    return True


def _rebalance_schedule_per_platform(posts: list, now: datetime, valid_times: List[datetime]) -> List[datetime]:
    base = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    if valid_times:
        earliest = min(valid_times)
        if earliest > now + timedelta(minutes=5):
            base = earliest

    platform_order: List[str] = []
    grouped_indices: dict[str, List[int]] = {}
    for idx, post in enumerate(posts):
        platform = str(post.get("platform") or "linkedin").lower()
        if platform not in grouped_indices:
            platform_order.append(platform)
            grouped_indices[platform] = []
        grouped_indices[platform].append(idx)

    result: List[Optional[datetime]] = [None] * len(posts)
    window = timedelta(days=30)

    for p_idx, platform in enumerate(platform_order):
        indices = grouped_indices[platform]
        count = len(indices)
        platform_base = base.replace(hour=(10 + (p_idx % 4) * 2), minute=0, second=0, microsecond=0)
        if platform_base <= now + timedelta(minutes=5):
            platform_base = platform_base + timedelta(days=1)

        if count == 1:
            result[indices[0]] = platform_base
            continue

        step = window / (count - 1)
        for i, original_idx in enumerate(indices):
            result[original_idx] = platform_base + step * i

    return [dt if dt is not None else base for dt in result]
