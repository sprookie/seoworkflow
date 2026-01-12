import asyncio
import os
import shutil
import uuid
import base64
import hashlib
import uuid
import requests
import json
from typing import Any, Dict, List, Optional
from datetime import datetime, timedelta
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Depends, status, Header, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel
from dotenv import load_dotenv
from sqlalchemy import create_engine, Column, Integer, String, DateTime, ForeignKey, Text, text, inspect, func
from sqlalchemy.orm import sessionmaker, declarative_base, Session, relationship
from passlib.context import CryptContext
from jose import JWTError, jwt
from cryptography.fernet import Fernet, InvalidToken

import httpx
from seoworkflow.utils.image_gen import generate_image
from seoworkflow.utils.social_publisher import publish_to_notion, publish_to_linkedin, publish_to_instagram
# from seoworkflow.graph import workflow  # Removed: Direct graph usage
# from langgraph.checkpoint.memory import MemorySaver # Removed: Memory checkpointer
# from langgraph.types import Command
from seoworkflow.state import BlogState
# from seoworkflow.adapters.llm_client import get_client # Maybe kept for other utils?
from langgraph_sdk import get_client as get_langgraph_client
from urllib.parse import urlencode

# Load environment variables
load_dotenv()
API_KEY = os.getenv("GOOGLE_API_KEY")
SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    allow_insecure_dev_secret = os.getenv("ALLOW_INSECURE_DEV_SECRET", "").lower() in {"1", "true", "yes"}
    if allow_insecure_dev_secret:
        print("WARNING: SECRET_KEY not set; using temporary random SECRET_KEY.")
        SECRET_KEY = os.urandom(32).hex()
    else:
        raise RuntimeError("SECRET_KEY not set in .env")

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30  # Short-lived access token
REFRESH_TOKEN_EXPIRE_DAYS = 7     # Long-lived refresh token
LANGGRAPH_URL = os.getenv("LANGGRAPH_URL", "http://localhost:8123") # Default to local dev server
LANGGRAPH_API_KEY = os.getenv("LANGGRAPH_API_KEY") # P0-2: Service Token
_raw_cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173")
CORS_ORIGINS = [o.strip() for o in _raw_cors_origins.split(",") if o.strip()]

# --- LangGraph Client Setup ---
# We no longer compile the graph locally. We connect to the deployed LangGraph server.
if LANGGRAPH_API_KEY:
    lg_client = get_langgraph_client(url=LANGGRAPH_URL, headers={"X-Api-Key": LANGGRAPH_API_KEY})
else:
    lg_client = get_langgraph_client(url=LANGGRAPH_URL)


# --- Database Setup ---
SQLALCHEMY_DATABASE_URL = (
    os.getenv("POSTGRES_URI")
    or os.getenv("DATABASE_URL")
    or "sqlite:///./seoworkflow.db"
)

engine_kwargs = {}
if SQLALCHEMY_DATABASE_URL.lower().startswith("sqlite"):
    engine_kwargs["connect_args"] = {"check_same_thread": False}

engine = create_engine(SQLALCHEMY_DATABASE_URL, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Models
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
    role = Column(String, default="member") # owner, admin, member
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="memberships")
    organization = relationship("Organization", back_populates="members")

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    
    threads = relationship("Thread", back_populates="user")
    images = relationship("Image", back_populates="user")
    social_connections = relationship("SocialConnection", back_populates="user")
    memberships = relationship("OrganizationMember", back_populates="user")
    brand_profiles = relationship("BrandProfile", back_populates="user")

class Thread(Base):
    __tablename__ = "threads"
    id = Column(Integer, primary_key=True, index=True)
    thread_id = Column(String, unique=True, index=True) # LangGraph Thread ID
    user_id = Column(Integer, ForeignKey("users.id"))
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True) # SaaS: Org Isolation
    product_name = Column(String)
    app_type = Column(String, default="seo_blog") # "seo_blog" or "linkedin"
    model_provider = Column(String, default="deepseek") # "deepseek", "google", "openai"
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
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True) # SaaS: Org Isolation
    created_at = Column(DateTime, default=datetime.utcnow)
    
    user = relationship("User", back_populates="images")
    organization = relationship("Organization", back_populates="images")

