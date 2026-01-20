from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from backend.db.session import Base


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    members = relationship("OrganizationMember", back_populates="organization")
    threads = relationship("Thread", back_populates="organization")
    images = relationship("Image", back_populates="organization")
    brand_profiles = relationship("BrandProfile", back_populates="organization")


class OrganizationMember(Base):
    __tablename__ = "organization_members"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    organization_id = Column(Integer, ForeignKey("organizations.id"))
    role = Column(String, default="member")
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="memberships")
    organization = relationship("Organization", back_populates="members")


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
    memberships = relationship("OrganizationMember", back_populates="user")
    brand_profiles = relationship("BrandProfile", back_populates="user")
    refresh_sessions = relationship("RefreshSession", back_populates="user")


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

    id = Column(Integer, primary_key=True, index=True)
    thread_id = Column(String, unique=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True)
    product_name = Column(String)
    app_type = Column(String, default="seo_blog")
    model_provider = Column(String, default="deepseek")
    status = Column(String, default="active")
    created_at = Column(DateTime, default=datetime.utcnow)
    run_id = Column(String, nullable=True)
    run_status = Column(String, nullable=True)
    last_values_json = Column(Text, nullable=True)
    last_next_json = Column(Text, nullable=True)
    last_interrupt_json = Column(Text, nullable=True)
    last_state_updated_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="threads")
    organization = relationship("Organization", back_populates="threads")


class Image(Base):
    __tablename__ = "images"

    id = Column(Integer, primary_key=True, index=True)
    filepath = Column(String)
    prompt = Column(String)
    user_id = Column(Integer, ForeignKey("users.id"))
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="images")
    organization = relationship("Organization", back_populates="images")


class SocialConnection(Base):
    __tablename__ = "social_connections"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    platform = Column(String)
    access_token = Column(String)
    refresh_token = Column(String, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    account_id = Column(String, nullable=True)
    account_name = Column(String, nullable=True)

    user = relationship("User", back_populates="social_connections")


class BrandProfile(Base):
    __tablename__ = "brand_profiles"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String, index=True)
    profile_json = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="brand_profiles")
    organization = relationship("Organization", back_populates="brand_profiles")
