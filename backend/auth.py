import hashlib
import uuid
import time
import threading
from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.config import ACCESS_TOKEN_EXPIRE_MINUTES, ALGORITHM, REFRESH_TOKEN_EXPIRE_DAYS, SECRET_KEY
from backend.db.models import Organization, OrganizationMember, RefreshSession, User
from backend.db.session import get_db

router = APIRouter()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

AUTH_COOKIE_ACCESS = "sw_access_token"

class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.monotonic()
        cutoff = now - float(window_seconds)
        with self._lock:
            q = self._events[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

rate_limiter = InMemoryRateLimiter()

def get_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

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

def _hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

def _create_refresh_session(db: Session, user: User, refresh_token: str, request: Request) -> RefreshSession:
    session = RefreshSession(
        id=str(uuid.uuid4()),
        user_id=user.id,
        token_hash=_hash_refresh_token(refresh_token),
        created_at=datetime.utcnow(),
        last_used_at=datetime.utcnow(),
        user_agent=request.headers.get("user-agent"),
        ip_address=get_client_ip(request),
    )
    db.add(session)
    return session

async def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None or payload.get("type") != "access":
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise credentials_exception
    return user

def is_secure_request(request: Request) -> bool:
    xf_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if xf_proto:
        return xf_proto == "https"
    return (request.url.scheme or "").lower() == "https"

def set_access_cookie(response: Response, request: Request, access_token: str) -> None:
    response.set_cookie(
        key=AUTH_COOKIE_ACCESS,
        value=access_token,
        max_age=int(ACCESS_TOKEN_EXPIRE_MINUTES * 60),
        httponly=True,
        secure=is_secure_request(request),
        samesite="lax",
        path="/",
    )

def clear_access_cookie(response: Response) -> None:
    response.delete_cookie(key=AUTH_COOKIE_ACCESS, path="/")

async def get_current_user_from_cookie_or_header(
    request: Request,
    authorization: Optional[str] = None,
    db: Session = Depends(get_db),
):
    auth_token = None
    if authorization:
        scheme, _, param = authorization.partition(" ")
        if scheme.lower() == "bearer":
            auth_token = param

    if not auth_token:
        auth_token = request.cookies.get(AUTH_COOKIE_ACCESS)

    if not auth_token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    return await get_current_user(token=auth_token, db=db)

class UserCreate(BaseModel):
    username: str
    password: str

class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str

class RefreshTokenRequest(BaseModel):
    refresh_token: str

class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = None

@router.post("/auth/register")
def register(user: UserCreate, request: Request, db: Session = Depends(get_db)):
    ip = get_client_ip(request)
    if not rate_limiter.allow(f"register:ip:{ip}", limit=10, window_seconds=60):
        raise HTTPException(status_code=429, detail="Too many requests")
    db_user = db.query(User).filter(User.username == user.username).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Username already registered")

    hashed_password = get_password_hash(user.password)
    db_user = User(username=user.username, hashed_password=hashed_password)
    db.add(db_user)
    db.commit()
    db.refresh(db_user)

    org = Organization(name=f"{user.username}'s Workspace")
    db.add(org)
    db.commit()
    db.refresh(org)

    membership = OrganizationMember(user_id=db_user.id, organization_id=org.id, role="owner")
    db.add(membership)
    db.commit()

    return {"username": db_user.username, "org_id": org.id}

@router.post("/token", response_model=Token)
async def login_for_access_token(
    request: Request,
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    ip = get_client_ip(request)
    if not rate_limiter.allow(f"login:ip:{ip}", limit=20, window_seconds=60):
        raise HTTPException(status_code=429, detail="Too many requests")
    if form_data.username and not rate_limiter.allow(f"login:user:{form_data.username}", limit=10, window_seconds=60):
        raise HTTPException(status_code=429, detail="Too many requests")

    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(data={"sub": user.username})
    refresh_token = create_refresh_token(data={"sub": user.username})
    _create_refresh_session(db, user, refresh_token, request)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to create refresh session")
    set_access_cookie(response, request, access_token)
    return {"access_token": access_token, "refresh_token": refresh_token, "token_type": "bearer"}

@router.post("/auth/refresh", response_model=Token)
async def refresh_token(payload_req: RefreshTokenRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(payload_req.refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        token_type: str = payload.get("type")
        if username is None or token_type != "refresh":
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise credentials_exception

    token_hash = _hash_refresh_token(payload_req.refresh_token)
    session = (
        db.query(RefreshSession)
        .filter(
            RefreshSession.user_id == user.id,
            RefreshSession.token_hash == token_hash,
            RefreshSession.revoked_at.is_(None),
        )
        .first()
    )
    if not session:
        raise credentials_exception

    access_token = create_access_token(data={"sub": user.username})
    new_refresh_token = create_refresh_token(data={"sub": user.username})
    session.token_hash = _hash_refresh_token(new_refresh_token)
    session.last_used_at = datetime.utcnow()
    db.add(session)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to update refresh session")
    set_access_cookie(response, request, access_token)
    return {"access_token": access_token, "refresh_token": new_refresh_token, "token_type": "bearer"}

@router.post("/auth/logout")
async def logout(
    request: Request,
    response: Response,
    authorization: Optional[str] = Header(None),
    payload: Optional[LogoutRequest] = Body(None),
    db: Session = Depends(get_db),
):
    try:
        user = await get_current_user_from_cookie_or_header(request=request, authorization=authorization, db=db)
        if payload and payload.refresh_token:
            token_hash = _hash_refresh_token(payload.refresh_token)
            session = (
                db.query(RefreshSession)
                .filter(
                    RefreshSession.user_id == user.id,
                    RefreshSession.token_hash == token_hash,
                    RefreshSession.revoked_at.is_(None),
                )
                .first()
            )
            if session:
                session.revoked_at = datetime.utcnow()
                session.last_used_at = datetime.utcnow()
                db.add(session)
                db.commit()
        else:
            (
                db.query(RefreshSession)
                .filter(RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None))
                .update({"revoked_at": datetime.utcnow()})
            )
            db.commit()
    except Exception:
        pass
    clear_access_cookie(response)
    return {"status": "ok"}

@router.get("/users/me")
async def read_users_me(current_user: User = Depends(get_current_user)):
    return {"username": current_user.username, "id": current_user.id}