class SocialConnection(Base):
    __tablename__ = "social_connections"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    platform = Column(String) # "linkedin", "instagram"
    access_token = Column(String)
    refresh_token = Column(String, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    account_id = Column(String, nullable=True) # Platform specific user ID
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

Base.metadata.create_all(bind=engine)

def _ensure_saas_schema():
    """Ensure SaaS tables and columns exist (Migration Helper)"""
    dialect = engine.dialect.name
    try:
        with engine.begin() as conn:
            if dialect == "sqlite":
                rows = conn.execute(text("PRAGMA table_info(threads)")).fetchall()
                cols = {r[1] for r in rows}
                if "organization_id" not in cols:
                    print("Migrating: Adding organization_id to threads")
                    conn.execute(text("ALTER TABLE threads ADD COLUMN organization_id INTEGER REFERENCES organizations(id)"))

                rows = conn.execute(text("PRAGMA table_info(images)")).fetchall()
                cols = {r[1] for r in rows}
                if "organization_id" not in cols:
                    print("Migrating: Adding organization_id to images")
                    conn.execute(text("ALTER TABLE images ADD COLUMN organization_id INTEGER REFERENCES organizations(id)"))
            else:
                conn.execute(text("ALTER TABLE threads ADD COLUMN IF NOT EXISTS organization_id INTEGER REFERENCES organizations(id)"))
                conn.execute(text("ALTER TABLE images ADD COLUMN IF NOT EXISTS organization_id INTEGER REFERENCES organizations(id)"))
                
    except Exception as e:
        print(f"Warning: SaaS schema migration failed: {e}")

def _ensure_thread_columns():
    dialect = engine.dialect.name
    if dialect == "sqlite":
        required = {
            "run_id": "TEXT",
            "run_status": "TEXT",
            "last_values_json": "TEXT",
            "last_next_json": "TEXT",
            "last_interrupt_json": "TEXT",
            "last_state_updated_at": "DATETIME",
        }
    else:
        required = {
            "run_id": "TEXT",
            "run_status": "TEXT",
            "last_values_json": "TEXT",
            "last_next_json": "TEXT",
            "last_interrupt_json": "TEXT",
            "last_state_updated_at": "TIMESTAMP",
        }
    try:
        with engine.begin() as conn:
            if dialect == "sqlite":
                rows = conn.execute(text("PRAGMA table_info(threads)")).fetchall()
                existing = {r[1] for r in rows}
                for col, col_type in required.items():
                    if col not in existing:
                        conn.execute(text(f"ALTER TABLE threads ADD COLUMN {col} {col_type}"))
            else:
                existing = {c["name"] for c in inspect(conn).get_columns("threads")}
                for col, col_type in required.items():
                    if col not in existing:
                        conn.execute(text(f"ALTER TABLE threads ADD COLUMN IF NOT EXISTS {col} {col_type}"))
    except Exception as e:
        print(f"Warning: failed to ensure thread columns: {e}")

def _ensure_indexes():
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_threads_org_created_at ON threads (organization_id, created_at)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_threads_user_created_at ON threads (user_id, created_at)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_threads_org_status ON threads (organization_id, status)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_images_org_created_at ON images (organization_id, created_at)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_images_user_created_at ON images (user_id, created_at)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_social_user_platform ON social_connections (user_id, platform)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_brand_profiles_org_created_at ON brand_profiles (organization_id, created_at)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_brand_profiles_user_created_at ON brand_profiles (user_id, created_at)"))
    except Exception as e:
        print(f"Warning: failed to ensure indexes: {e}")

_ensure_saas_schema()
_ensure_thread_columns()
_ensure_indexes()

def _get_redirect_uri(platform: str) -> str:
    platform = platform.lower()
    if platform == "linkedin":
        return os.getenv("LINKEDIN_REDIRECT_URI", "http://127.0.0.1:5173/settings/callback/linkedin")
    if platform == "instagram":
        return os.getenv("INSTAGRAM_REDIRECT_URI", "http://127.0.0.1:5173/settings/callback/instagram")
    raise ValueError(f"Unknown platform: {platform}")

# --- Auth Setup ---
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
# Workaround for passlib + bcrypt >= 4.0 removed as we downgraded
# import passlib.handlers.bcrypt
# passlib.handlers.bcrypt.bcrypt.setting_rounds = 12

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def _build_fernet():
    key_bytes = hashlib.sha256(SECRET_KEY.encode("utf-8")).digest()
    fernet_key = base64.urlsafe_b64encode(key_bytes)
    return Fernet(fernet_key)

fernet = _build_fernet()

def encrypt_secret(value: Optional[str]) -> Optional[str]:
    if not value:
        return value
    if value.startswith("enc:"):
        return value
    token = fernet.encrypt(value.encode("utf-8"))
    return "enc:" + token.decode("utf-8")

def decrypt_secret(value: Optional[str]) -> Optional[str]:
    if not value:
        return value
    if not value.startswith("enc:"):
        return value
    token_str = value[4:]
    try:
        decrypted = fernet.decrypt(token_str.encode("utf-8"))
        return decrypted.decode("utf-8")
    except InvalidToken:
        raise RuntimeError("Failed to decrypt secret")

def get_social_token(db: Session, conn: "SocialConnection", field: str) -> Optional[str]:
    stored = getattr(conn, field, None)
    if not stored:
        return stored
    if stored.startswith("enc:"):
        return decrypt_secret(stored)
    encrypted = encrypt_secret(stored)
    setattr(conn, field, encrypted)
    db.add(conn)
    db.commit()
    return stored

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire, "type": "access"})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def create_refresh_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({"exp": expire, "type": "refresh"})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

# --- Dependencies ---
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

async def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise credentials_exception
    return user

async def get_current_org(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_org_id: Optional[str] = Header(None, alias="X-Org-ID"),
) -> Organization:
    """
    SaaS: Get the current organization context.
    For V1, we simply return the first organization the user is a member of (Default Org).
    In V2, this could come from a header like X-Org-ID or query param.
    """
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

async def get_current_user_from_query_or_header(
    token: Optional[str] = None, 
    authorization: Optional[str] = None,
    db: Session = Depends(get_db)
):
    # Try header first (FastAPI doesn't parse 'Authorization' header automatically if not using OAuth2PasswordBearer in dependency)
    # But since we can't easily mix OAuth2PasswordBearer (which raises 401 if missing) with optional query param,
    # we implement custom logic.
    
    auth_token = None
    if authorization:
        scheme, _, param = authorization.partition(" ")
        if scheme.lower() == "bearer":
            auth_token = param
    
    if not auth_token and token:
        auth_token = token
        
    if not auth_token:
        raise HTTPException(status_code=401, detail="Not authenticated")
        
    return await get_current_user(token=auth_token, db=db)

def _resolve_current_org_for_user(db: Session, current_user: "User", org_id: Optional[str]) -> "Organization":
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

