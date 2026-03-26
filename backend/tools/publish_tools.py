"""
发布工具集
===========
Agent 用于持久化和发布社媒帖子的工具。
"""

import json
from datetime import datetime, timedelta
from typing import List, Optional
import re

from langchain_core.tools import tool

VALID_POST_TYPES = {"产品", "案例", "公司文化", "公司介绍", "展会", "其他"}


@tool
def save_posts_to_db(posts_json: str, campaign_id: int = 0) -> str:
    """
    将 Agent 生成的帖子列表保存到数据库排期队列。
    帖子将以 "queued" 状态入库，由 RQ Worker 在 scheduled_at 时间自动发布。
    返回 JSON 字符串，包含保存的帖子 ID 列表。

    参数:
      posts_json:  帖子列表 JSON 字符串。每条帖子格式：
                   {
                     "title": "帖子标题",
                     "post_type": "产品|案例|公司文化|公司介绍|展会|其他",
                     "platform": "linkedin",
                     "content": "...",
                     "scheduled_at": "2026-02-25T10:00:00"
                   }
      campaign_id: 关联的 SocialCampaign ID（整数，0 表示独立帖子）
    """
    try:
        posts = json.loads(posts_json) if isinstance(posts_json, str) else posts_json
    except json.JSONDecodeError as exc:
        return json.dumps({"error": f"posts_json 格式错误: {exc}"}, ensure_ascii=False)

    if not posts:
        return json.dumps({"error": "posts 列表为空"}, ensure_ascii=False)

    try:
        saved_posts = _persist_posts(posts, campaign_id)
        return json.dumps({
            "success": True,
            "saved_count": len(saved_posts),
            "post_ids": [p["id"] for p in saved_posts],
            "posts": saved_posts,
            "message": f"已成功排期 {len(saved_posts)} 条帖子。",
        }, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"error": f"数据库写入失败: {exc}"}, ensure_ascii=False)


@tool
def get_campaign_posts(campaign_id: int) -> str:
    """
    查询指定 Campaign 下已生成的帖子列表。
    返回 JSON 字符串，包含帖子 ID、标题、帖子类型、平台、状态和内容摘要。
    在生成新帖子前应先调用本工具，读取 existing_titles，避免标题冲突。

    参数:
      campaign_id: SocialCampaign ID
    """
    try:
        from backend.db.session import SessionLocal
        from backend.db.models import ScheduledPost

        db = SessionLocal()
        posts = db.query(ScheduledPost).filter(
            ScheduledPost.campaign_id == campaign_id
        ).all()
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


def _persist_posts(posts: list, campaign_id: int) -> list:
    """将帖子写入数据库，返回已保存的帖子元信息。"""
    from backend.db.session import SessionLocal
    from backend.db.models import ScheduledPost

    db = SessionLocal()
    saved_posts = []
    now = datetime.utcnow()
    schedule_plan = _build_schedule_plan(posts=posts, now=now)
    try:
        existing_titles = set()
        if campaign_id:
            existing_posts = db.query(ScheduledPost).filter(ScheduledPost.campaign_id == campaign_id).all()
            existing_titles = {_normalize_title_key(p.title) for p in existing_posts if p.title}

        for idx, post in enumerate(posts):
            platform = (post.get("platform") or "unknown").lower()
            title = _make_unique_title(
                _normalize_title(post.get("title"), post.get("content", "")),
                existing_titles,
            )
            post_type = _normalize_post_type(post.get("post_type"))
            content = _normalize_content_for_platform(platform=platform, content=post.get("content", ""))
            scheduled_at = schedule_plan[idx]

            record = ScheduledPost(
                campaign_id=campaign_id or None,
                platform=platform,
                title=title,
                post_type=post_type,
                content=content,
                status="queued",
                scheduled_at=scheduled_at,
            )
            db.add(record)
            db.flush()
            saved_posts.append(
                {
                    "id": record.id,
                    "title": title,
                    "post_type": post_type,
                    "platform": platform,
                }
            )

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
    """
    统一排期策略：
    1) 若 AI 已给出且整体跨度 >= 20 天，则尽量沿用；
    2) 否则自动将帖子均匀分布到 30 天窗口内，避免集中在前几天。
    """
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
    """检查每个平台的排期跨度是否已经足够（>=20天）。"""
    grouped: dict[str, List[datetime]] = {}
    for idx, post in enumerate(posts):
        platform = str(post.get("platform") or "unknown").lower()
        dt = parsed_times[idx]
        if not dt or dt <= now + timedelta(minutes=5):
            return False
        grouped.setdefault(platform, []).append(dt)

    for times in grouped.values():
        if len(times) >= 2 and (max(times) - min(times)) < timedelta(days=20):
            return False
    return True


def _rebalance_schedule_per_platform(posts: list, now: datetime, valid_times: List[datetime]) -> List[datetime]:
    """
    将每个平台的帖子独立地均匀分布在 30 天窗口内。
    这样不会出现平台 A 挤在前几天、平台 B 挤在后几天的问题。
    """
    base = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    if valid_times:
        earliest = min(valid_times)
        if earliest > now + timedelta(minutes=5):
            base = earliest

    # 稳定的平台顺序（按首次出现）
    platform_order: List[str] = []
    grouped_indices: dict[str, List[int]] = {}
    for idx, post in enumerate(posts):
        platform = str(post.get("platform") or "unknown").lower()
        if platform not in grouped_indices:
            platform_order.append(platform)
            grouped_indices[platform] = []
        grouped_indices[platform].append(idx)

    result: List[Optional[datetime]] = [None] * len(posts)
    window = timedelta(days=30)

    for p_idx, platform in enumerate(platform_order):
        indices = grouped_indices[platform]
        count = len(indices)
        # 每个平台用不同小时槽位，避免完全相同时间戳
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


def _normalize_content_for_platform(platform: str, content: str) -> str:
    text = (content or "").strip()
    if not text:
        return text

    hashtag_count = len(re.findall(r"#\\S+", text))
    if hashtag_count < 2:
        text = text + " #B2B #Optics"

    if platform == "linkedin" and len(text) < 140:
        text += (
            "\n\n我们面向B2B客户提供可落地的测试验证支持，"
            "欢迎交流你的具体应用场景与指标需求。"
        )

    if platform in {"twitter", "x"} and len(text) < 60:
        text += " 欢迎私信交流更多细节。"

    return text
