"""用户级共享业务工具：素材读取、品牌档案、文章检索、社媒 Campaign 与发布入队。

所有工具的身份均来自 ToolRuntime（由 LangGraph context 注入），
任何查询/写入都强制带 user_id 过滤。
"""

import json
from datetime import datetime

from langchain.tools import ToolRuntime
from langchain_core.tools import tool
from langgraph.config import get_store

from agent.context import context_user_id
from backend.tools.article_tools import export_article_markdown, get_article, save_article
from backend.tools.publish_tools import get_campaign_posts, save_posts_to_db


def _store(runtime: ToolRuntime):
    s = getattr(runtime, "store", None)
    if s is not None:
        return s
    try:
        s = get_store()
    except RuntimeError:
        s = None
    if s is None:
        from backend.store_provider import get_business_store
        s = get_business_store()
    return s


def _material_namespace(uid: int) -> tuple[str, str]:
    return (str(uid), "materials")


@tool
def list_materials(limit: int = 50, runtime: ToolRuntime = None) -> str:
    """列出当前用户已上传并解析的素材文档（仅元数据，不含全文），返回 doc_key 供 read_material 读取。"""
    uid = context_user_id(runtime)
    store = _store(runtime)
    safe_limit = max(1, min(int(limit or 50), 200))
    items = store.search(_material_namespace(uid), limit=safe_limit)
    docs = [
        {
            "doc_key": it.key,
            "filename": (it.value or {}).get("filename"),
            "char_count": (it.value or {}).get("char_count"),
            "batch_id": (it.value or {}).get("batch_id"),
        }
        for it in items
    ]
    return json.dumps({"count": len(docs), "documents": docs}, ensure_ascii=False)


@tool
def read_material(doc_key: str, max_chars: int = 20000, runtime: ToolRuntime = None) -> str:
    """按 doc_key 读取当前用户素材的正文文本（跨用户素材不可见）。"""
    uid = context_user_id(runtime)
    store = _store(runtime)
    item = store.get(_material_namespace(uid), key=doc_key)
    if not item or not item.value:
        return json.dumps({"error": "素材不存在或无权访问"}, ensure_ascii=False)
    content = str(item.value.get("content") or "")
    limit = max(1000, min(int(max_chars or 20000), 60000))
    truncated = len(content) > limit
    return json.dumps({
        "doc_key": doc_key,
        "filename": item.value.get("filename"),
        "content": content[:limit],
        "truncated": truncated,
        "total_chars": len(content),
    }, ensure_ascii=False)


@tool
def get_brand_profile(runtime: ToolRuntime = None) -> str:
    """获取当前用户配置的品牌档案（品牌定位、语调、受众、内容偏好）。"""
    uid = context_user_id(runtime)
    from backend.db.models import BrandProfile
    from backend.db.session import SessionLocal

    db = SessionLocal()
    try:
        rows = db.query(BrandProfile).filter(BrandProfile.user_id == uid).order_by(BrandProfile.updated_at.desc()).limit(5).all()
        out = []
        for r in rows:
            try:
                prof = json.loads(r.profile_json) if r.profile_json else {}
            except Exception:
                prof = {}
            out.append({"id": r.id, "name": r.name, "profile": prof})
        return json.dumps({"count": len(out), "brand_profiles": out}, ensure_ascii=False)
    finally:
        db.close()


@tool
def list_articles(keyword: str = "", limit: int = 20, runtime: ToolRuntime = None) -> str:
    """列出当前用户文章库中的文章（可按标题关键词过滤），用于查找 article_id 或改写参考。"""
    uid = context_user_id(runtime)
    from backend.db.models import Article
    from backend.db.session import SessionLocal

    db = SessionLocal()
    try:
        q = db.query(Article).filter(Article.user_id == uid)
        if keyword.strip():
            q = q.filter(Article.title.like(f"%{keyword.strip()[:100]}%"))
        rows = q.order_by(Article.created_at.desc()).limit(max(1, min(int(limit or 20), 100))).all()
        return json.dumps({
            "count": len(rows),
            "articles": [
                {
                    "article_id": r.id,
                    "title": r.title,
                    "slug": r.slug,
                    "main_keyword": r.main_keyword,
                    "language": r.language,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ],
        }, ensure_ascii=False)
    finally:
        db.close()


@tool
def create_social_campaign(name: str, target_platforms: str = "linkedin", runtime: ToolRuntime = None) -> str:
    """为当前用户创建一个社媒内容 Campaign 分组，返回 campaign_id 供批量排期关联。"""
    uid = context_user_id(runtime)
    from backend.db.models import SocialCampaign
    from backend.db.session import SessionLocal

    db = SessionLocal()
    try:
        c = SocialCampaign(
            user_id=uid,
            name=name.strip()[:200] or "未命名 Campaign",
            target_platforms=target_platforms or "linkedin",
            status="draft",
        )
        db.add(c)
        db.commit()
        db.refresh(c)
        return json.dumps({"campaign_id": c.id, "name": c.name}, ensure_ascii=False)
    finally:
        db.close()


@tool
def publish_post_now(post_id: int, runtime: ToolRuntime = None) -> str:
    """将当前用户名下的一条帖子立即投递到发布队列（对外发布前须经过人工审批）。"""
    uid = context_user_id(runtime)
    from backend.db.models import ScheduledPost
    from backend.db.session import SessionLocal
    from backend.publishing import enqueue_publish_post

    db = SessionLocal()
    try:
        p = db.query(ScheduledPost).filter(ScheduledPost.id == post_id, ScheduledPost.user_id == uid).first()
        if not p:
            return json.dumps({"error": "帖子不存在或无权访问"}, ensure_ascii=False)
        job_id = enqueue_publish_post(p.id, user_id=uid)
        p.status = "queued"
        db.commit()
        return json.dumps({"queued": True, "post_id": p.id, "job_id": job_id}, ensure_ascii=False)
    except RuntimeError as exc:
        db.rollback()
        return json.dumps({"error": str(exc)}, ensure_ascii=False)
    finally:
        db.close()


__all__ = [
    "list_materials",
    "read_material",
    "get_brand_profile",
    "list_articles",
    "create_social_campaign",
    "publish_post_now",
    "save_posts_to_db",
    "get_campaign_posts",
    "save_article",
    "get_article",
    "export_article_markdown",
]