# --- App Setup ---
app = FastAPI(title="SEO Workflow Backend", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Directories
UPLOAD_DIR = "uploaded_images"
GENERATED_DIR = "generated_images"
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(GENERATED_DIR, exist_ok=True)

# Pydantic Models
class UserCreate(BaseModel):
    username: str
    password: str

class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str

class RefreshTokenRequest(BaseModel):
    refresh_token: str

class GenerateRequest(BaseModel):
    prompt: str
    model_name: Optional[str] = "google/gemini-3-pro-image-preview"
    input_images: Optional[List[str]] = []
    aspect_ratio: Optional[str] = None

class ThreadCreate(BaseModel):
    thread_id: str
    product_name: str
    app_type: Optional[str] = "seo_blog"
    model_provider: Optional[str] = "deepseek"

class ThreadResponse(BaseModel):
    id: int
    thread_id: str
    product_name: str
    app_type: str
    model_provider: str
    status: str
    created_at: datetime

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

# --- Routes ---

@app.post("/auth/register")
def register(user: UserCreate, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.username == user.username).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Username already registered")
    
    # 1. Create User
    hashed_password = get_password_hash(user.password)
    db_user = User(username=user.username, hashed_password=hashed_password)
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    
    # 2. SaaS: Create Default Organization
    org = Organization(name=f"{user.username}'s Workspace")
    db.add(org)
    db.commit()
    db.refresh(org)
    
    # 3. SaaS: Create Membership
    membership = OrganizationMember(user_id=db_user.id, organization_id=org.id, role="owner")
    db.add(membership)
    db.commit()
    
    return {"username": db_user.username, "org_id": org.id}

@app.post("/token", response_model=Token)
async def login_for_access_token(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(data={"sub": user.username})
    refresh_token = create_refresh_token(data={"sub": user.username})
    return {"access_token": access_token, "refresh_token": refresh_token, "token_type": "bearer"}

@app.post("/auth/refresh", response_model=Token)
async def refresh_token(request: RefreshTokenRequest, db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(request.refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        token_type: str = payload.get("type")
        if username is None or token_type != "refresh":
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise credentials_exception
        
    access_token = create_access_token(data={"sub": user.username})
    # Rotate refresh token (optional, but good practice)
    new_refresh_token = create_refresh_token(data={"sub": user.username})
    
    return {"access_token": access_token, "refresh_token": new_refresh_token, "token_type": "bearer"}

@app.get("/users/me")
async def read_users_me(current_user: User = Depends(get_current_user)):
    return {"username": current_user.username, "id": current_user.id}

def _if_none_match_matches(if_none_match_value: Optional[str], etag: str) -> bool:
    if not if_none_match_value:
        return False
    if if_none_match_value.strip() == "*":
        return True
    parts = [p.strip() for p in if_none_match_value.split(",") if p.strip()]
    return etag in parts or f"W/{etag}" in parts

def _cache_headers(etag: str) -> dict:
    return {
        "ETag": etag,
        "Cache-Control": "private, max-age=0, must-revalidate",
        "Vary": "Authorization, X-Org-ID",
    }

@app.get("/api/brand-profiles", response_model=List[BrandProfileOut])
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

@app.post("/api/brand-profiles", response_model=BrandProfileOut)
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

@app.put("/api/brand-profiles/{brand_profile_id}", response_model=BrandProfileOut)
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

@app.delete("/api/brand-profiles/{brand_profile_id}")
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

# --- Thread Management ---
@app.get("/api/threads", response_model=List[ThreadResponse])
def get_user_threads(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user), 
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db)
):
    # SaaS: Filter by Organization OR User (for legacy)
    # Ideally, we should migrate all old threads to the default org.
    # Here we check both for compatibility.
    q = db.query(Thread).filter(
        (Thread.organization_id == current_org.id) | 
        ((Thread.organization_id == None) & (Thread.user_id == current_user.id))
    )

    stats = q.with_entities(
        func.count(Thread.id),
        func.max(Thread.created_at),
        func.max(Thread.last_state_updated_at),
    ).one()
    count_val, max_created, max_state_updated = stats
    etag_seed = json.dumps(
        {
            "scope": "threads",
            "org_id": current_org.id,
            "user_id": current_user.id,
            "count": int(count_val or 0),
            "max_created_at": (max_created.isoformat() if max_created else None),
            "max_state_updated_at": (max_state_updated.isoformat() if max_state_updated else None),
        },
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    etag = f"\"{hashlib.sha1(etag_seed.encode('utf-8')).hexdigest()}\""

    if _if_none_match_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers=_cache_headers(etag))

    threads = q.order_by(Thread.created_at.desc()).all()
    response.headers.update(_cache_headers(etag))
    return threads

@app.post("/api/threads")
def create_user_thread(
    thread_in: ThreadCreate, 
    current_user: User = Depends(get_current_user), 
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db)
):
    # Check limit (Per Org Limit in SaaS)
    active_count = db.query(Thread).filter(
        Thread.organization_id == current_org.id, 
        Thread.status == "active"
    ).count()
    
    # Also check legacy user limit if no org threads found (just in case)
    if active_count == 0:
         active_count = db.query(Thread).filter(Thread.user_id == current_user.id, Thread.status == "active").count()

    if active_count >= 5: # Bumped limit for SaaS
         raise HTTPException(status_code=400, detail="Maximum 5 active threads allowed per workspace")
    
    db_thread = Thread(
        thread_id=thread_in.thread_id,
        user_id=current_user.id,
        organization_id=current_org.id, # SaaS: Bind to Org
        product_name=thread_in.product_name,
        app_type=thread_in.app_type,
        model_provider=thread_in.model_provider,
        status="active"
    )
    db.add(db_thread)
    db.commit()
    db.refresh(db_thread)
    return db_thread

@app.delete("/api/threads/{thread_id}")
def delete_thread(
    thread_id: str, 
    current_user: User = Depends(get_current_user), 
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db)
):
    # SaaS: Check ownership via Org
    db_thread = db.query(Thread).filter(Thread.thread_id == thread_id).first()
    
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")
        
    # Permission Check
    is_owner = False
    if db_thread.organization_id == current_org.id:
        is_owner = True
    elif db_thread.organization_id is None and db_thread.user_id == current_user.id:
        is_owner = True # Legacy
        
    if not is_owner:
         raise HTTPException(status_code=403, detail="Not authorized to delete this thread")
    
    db.delete(db_thread)
    db.commit()
    return {"status": "deleted"}

