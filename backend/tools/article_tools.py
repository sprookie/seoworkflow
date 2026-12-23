"""SEO 长文工具：落库到用户命名空间、读取与 Markdown 导出。"""

import json
import re
from datetime import datetime
from typing import Optional

from langchain.tools import ToolRuntime
from langchain_core.tools import tool

from backend.tools.runtime_identity import runtime_user_id


def make_slug(text: str, max_len: int = 80) -> str:
    s = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]+", "-", (text or "").strip()).strip("-").lower()
    return (s[:max_len].strip("-") or "article")


def build_markdown_export(
    *,
    title: str,
    content_md: str,
    slug: str = "",
    main_keyword: str = "",
    language: str = "en",
    created_at: Optional[datetime] = None,
) -> str:
    """生成带 YAML frontmatter 的标准 Markdown 文件内容。"""
    eff_slug = make_slug(slug or title)
    date_str = (created_at or datetime.utcnow()).strftime("%Y-%m-%d")
    lines = [
        "---",
        f'title: "{title.replace(chr(34), chr(39))}"',
        f'slug: "{eff_slug}"',
        f"language: {language or 'en'}",
        f"date: {date_str}",
    ]
    if main_keyword:
        lines.append(f'main_keyword: "{main_keyword.replace(chr(34), chr(39))}"')
    lines.extend(["---", "", (content_md or "").strip(), ""])
    return "\n".join(lines)


@tool
def save_article(
    title: str,
    content_md: str,
    main_keyword: str = "",
    language: str = "en",
    slug: str = "",
    thread_id: str = "",
    runtime: ToolRuntime = None,
) -> str:
    """
    保存一篇完整的 SEO 长文到当前用户的文章库（正文 Markdown）。
    返回 article_id 与导出信息。正文不要再通过工具二次改写。

    参数:
      title: 文章标题
      content_md: 完整 Markdown 正文（含 H2/H3、段落、列表、FAQ 等）
      main_keyword: 核心关键词
      language: 文章语言（如 en / zh）
      slug: URL slug（可选，缺省由标题生成）
      thread_id: 会话 ID（可选）
    """
    uid = runtime_user_id(runtime)
    from backend.db.session import SessionLocal
    from backend.db.models import Article

    eff_slug = make_slug(slug or title)
    db = SessionLocal()
    try:
        record = Article(
            user_id=uid,
            thread_id=thread_id or None,
            title=title.strip()[:300],
            slug=eff_slug,
            main_keyword=(main_keyword or "").strip()[:300] or None,
            language=(language or "en").strip()[:16],
            content_md=(content_md or "").strip(),
            meta_json=json.dumps({"main_keyword": main_keyword, "slug": eff_slug}, ensure_ascii=False),
            status="draft",
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return json.dumps({
            "success": True,
            "article_id": record.id,
            "title": record.title,
            "slug": record.slug,
            "export_hint": f"调用 export_article_markdown(article_id={record.id}) 或访问 /api/articles/{record.id}/export 下载 Markdown",
        }, ensure_ascii=False)
    finally:
        db.close()


@tool
def get_article(article_id: int, runtime: ToolRuntime = None) -> str:
    """按 ID 读取当前用户名下的一篇文章正文（Markdown）。跨用户不可见。"""
    uid = runtime_user_id(runtime)
    from backend.db.session import SessionLocal
    from backend.db.models import Article

    db = SessionLocal()
    try:
        a = db.query(Article).filter(Article.id == article_id, Article.user_id == uid).first()
        if not a:
            return json.dumps({"error": "文章不存在或无权访问"}, ensure_ascii=False)
        return json.dumps({
            "article_id": a.id,
            "title": a.title,
            "slug": a.slug,
            "main_keyword": a.main_keyword,
            "language": a.language,
            "content_md": a.content_md,
        }, ensure_ascii=False)
    finally:
        db.close()


@tool
def export_article_markdown(article_id: int, runtime: ToolRuntime = None) -> str:
    """导出当前用户名下文章的完整 Markdown 文件文本（含 frontmatter）。"""
    uid = runtime_user_id(runtime)
    from backend.db.session import SessionLocal
    from backend.db.models import Article

    db = SessionLocal()
    try:
        a = db.query(Article).filter(Article.id == article_id, Article.user_id == uid).first()
        if not a:
            return json.dumps({"error": "文章不存在或无权访问"}, ensure_ascii=False)
        return build_markdown_export(
            title=a.title,
            content_md=a.content_md,
            slug=a.slug or "",
            main_keyword=a.main_keyword or "",
            language=a.language or "en",
            created_at=a.created_at,
        )
    finally:
        db.close()
