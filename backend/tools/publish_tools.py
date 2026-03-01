"""
发布工具集
===========
Agent 用于持久化和发布社媒帖子的工具。
"""

import json
from datetime import datetime, timedelta
from typing import Optional
import re

from langchain_core.tools import tool


@tool
def save_posts_to_db(posts_json: str, campaign_id: int = 0) -> str:
    """
    将 Agent 生成的帖子列表保存到数据库排期队列。
    帖子将以 "queued" 状态入库，由 RQ Worker 在 scheduled_at 时间自动发布。
    返回 JSON 字符串，包含保存的帖子 ID 列表。

    参数:
      posts_json:  帖子列表 JSON 字符串。每条帖子格式：
                   {"platform": "linkedin", "content": "...", "scheduled_at": "2026-02-25T10:00:00"}
      campaign_id: 关联的 SocialCampaign ID（整数，0 表示独立帖子）
    """
    try:
        posts = json.loads(posts_json) if isinstance(posts_json, str) else posts_json
    except json.JSONDecodeError as exc:
        return json.dumps({"error": f"posts_json 格式错误: {exc}"}, ensure_ascii=False)

    if not posts:
        return json.dumps({"error": "posts 列表为空"}, ensure_ascii=False)

    try:
        saved_ids = _persist_posts(posts, campaign_id)
        return json.dumps({
            "success": True,
            "saved_count": len(saved_ids),
            "post_ids": saved_ids,
            "message": f"已成功排期 {len(saved_ids)} 条帖子。",
        }, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"error": f"数据库写入失败: {exc}"}, ensure_ascii=False)


@tool
def get_campaign_posts(campaign_id: int) -> str:
    """
    查询指定 Campaign 下已生成的帖子列表。
    返回 JSON 字符串，包含帖子 ID、平台、状态和内容摘要。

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
            "posts": [
                {
                    "id": p.id,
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
    """将帖子写入数据库，返回 ID 列表。"""
    from backend.db.session import SessionLocal
    from backend.db.models import ScheduledPost

    db = SessionLocal()
    ids = []
    now = datetime.utcnow()
    next_slot = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    try:
        for post in posts:
            platform = (post.get("platform") or "unknown").lower()
            content = _normalize_content_for_platform(platform=platform, content=post.get("content", ""))
            scheduled_at = None
            if ts := post.get("scheduled_at"):
                try:
                    scheduled_at = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
                    if scheduled_at.tzinfo is not None:
                        scheduled_at = scheduled_at.replace(tzinfo=None)
                except ValueError:
                    pass

            # 兜底策略：若未提供排期或时间已过，则自动滚动到未来时间窗口
            if not scheduled_at or scheduled_at <= now + timedelta(minutes=5):
                scheduled_at = next_slot
                next_slot = next_slot + timedelta(hours=4)

            record = ScheduledPost(
                campaign_id=campaign_id or None,
                platform=platform,
                content=content,
                status="queued",
                scheduled_at=scheduled_at,
            )
            db.add(record)
            db.flush()
            ids.append(record.id)

        db.commit()
        return ids
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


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