# --- Image Studio ---
@app.post("/upload")
async def upload_image(
    file: UploadFile = File(...), 
    current_user: User = Depends(get_current_user), 
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db)
):
    try:
        # Generate safe filename with UUID to prevent collision and guessing
        ext = os.path.splitext(file.filename)[1]
        if not ext:
            ext = ".jpg" # Default
        
        safe_filename = f"org_{current_org.id}_{uuid.uuid4().hex}{ext}" # SaaS: Prefix with Org ID
        file_path = os.path.join(UPLOAD_DIR, safe_filename)
        
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
            
        abs_path = os.path.abspath(file_path)
        
        # Save to DB for ownership tracking
        db_img = Image(
            filepath=abs_path, 
            prompt="User Upload", 
            user_id=current_user.id,
            organization_id=current_org.id # SaaS
        )
        db.add(db_img)
        db.commit()
        db.refresh(db_img)
        
        return {"filename": safe_filename, "filepath": abs_path, "id": db_img.id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/generate")
async def generate(
    request: GenerateRequest, 
    current_user: User = Depends(get_current_user), 
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db)
):
    if not API_KEY:
        raise HTTPException(status_code=500, detail="API Key not configured on server")

    try:
        # Filter out empty paths
        valid_images = [p for p in request.input_images if p and os.path.exists(p)]
        allowed_aspect_ratios = {"1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"}
        if request.aspect_ratio and request.aspect_ratio not in allowed_aspect_ratios:
            raise HTTPException(status_code=400, detail=f"Invalid aspect_ratio: {request.aspect_ratio}")
        
        request_prefix = os.path.join(GENERATED_DIR, f"org{current_org.id}_gen_{uuid.uuid4().hex}")
        generated_files = await asyncio.to_thread(
            generate_image,
            prompt=request.prompt,
            api_key=API_KEY,
            image_paths=valid_images,
            model_name=request.model_name,
            aspect_ratio=request.aspect_ratio,
            output_prefix=request_prefix
        )
        
        if not generated_files:
            raise HTTPException(status_code=500, detail="Failed to generate images")

        def _sha256_file(p: str) -> str:
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            return h.hexdigest()

        generated_root = os.path.abspath(GENERATED_DIR)
        seen_hashes: set[str] = set()
        unique_paths: list[str] = []
        for p in generated_files:
            if not p:
                continue
            abs_path = os.path.abspath(p)
            if not os.path.exists(abs_path):
                continue
            try:
                digest = _sha256_file(abs_path)
            except Exception:
                unique_paths.append(abs_path)
                continue
            if digest in seen_hashes:
                try:
                    if os.path.commonpath([generated_root, abs_path]) == generated_root:
                        os.remove(abs_path)
                except Exception:
                    pass
                continue
            seen_hashes.add(digest)
            unique_paths.append(abs_path)

        if not unique_paths:
            raise HTTPException(status_code=500, detail="Failed to generate images")

        for abs_path in unique_paths:
            db_img = Image(
                filepath=abs_path,
                prompt=request.prompt,
                user_id=current_user.id,
                organization_id=current_org.id,
            )
            db.add(db_img)
        db.commit()

        return {"images": unique_paths}
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/gallery")
def get_user_gallery(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user), 
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db)
):
    # SaaS: Filter by Org
    q = db.query(Image).filter(
        (Image.organization_id == current_org.id) | 
        ((Image.organization_id == None) & (Image.user_id == current_user.id))
    )

    stats = q.with_entities(
        func.count(Image.id),
        func.max(Image.created_at),
    ).one()
    count_val, max_created = stats
    etag_seed = json.dumps(
        {
            "scope": "gallery",
            "v": 2,
            "org_id": current_org.id,
            "user_id": current_user.id,
            "count": int(count_val or 0),
            "max_created_at": (max_created.isoformat() if max_created else None),
        },
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    etag = f"\"{hashlib.sha1(etag_seed.encode('utf-8')).hexdigest()}\""

    if _if_none_match_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers=_cache_headers(etag))

    images = q.order_by(Image.created_at.desc()).all()
    response.headers.update(_cache_headers(etag))
    def _fn(p: Optional[str]) -> str:
        return os.path.basename(p or "")
    def _abs(p: Optional[str]) -> Optional[str]:
        if p and os.path.exists(p):
            return os.path.abspath(p)
        name = _fn(p)
        if not name:
            return None
        for c in (os.path.join(UPLOAD_DIR, name), os.path.join(GENERATED_DIR, name)):
            if os.path.exists(c):
                return os.path.abspath(c)
        return None
    def _sha256_file(p: str) -> Optional[str]:
        try:
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            return h.hexdigest()
        except Exception:
            return None

    seen = set()
    seen_hashes: set[str] = set()
    out: List[str] = []
    for img in images:
        name = _fn(getattr(img, "filepath", None))
        if not name or name in seen:
            continue
        resolved = _abs(getattr(img, "filepath", None))
        if not resolved:
            continue
        digest = _sha256_file(resolved)
        if digest and digest in seen_hashes:
            continue
        out.append(resolved)
        seen.add(name)
        if digest:
            seen_hashes.add(digest)
    if out:
        return out
    fs: List[tuple[float, str]] = []
    for d in (UPLOAD_DIR, GENERATED_DIR):
        if not os.path.isdir(d):
            continue
        for e in os.scandir(d):
            if not e.is_file():
                continue
            try:
                m = e.stat().st_mtime
            except Exception:
                m = 0.0
            fs.append((m, os.path.abspath(e.path)))
    fs.sort(key=lambda x: x[0], reverse=True)
    seen2 = set()
    seen2_hashes: set[str] = set()
    out2: List[str] = []
    for _, p in fs:
        n = _fn(p)
        if n and n not in seen2:
            digest = _sha256_file(p)
            if digest and digest in seen2_hashes:
                continue
            out2.append(p)
            seen2.add(n)
            if digest:
                seen2_hashes.add(digest)
    return out2

@app.delete("/delete")
def delete_image(
    filename: str,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    if not filename:
        raise HTTPException(status_code=400, detail="Missing filename")
    if ".." in filename or "/" in filename or "\\" in filename or filename.startswith("."):
        raise HTTPException(status_code=400, detail="Invalid filename")

    owned_q = (
        db.query(Image)
        .filter(
            Image.filepath.like(f"%{filename}"),
            (Image.organization_id == current_org.id)
            | ((Image.organization_id == None) & (Image.user_id == current_user.id)),
        )
    )
    rows = owned_q.all()

    allowed_paths = [
        os.path.abspath(os.path.join(UPLOAD_DIR, filename)),
        os.path.abspath(os.path.join(GENERATED_DIR, filename)),
    ]
    file_exists = any(os.path.exists(p) for p in allowed_paths)

    if not rows and not file_exists:
        raise HTTPException(status_code=404, detail="Image not found")

    if not rows:
        legacy_ok = (
            filename.startswith(f"org_{current_org.id}_")
            or filename.startswith(f"org{current_org.id}_gen")
            or filename.startswith(f"user_{current_user.id}_")
            or filename.startswith(f"u{current_user.id}_")
            or filename.startswith("generated_img_")
        )
        if not legacy_ok:
            raise HTTPException(status_code=403, detail="Not authorized to delete this image")

    deleted_files = 0
    for p in allowed_paths:
        if os.path.exists(p):
            try:
                os.remove(p)
                deleted_files += 1
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"Failed to delete file: {e}")

    deleted_records = 0
    for r in rows:
        db.delete(r)
        deleted_records += 1
    if deleted_records:
        db.commit()

    return {"status": "deleted", "deleted_files": deleted_files, "deleted_records": deleted_records}

