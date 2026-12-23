from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import relationship

from backend.db.session import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    refresh_token_hash = Column(String, nullable=True)
    refresh_token_issued_at = Column(DateTime, nullable=True)

    threads = relationship("Thread", back_populates="user")
    images = relationship("Image", back_populates="user")
    social_connections = relationship("SocialConnection", back_populates="user")
    brand_profiles = relationship("BrandProfile", back_populates="user")
    refresh_sessions = relationship("RefreshSession", back_populates="user")
    social_campaigns = relationship("SocialCampaign", back_populates="user")
    articles = relationship("Article", back_populates="user")


class RefreshSession(Base):
    __tablename__ = "refresh_sessions"

    id = Column(String, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    token_hash = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    user_agent = Column(String, nullable=True)
    ip_address = Column(String, nullable=True)

    user = relationship("User", back_populates="refresh_sessions")


class Thread(Base):
    __tablename__ = "threads"
    __table_args__ = (Index("idx_threads_user_created_at", "user_id", "created_at"),)

    id = Column(Integer, primary_key=True, index=True)
    thread_id = Column(String, unique=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    product_name = Column(String)
    app_type = Column(String, default="agent_chat")
    model_provider = Column(String, default="openrouter")
    status = Column(String, default="active")
    created_at = Column(DateTime, default=datetime.utcnow)
    run_id = Column(String, nullable=True)
    run_status = Column(String, nullable=True)
    last_values_json = Column(Text, nullable=True)
    last_next_json = Column(Text, nullable=True)
    last_interrupt_json = Column(Text, nullable=True)
    last_state_updated_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="threads")


class Image(Base):
    __tablename__ = "images"
    __table_args__ = (Index("idx_images_user_created_at", "user_id", "created_at"),)

    id = Column(Integer, primary_key=True, index=True)
    filepath = Column(String)
    prompt = Column(String)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="images")


class SocialConnection(Base):
    __tablename__ = "social_connections"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    platform = Column(String)
    access_token = Column(String)
    refresh_token = Column(String, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    account_id = Column(String, nullable=True)
    account_name = Column(String, nullable=True)

    user = relationship("User", back_populates="social_connections")


class BrandProfile(Base):
    __tablename__ = "brand_profiles"
    __table_args__ = (Index("idx_brand_profiles_user_created_at", "user_id", "created_at"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String, index=True)
    profile_json = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="brand_profiles")


class Article(Base):
    """用户级长文产物（SEO 写作 subagent 落库，支持 Markdown 导出）。"""

    __tablename__ = "articles"
    __table_args__ = (Index("idx_articles_user_created_at", "user_id", "created_at"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    thread_id = Column(String, nullable=True, index=True)
    title = Column(String(300), nullable=False)
    slug = Column(String(200), nullable=True)
    main_keyword = Column(String(300), nullable=True)
    language = Column(String(16), default="en")
    content_md = Column(Text, nullable=False, default="")
    meta_json = Column(Text, nullable=True)
    status = Column(String(32), default="draft", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="articles")


# ─────────────────────────── Social Media Campaign ───────────────────────────

class SocialCampaign(Base):
    """一次社媒任务：素材解析 → 帖子生成 → 排期发布（用户级隔离）。"""

    __tablename__ = "social_campaigns"
    __table_args__ = (Index("idx_social_campaigns_user_created_at", "user_id", "created_at"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String, index=True)
    # "pending" | "running" | "done" | "error" | "stopped"
    status = Column(String, default="pending")
    agent_log = Column(Text, nullable=True)
    material_dir = Column(String, nullable=True)
    brand_context_json = Column(Text, nullable=True)
    target_platforms = Column(String, default="linkedin")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="social_campaigns")
    posts = relationship("ScheduledPost", back_populates="campaign", cascade="all, delete-orphan")


class ScheduledPost(Base):
    """由 Agent 生成并排期的单条社媒帖子。"""

    __tablename__ = "scheduled_posts"
    __table_args__ = (Index("idx_scheduled_posts_user_status_sched", "user_id", "status", "scheduled_at"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    campaign_id = Column(Integer, ForeignKey("social_campaigns.id"), nullable=True)
    platform = Column(String)          # linkedin / twitter / weibo …
    title = Column(String, nullable=True)
    post_type = Column(String, nullable=True)
    content = Column(Text)
    # "draft" | "queued" | "published" | "failed"
    status = Column(String, default="draft")
    scheduled_at = Column(DateTime, nullable=True)
    published_at = Column(DateTime, nullable=True)
    publish_result = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User")
    campaign = relationship("SocialCampaign", back_populates="posts")


class AgentRun(Base):
    """一次 Agent 执行记录（用户级、租约与取消状态落库，替代进程内字典）。"""

    __tablename__ = "agent_runs"
    __table_args__ = (
        Index("idx_agent_runs_user_created", "user_id", "created_at"),
        Index("idx_agent_runs_thread_status", "thread_id", "status"),
    )

    id = Column(String(64), primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    thread_id = Column(String(128), nullable=False)
    run_kind = Column(String(32), default="chat", nullable=False)  # chat / resume / campaign
    # queued | running | interrupted | done | error | cancelled
    status = Column(String(32), default="queued", nullable=False)
    campaign_id = Column(Integer, ForeignKey("social_campaigns.id"), nullable=True)
    external_run_id = Column(String(128), nullable=True)  # LangGraph Server run_id
    cancel_requested = Column(Boolean, default=False, nullable=False)
    lease_owner = Column(String(128), nullable=True)
    lease_expires_at = Column(DateTime, nullable=True)
    error = Column(Text, nullable=True)
    result_preview = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User")
    campaign = relationship("SocialCampaign")
