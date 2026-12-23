"""用户文章库 API：列表、详情、Markdown 导出下载、删除（全部按 user_id 隔离）。"""

from urllib.parse import quote
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.db.models import Article, User
from backend.db.session import get_db
from backend.tools.article_tools import build_markdown_export, make_slug

router = APIRouter()


class ArticleSummary(BaseModel):
    id: int
    title: str
    slug: Optional[str] = None
    main_keyword: Optional[str] = None
    language: Optional[str] = "en"
    status: Optional[str] = "draft"
    created_at: Any
    updated_at: Any


class ArticleDetail(ArticleSummary):
    thread_id: Optional[str] = None
    content_md: str


@router.get("/api/articles", response_model=List[ArticleSummary])
def list_articles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[Article]:
    return db.query(Article).filter(Article.user_id == current_user.id).order_by(Article.created_at.desc()).all()


@router.get("/api/articles/{article_id}", response_model=ArticleDetail)
def get_article_detail(
    article_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Article:
    a = db.query(Article).filter(Article.id == article_id, Article.user_id == current_user.id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Article not found")
    return a


@router.get("/api/articles/{article_id}/export")
def export_article_markdown_file(
    article_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """下载标准 .md 文件（带 YAML frontmatter，UTF-8）。"""
    a = db.query(Article).filter(Article.id == article_id, Article.user_id == current_user.id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Article not found")

    md = build_markdown_export(
        title=a.title,
        content_md=a.content_md or "",
        slug=a.slug or "",
        main_keyword=a.main_keyword or "",
        language=a.language or "en",
        created_at=a.created_at,
    )
    filename = f"{make_slug(a.slug or a.title)}.md"
    ascii_fallback = filename.encode("ascii", "ignore").decode() or "article.md"
    disposition = f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(filename)}"
    return Response(
        content=md.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": disposition},
    )


@router.delete("/api/articles/{article_id}")
def delete_article(
    article_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    a = db.query(Article).filter(Article.id == article_id, Article.user_id == current_user.id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Article not found")
    db.delete(a)
    db.commit()
    return {"status": "deleted", "article_id": article_id}