@app.get("/image/{filename}")
async def get_image(
    filename: str, 
    token: Optional[str] = None, # Query param
    authorization: Optional[str] = Header(None), # Header
    x_org_id: Optional[str] = Header(None, alias="X-Org-ID"),
    db: Session = Depends(get_db)
):
    # Authenticate using hybrid method
    current_user = await get_current_user_from_query_or_header(token, authorization, db)
    current_org = _resolve_current_org_for_user(db, current_user, x_org_id)
    
    # Security check: prevent directory traversal
    if ".." in filename or filename.startswith("/") or filename.startswith("\\"):
         raise HTTPException(status_code=400, detail="Invalid filename")
    
    # 1. Ownership Check (Strict)
    # Check if this filename is associated with the current user in DB
    # We need to search by filename ending because filepath is absolute
    # This is slightly inefficient but safer. Ideally we store relative path or filename in DB.
    # For now, since we modified upload/generate to return absolute paths, we check if filepath ends with filename
    
    user_image = (
        db.query(Image)
        .filter(
            Image.filepath.like(f"%{filename}"),
            (Image.organization_id == current_org.id)
            | ((Image.organization_id == None) & (Image.user_id == current_user.id)),
        )
        .first()
    )

    # 2. Legacy/Fallback Check (Weak)
    # If not found in DB (old files), check prefix
    is_owner = False
    if user_image:
        is_owner = True
    else:
        if filename.startswith(f"org_{current_org.id}_") or filename.startswith(f"org{current_org.id}_gen"):
            is_owner = True
        # Fallback for old files: check if filename starts with "user_{id}_" or "u{id}_"
        # This is less secure but needed for backward compatibility if we didn't migrate DB
        if filename.startswith(f"user_{current_user.id}_") or filename.startswith(f"u{current_user.id}_"):
            is_owner = True
        elif filename.startswith("generated_img_"):
            is_owner = True
    
    if not is_owner:
        raise HTTPException(status_code=403, detail="Access denied: You do not own this image")

    # Check in allowed dirs
    possible_paths = [
        os.path.join(UPLOAD_DIR, filename),
        os.path.join(GENERATED_DIR, filename)
    ]
    
    final_path = None
    for p in possible_paths:
        if os.path.exists(p):
            final_path = p
            break
            
    if not final_path:
        raise HTTPException(status_code=404, detail="Image not found")
        
    return FileResponse(final_path)

# --- Social Auth Routes ---

@app.get("/auth/linkedin/url")
def linkedin_auth_url():
    client_id = os.getenv("LINKEDIN_CLIENT_ID")
    if not client_id:
        # Return 400 so frontend can handle it gracefully as a configuration error
        raise HTTPException(status_code=400, detail="LinkedIn Client ID not configured in .env")
    redirect_uri = _get_redirect_uri("linkedin")
    # 重新加入 w_member_social 权限
    scope = "w_member_social openid profile email"
    state = os.urandom(16).hex()
    
    # 打印调试信息，方便你对比 LinkedIn 后台配置
    print(f"\n[DEBUG] LinkedIn Auth Request:")
    print(f" - Client ID: {client_id}")
    print(f" - Redirect URI: {redirect_uri}")
    print(f" - Scope: {scope}")
    
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "scope": scope,
    }
    from urllib.parse import urlencode, quote
    # 使用 quote 确保空格被转义为 %20 而不是 +
    query_string = urlencode(params, quote_via=quote)
    url = f"https://www.linkedin.com/oauth/v2/authorization?{query_string}"
    
    print(f" - Full Auth URL: {url}\n")
    return {"url": url}

@app.post("/auth/linkedin/callback")
async def linkedin_callback(code: str = Form(...), current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    client_id = os.getenv("LINKEDIN_CLIENT_ID")
    client_secret = os.getenv("LINKEDIN_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise HTTPException(status_code=500, detail="Missing LINKEDIN_CLIENT_ID or LINKEDIN_CLIENT_SECRET")
    redirect_uri = _get_redirect_uri("linkedin")
    
    # 1. Exchange code for token
    token_url = "https://www.linkedin.com/oauth/v2/accessToken"
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "client_secret": client_secret
    }
    
    async with httpx.AsyncClient() as client:
        resp = await client.post(token_url, data=data)
        if resp.status_code != 200:
             raise HTTPException(status_code=400, detail=f"LinkedIn token failed: {resp.text}")
        token_data = resp.json()
        
        access_token = token_data.get("access_token")
        expires_in = token_data.get("expires_in")
        expires_at = datetime.utcnow() + timedelta(seconds=expires_in)

        # 2. 获取用户信息以填充 account_name
        user_info_url = "https://api.linkedin.com/v2/userinfo"
        headers = {"Authorization": f"Bearer {access_token}"}
        user_resp = await client.get(user_info_url, headers=headers)
        account_name = "LinkedIn User"
        if user_resp.status_code == 200:
            user_info = user_resp.json()
            account_name = user_info.get("name") or f"{user_info.get('given_name', '')} {user_info.get('family_name', '')}".strip()
    
    # 3. Save to DB
    conn = db.query(SocialConnection).filter(SocialConnection.user_id == current_user.id, SocialConnection.platform == "linkedin").first()
    if not conn:
        conn = SocialConnection(user_id=current_user.id, platform="linkedin")
        db.add(conn)
    
    conn.access_token = encrypt_secret(access_token)
    conn.expires_at = expires_at
    conn.account_name = account_name
    db.commit()
    
    return {"status": "connected", "account_name": account_name}

@app.get("/auth/instagram/url")
def instagram_auth_url():
    # Using Facebook Login for Instagram Graph API
    client_id = os.getenv("INSTAGRAM_CLIENT_ID") # Facebook App ID
    if not client_id:
        raise HTTPException(status_code=500, detail="Missing INSTAGRAM_CLIENT_ID")
    redirect_uri = _get_redirect_uri("instagram")
    scope = "instagram_basic,instagram_content_publish,pages_show_list,pages_read_engagement"
    state = "random_state_string"
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "scope": scope,
    }
    url = f"https://www.facebook.com/v18.0/dialog/oauth?{urlencode(params)}"
    return {"url": url}

@app.post("/auth/instagram/callback")
async def instagram_callback(code: str = Form(...), current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    client_id = os.getenv("INSTAGRAM_CLIENT_ID")
    client_secret = os.getenv("INSTAGRAM_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise HTTPException(status_code=500, detail="Missing INSTAGRAM_CLIENT_ID or INSTAGRAM_CLIENT_SECRET")
    redirect_uri = _get_redirect_uri("instagram")
    
    # Exchange code for token
    token_url = "https://graph.facebook.com/v18.0/oauth/access_token"
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "client_secret": client_secret,
        "code": code
    }
    
    async with httpx.AsyncClient() as client:
        resp = await client.get(token_url, params=params)
        if resp.status_code != 200:
             raise HTTPException(status_code=400, detail=f"Instagram token failed: {resp.text}")
        token_data = resp.json()
        
    access_token = token_data.get("access_token")
    
    # Save to DB
    conn = db.query(SocialConnection).filter(SocialConnection.user_id == current_user.id, SocialConnection.platform == "instagram").first()
    if not conn:
        conn = SocialConnection(user_id=current_user.id, platform="instagram")
        db.add(conn)
    
    conn.access_token = encrypt_secret(access_token)
    conn.account_name = "Instagram Account" # Ideally fetch profile
    db.commit()
    
    return {"status": "connected"}

@app.post("/auth/notion/save")
async def save_notion_key(api_key: str = Form(...), page_id: str = Form(...), current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Verify key validity by retrieving bot user info
    async with httpx.AsyncClient() as client:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Notion-Version": "2022-06-28"
        }
        resp = await client.get("https://api.notion.com/v1/users/me", headers=headers)
        if resp.status_code != 200:
             raise HTTPException(status_code=400, detail="Invalid Notion API Key")
        
        bot_info = resp.json()
        bot_name = bot_info.get("name", "Notion Bot")

    conn = db.query(SocialConnection).filter(SocialConnection.user_id == current_user.id, SocialConnection.platform == "notion").first()
    if not conn:
        conn = SocialConnection(user_id=current_user.id, platform="notion")
        db.add(conn)
    
    conn.access_token = encrypt_secret(api_key)
    conn.account_id = page_id # Using account_id to store the target page/database ID
    conn.account_name = bot_name
    db.commit()
    
    return {"status": "connected", "account_name": bot_name}

@app.post("/auth/notion/disconnect")
async def disconnect_notion(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conn = db.query(SocialConnection).filter(SocialConnection.user_id == current_user.id, SocialConnection.platform == "notion").first()
    if conn:
        db.delete(conn)
        db.commit()
    return {"status": "disconnected"}

@app.get("/api/social/connections")
def get_social_connections(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conns = db.query(SocialConnection).filter(SocialConnection.user_id == current_user.id).all()
    return [{"platform": c.platform, "connected": True, "account_name": c.account_name} for c in conns]

# --- Workflow Routes ---

class WorkflowStartRequest(BaseModel):
    thread_id: str
    product_name: str
    main_keyword: str
    target_url: Optional[str] = None
    country: str
    language: str
    priority: str = "普通"
    user_revision_prompt: Optional[str] = None
    model_provider: Optional[str] = "deepseek"
    app_type: Optional[str] = "seo_blog"
    brand_profile_id: Optional[int] = None
    brand_profile: Optional[Dict[str, Any]] = None
    auto_brand_profile: bool = False
    # LinkedIn
    linkedin_competitors: Optional[List[str]] = None
    target_audience_persona: Optional[str] = None
    # Auto Image
    auto_generate_images: bool = False
    reduce_ai_rate: bool = True

class WorkflowResumeRequest(BaseModel):
    thread_id: str
    final_article: str

class WorkflowStopRequest(BaseModel):
    thread_id: str

async def get_assistant_id_by_graph(graph_id: str) -> str:
    """Helper to find the assistant_id for a given graph_id."""
    try:
        assistants = await lg_client.assistants.search(limit=20)
        for a in assistants:
            if a.get('graph_id') == graph_id:
                return a['assistant_id']
        # Fallback to first one if any
        if assistants:
            return assistants[0]['assistant_id']
    except Exception as e:
        print(f"Warning: Failed to search assistants: {e}")
    return graph_id # Fallback to the ID itself

@app.post("/workflow/start")
async def start_workflow(
    req: WorkflowStartRequest, 
    current_user: User = Depends(get_current_user), 
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db)
):
    # Verify thread exists and belongs to user OR org
    db_thread = db.query(Thread).filter(Thread.thread_id == req.thread_id).first()
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")
        
    # Permission Check
    is_owner = False
    if db_thread.organization_id == current_org.id:
        is_owner = True
    elif db_thread.organization_id is None and db_thread.user_id == current_user.id:
        is_owner = True
        
    if not is_owner:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    # Update status
    db_thread.status = "running"
    db.commit()
    
    # Prepare social tokens
    social_tokens = {}
    connections = db.query(SocialConnection).filter(SocialConnection.user_id == current_user.id).all()
    for conn in connections:
        access_token = get_social_token(db, conn, "access_token")
        if conn.platform == "notion":
            # Special handling for Notion: pack token + page_id
            social_tokens[conn.platform] = f"{access_token}:::{conn.account_id}"
        else:
            social_tokens[conn.platform] = access_token

    resolved_brand_profile = None
    if req.brand_profile_id is not None:
        bp = db.query(BrandProfile).filter(BrandProfile.id == req.brand_profile_id).first()
        if not bp:
            raise HTTPException(status_code=404, detail="Brand profile not found")
        is_owner = bp.organization_id == current_org.id or (bp.organization_id is None and bp.user_id == current_user.id)
        if not is_owner:
            raise HTTPException(status_code=403, detail="Not authorized")
        try:
            resolved_brand_profile = json.loads(bp.profile_json) if bp.profile_json else {}
        except Exception:
            resolved_brand_profile = {}
    elif req.brand_profile is not None:
        resolved_brand_profile = req.brand_profile

    input_state = {
        "schema_version": 1, # P1-2: Schema Version
        "product_name": req.product_name,
        "main_keyword": req.main_keyword,
        "target_url": req.target_url,
        "country": req.country,
        "language": req.language,
        "priority": req.priority,
        "user_revision_prompt": req.user_revision_prompt,
        "model_provider": req.model_provider,
        "app_type": req.app_type,
        "brand_profile": resolved_brand_profile,
        "auto_brand_profile": req.auto_brand_profile,
        "linkedin_competitors": req.linkedin_competitors,
        "target_audience_persona": req.target_audience_persona,
        "auto_generate_images": req.auto_generate_images,
        "reduce_ai_rate": req.reduce_ai_rate,
        # "social_tokens": social_tokens # REMOVED
    }
    
    # --- LangGraph SDK Integration ---
    assistant_id = await get_assistant_id_by_graph("seo_workflow")

    # Create a run
    try:
        await lg_client.threads.get(thread_id=req.thread_id)
    except Exception:
        try:
            await lg_client.threads.create(thread_id=req.thread_id, if_exists="do_nothing")
        except Exception as create_exc:
            print(f"Warning: Failed to create thread {req.thread_id}: {create_exc}")

    run = await lg_client.runs.create(
        thread_id=req.thread_id,
        assistant_id=assistant_id,
        input=input_state,
        multitask_strategy="reject"
    )

    db_thread.run_id = run.get("run_id") or run.get("id")
    db_thread.run_status = run.get("status")
    db_thread.last_values_json = None
    db_thread.last_next_json = None
    db_thread.last_interrupt_json = None
    db_thread.last_state_updated_at = datetime.utcnow()
    db.commit()
    
    return {"status": "started", "run_id": (run.get("run_id") or run.get("id")), "thread_id": req.thread_id}

def _json_dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)

def _json_loads(value: Optional[str], default):
    if not value:
        return default
    try:
        return json.loads(value)
    except Exception:
        return default

def _extract_interrupt_value(tasks):
    if not tasks:
        return None
    for task in tasks:
        interrupts = task.get("interrupts")
        if interrupts:
            return interrupts[0].get("value")
    return None

def _normalize_runs(runs):
    if isinstance(runs, dict) and "runs" in runs:
        runs = runs["runs"]
    if isinstance(runs, list):
        return runs
    return []

def _pick_latest_run(runs_list):
    if not runs_list:
        return None
    return runs_list[0]

def _derive_status(db_status: str, run_status: Optional[str], interrupt_value) -> str:
    if interrupt_value is not None:
        return "interrupted"

    if run_status:
        s = str(run_status).lower()
        if s in {"succeeded", "success", "completed", "complete", "finished", "done"}:
            return "completed"
        if s in {"cancelled", "canceled"}:
            return "stopped"
        if s in {"failed", "error"}:
            return "error"
        if s in {"running", "pending"}:
            return "running"

    return db_status

async def _compute_workflow_state_snapshot(thread_id: str, current_user: "User", current_org: "Organization", db: Session) -> dict:
    try:
        db_thread = db.query(Thread).filter(Thread.thread_id == thread_id).first()
        if not db_thread:
            return {"values": {}, "next": [], "interrupt": None, "status": "not_found"}

        is_owner = False
        if db_thread.organization_id == current_org.id:
            is_owner = True
        elif db_thread.organization_id is None and db_thread.user_id == current_user.id:
            is_owner = True

        if not is_owner:
            raise HTTPException(status_code=403, detail="Not authorized")

        terminal = db_thread.status in {"completed", "error", "stopped"}
        if terminal:
            return {
                "values": _json_loads(db_thread.last_values_json, {}),
                "next": _json_loads(db_thread.last_next_json, []),
                "interrupt": _json_loads(db_thread.last_interrupt_json, None),
                "status": db_thread.status,
                "run_id": db_thread.run_id,
                "run_status": db_thread.run_status,
            }

        if db_thread.status == "active" and not db_thread.run_id:
            return {
                "values": _json_loads(db_thread.last_values_json, {}),
                "next": _json_loads(db_thread.last_next_json, []),
                "interrupt": _json_loads(db_thread.last_interrupt_json, None),
                "status": "active",
                "run_id": db_thread.run_id,
                "run_status": db_thread.run_status,
            }

        state = await lg_client.threads.get_state(thread_id)

        next_steps = state.get("next", [])
        values = state.get("values", {})
        tasks = state.get("tasks", [])
        interrupt_value = _extract_interrupt_value(tasks)

        latest_run = None
        try:
            runs = _normalize_runs(await lg_client.runs.list(thread_id=thread_id))
            latest_run = _pick_latest_run(runs)
        except Exception:
            latest_run = None

        if latest_run:
            db_thread.run_id = latest_run.get("run_id") or latest_run.get("id") or db_thread.run_id
            db_thread.run_status = latest_run.get("status") or db_thread.run_status

        derived_status = _derive_status(db_thread.status, db_thread.run_status, interrupt_value)
        if derived_status == "completed" and len(next_steps) > 0:
            derived_status = "running"

        db_thread.last_values_json = _json_dumps(values)
        db_thread.last_next_json = _json_dumps(next_steps)
        db_thread.last_interrupt_json = _json_dumps(interrupt_value)
        db_thread.last_state_updated_at = datetime.utcnow()
        db_thread.status = derived_status
        db.commit()

        return {
            "values": values,
            "next": next_steps,
            "interrupt": interrupt_value,
            "status": derived_status,
            "run_id": db_thread.run_id,
            "run_status": db_thread.run_status,
        }
    except Exception as e:
        error_msg = str(e)
        if "404" in error_msg:
            return {"values": {}, "next": [], "interrupt": None, "status": "not_found"}
        return {"values": {}, "next": [], "interrupt": None, "error": error_msg}

@app.get("/workflow/state/{thread_id}")
async def get_workflow_state(
    thread_id: str,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    return await _compute_workflow_state_snapshot(thread_id=thread_id, current_user=current_user, current_org=current_org, db=db)

@app.get("/workflow/stream/{thread_id}")
async def stream_workflow_state(
    thread_id: str,
    request: Request,
    token: Optional[str] = None,
    org_id: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    current_user = await get_current_user_from_query_or_header(token, authorization, db)
    current_org = _resolve_current_org_for_user(db, current_user, org_id)

    async def event_gen():
        last_digest = None
        last_sent_at = 0.0
        yield "retry: 2000\n\n"
        while True:
            if await request.is_disconnected():
                break

            snapshot = await _compute_workflow_state_snapshot(thread_id=thread_id, current_user=current_user, current_org=current_org, db=db)
            payload = {"type": "state", "thread_id": thread_id, "ts": datetime.utcnow().isoformat(), "data": snapshot}
            digest = hashlib.sha1(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()

            now = asyncio.get_event_loop().time()
            should_send = digest != last_digest
            should_ping = (now - last_sent_at) >= 15.0

            if should_send:
                last_digest = digest
                last_sent_at = now
                yield f"event: state\ndata: {json.dumps(payload)}\n\n"
            elif should_ping:
                last_sent_at = now
                yield f"event: ping\ndata: {json.dumps({'type': 'ping', 'ts': payload['ts']})}\n\n"

            status_val = snapshot.get("status")
            if status_val in {"completed", "error", "stopped", "not_found"}:
                break

            await asyncio.sleep(1.0)

    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(event_gen(), media_type="text/event-stream", headers=headers)

@app.post("/workflow/resume")
async def resume_workflow(
    req: WorkflowResumeRequest,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    db_thread = db.query(Thread).filter(Thread.thread_id == req.thread_id).first()
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")

    is_owner = False
    if db_thread.organization_id == current_org.id:
        is_owner = True
    elif db_thread.organization_id is None and db_thread.user_id == current_user.id:
        is_owner = True

    if not is_owner:
        raise HTTPException(status_code=403, detail="Not authorized")

    # Dynamic assistant_id
    assistant_id = await get_assistant_id_by_graph("seo_workflow")

    # LangGraph Resume Logic
    resume_input = {"final_article": req.final_article}
    
    try:
        run = await lg_client.runs.create(
            thread_id=req.thread_id,
            assistant_id=assistant_id,
            command={"resume": resume_input}
        )
        
        # Wait for run to complete (for P0-1 synchronous publish)
        # In a real SaaS, this should be a background worker or callback.
        # But for now, we poll for a few seconds since n11 is fast.
        for _ in range(10): # Max 10 seconds wait
            await asyncio.sleep(1)
            run_status = await lg_client.runs.get(thread_id=req.thread_id, run_id=run['run_id'])
            if run_status['status'] in ['success', 'error', 'cancelled']:
                run = run_status
                break
        
        db_thread.status = "running"
        db_thread.run_id = run.get("run_id") or run.get("id")
        db_thread.run_status = run.get("status")
        db_thread.last_state_updated_at = datetime.utcnow()
        
        # P0-1: Check for publish request and execute
        if run.get("status") == "success":
             state = await lg_client.threads.get_state(req.thread_id)
             values = state.get("values", {})
             publish_info = values.get("publish_info")
             if publish_info and publish_info.get("action") == "publish":
                 await _execute_publish(db, current_user, publish_info)
                 
        db.commit()
        return {"status": "resumed", "run_status": run.get("status")}
    except Exception as e:
        print(f"Error resuming workflow: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to resume workflow: {str(e)}")

async def _execute_publish(db: Session, user: User, publish_info: dict):
    platforms = publish_info.get("platforms", [])
    content = publish_info.get("content", {})
    text_content = content.get("text", "")
    image_path = content.get("image_path")
    title = content.get("title", "")
    
    # Fetch tokens securely from DB
    connections = db.query(SocialConnection).filter(SocialConnection.user_id == user.id).all()
    tokens = {c.platform: c for c in connections}
    
    for platform in platforms:
        try:
            if platform == "linkedin" and "linkedin" in tokens:
                await publish_to_linkedin(
                    access_token=get_social_token(db, tokens["linkedin"], "access_token"),
                    text=text_content[:3000],
                    image_path=image_path
                )
            elif platform == "instagram" and "instagram" in tokens:
                if image_path and image_path.startswith("http"):
                    await publish_to_instagram(
                        access_token=get_social_token(db, tokens["instagram"], "access_token"),
                        text=text_content[:2200],
                        image_url=image_path
                    )
            elif platform == "notion" and "notion" in tokens:
                conn = tokens["notion"]
                await publish_to_notion(
                    access_token=get_social_token(db, conn, "access_token"),
                    parent_id=conn.account_id, # Stored in account_id for notion
                    title=title,
                    content=text_content,
                    image_path=image_path
                )
        except Exception as e:
            print(f"Publish failed for {platform}: {e}")

@app.post("/workflow/stop")
async def stop_workflow(
    req: WorkflowStopRequest, 
    current_user: User = Depends(get_current_user), 
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db)
):
    # Verify thread exists and belongs to user
    db_thread = db.query(Thread).filter(Thread.thread_id == req.thread_id).first()
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")
        
    # Permission Check
    is_owner = False
    if db_thread.organization_id == current_org.id:
        is_owner = True
    elif db_thread.organization_id is None and db_thread.user_id == current_user.id:
        is_owner = True
        
    if not is_owner:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    try:
        runs = _normalize_runs(await lg_client.runs.list(thread_id=req.thread_id))
        active_runs = [r for r in runs if r.get("status") in ["running", "pending"]]
        
        # 2. Cancel each active run
        for run in active_runs:
            run_id = run.get("run_id") or run.get("id")
            if run_id:
                await lg_client.runs.cancel(thread_id=req.thread_id, run_id=run_id)
        
        # 3. Update DB status
        db_thread.status = "stopped"
        db_thread.run_status = "cancelled"
        db.commit()
        
        return {"status": "stopped", "cancelled_runs": len(active_runs)}
    except Exception as e:
        print(f"Error stopping workflow: {e}")
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    # Use 127.0.0.1 for better Windows compatibility in browsers
    print("Server starting... Open http://localhost:8001 in your browser to verify.")
    uvicorn.run(app, host="127.0.0.1", port=8001)
