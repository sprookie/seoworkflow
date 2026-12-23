import base64
import hashlib
import os
from datetime import datetime, timedelta
from typing import Optional

try:
    from cryptography.fernet import Fernet, InvalidToken, MultiFernet
except Exception:
    Fernet = None
    MultiFernet = None
    InvalidToken = Exception
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy.orm import Session

from backend.auth import get_client_ip, get_current_user, rate_limiter
from backend.config import SECRET_KEY, TOKEN_ENCRYPTION_KEY
from backend.db.models import SocialConnection, User
from backend.db.session import get_db

router = APIRouter()


def _legacy_derived_key() -> bytes:
    """旧版由 SECRET_KEY 派生的 Fernet 密钥，仅用于解密历史数据并自动迁移。"""
    return base64.urlsafe_b64encode(hashlib.sha256(SECRET_KEY.encode("utf-8")).digest())


def _build_fernet():
    if not Fernet or not MultiFernet:
        return None
    raw_keys = os.getenv("TOKEN_ENCRYPTION_KEYS") or TOKEN_ENCRYPTION_KEY or ""
    keys = [k.strip() for k in raw_keys.split(",") if k.strip()]
    if not keys:
        if os.getenv("ALLOW_INSECURE_DEV_SECRET", "").lower() in {"1", "true", "yes"}:
            return Fernet(_legacy_derived_key())
        raise RuntimeError("TOKEN_ENCRYPTION_KEY is not configured")
    try:
        primary = Fernet(keys[0].encode("utf-8"))
        decryptors = [primary] + [Fernet(k.encode("utf-8")) for k in keys[1:]] + [Fernet(_legacy_derived_key())]
        return MultiFernet(decryptors) if len(decryptors) > 1 else primary
    except ValueError as e:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY must be valid urlsafe base64 Fernet keys") from e


# 延迟构建，避免 import 阶段因未配置密钥直接崩溃；真正加解密时才强校验
_fernet = None


def _get_fernet():
    global _fernet
    if _fernet is None:
        _fernet = _build_fernet()
    return _fernet


def encrypt_secret(value: Optional[str]) -> Optional[str]:
    if not value:
        return value
    fernet = _get_fernet()
    if not fernet:
        raise RuntimeError("Encryption unavailable")
    if value.startswith("enc:"):
        return value
    token = fernet.encrypt(value.encode("utf-8"))
    return "enc:" + token.decode("utf-8")


def decrypt_secret(value: Optional[str]) -> Optional[str]:
    if not value:
        return value
    fernet = _get_fernet()
    if not fernet:
        raise RuntimeError("Decryption unavailable")
    if not value.startswith("enc:"):
        return value
    token_str = value[4:]
    try:
        decrypted = fernet.decrypt(token_str.encode("utf-8"))
        return decrypted.decode("utf-8")
    except InvalidToken as e:
        raise RuntimeError("Failed to decrypt secret") from e


def get_social_token(db: Session, conn: SocialConnection, field: str) -> Optional[str]:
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


def _get_redirect_uri(platform: str) -> str:
    platform = platform.lower()
    if platform == "linkedin":
        return os.getenv("LINKEDIN_REDIRECT_URI", "http://127.0.0.1:5173/settings/callback/linkedin")
    raise ValueError(f"Unknown platform: {platform}")


def linkedin_api_headers(access_token: str) -> dict:
    return {
        "Authorization": f"Bearer {access_token}",
        "Linkedin-Version": os.getenv("LINKEDIN_API_VERSION", "202603"),
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json",
    }


async def linkedin_get_admin_organizations(access_token: str) -> list[dict]:
    try:
        import httpx
    except Exception as exc:
        raise RuntimeError("HTTP client not available") from exc

    url = "https://api.linkedin.com/rest/organizationAcls?q=roleAssignee"
    headers = linkedin_api_headers(access_token)
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(url, headers=headers)
        if resp.status_code != 200:
            raise RuntimeError(f"LinkedIn org ACL lookup failed: {resp.status_code} {resp.text}")
        data = resp.json()
    elements = data.get("elements") or []
    organizations: list[dict] = []
    for item in elements:
        org_urn = item.get("organization") or item.get("organizationalTarget") or item.get("target")
        role = item.get("role") or item.get("roleAssignee")
        state = item.get("state") or item.get("roleState")
        if org_urn:
            organizations.append({"organization": org_urn, "role": role, "state": state})
    return organizations


@router.get("/auth/linkedin/url")
def linkedin_auth_url(request: Request):
    ip = get_client_ip(request)
    if not rate_limiter.allow(f"linkedin_url:ip:{ip}", limit=60, window_seconds=60):
        raise HTTPException(status_code=429, detail="Too many requests")

    client_id = os.getenv("LINKEDIN_CLIENT_ID")
    if not client_id:
        raise HTTPException(status_code=400, detail="LinkedIn Client ID not configured in .env")

    redirect_uri = _get_redirect_uri("linkedin")
    scope = "openid profile email w_member_social w_organization_social r_organization_social rw_organization_admin"
    state = os.urandom(16).hex()

    print("\n[DEBUG] LinkedIn Auth Request:")
    print(f" - Client ID: {client_id}")
    print(f" - Redirect URI: {redirect_uri}")
    print(f" - Scope: {scope}")

    from urllib.parse import quote, urlencode

    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "scope": scope,
    }
    query_string = urlencode(params, quote_via=quote)
    url = f"https://www.linkedin.com/oauth/v2/authorization?{query_string}"
    print(f" - Full Auth URL: {url}\n")
    return {"url": url}


@router.post("/auth/linkedin/callback")
async def linkedin_callback(
    request: Request,
    code: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = get_client_ip(request)
    if not rate_limiter.allow(f"linkedin_callback:ip:{ip}", limit=20, window_seconds=60):
        raise HTTPException(status_code=429, detail="Too many requests")

    client_id = os.getenv("LINKEDIN_CLIENT_ID")
    client_secret = os.getenv("LINKEDIN_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise HTTPException(status_code=500, detail="Missing LINKEDIN_CLIENT_ID or LINKEDIN_CLIENT_SECRET")

    redirect_uri = _get_redirect_uri("linkedin")

    token_url = "https://www.linkedin.com/oauth/v2/accessToken"
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "client_secret": client_secret,
    }

    try:
        import httpx
    except Exception:
        raise HTTPException(status_code=500, detail="HTTP client not available")

    async with httpx.AsyncClient() as client:
        resp = await client.post(token_url, data=data)
        if resp.status_code != 200:
            raise HTTPException(status_code=400, detail=f"LinkedIn token failed: {resp.text}")
        token_data = resp.json()

        access_token = token_data.get("access_token")
        expires_in = token_data.get("expires_in")
        expires_at = datetime.utcnow() + timedelta(seconds=expires_in)

        user_info_url = "https://api.linkedin.com/v2/userinfo"
        headers = {"Authorization": f"Bearer {access_token}"}
        user_resp = await client.get(user_info_url, headers=headers)
        account_name = "LinkedIn User"
        if user_resp.status_code == 200:
            user_info = user_resp.json()
            account_name = user_info.get("name") or f"{user_info.get('given_name', '')} {user_info.get('family_name', '')}".strip()

        organization_urn = None
        try:
            organizations = await linkedin_get_admin_organizations(access_token)
            approved_admin_orgs = [
                item for item in organizations
                if str(item.get("role") or "").upper() == "ADMINISTRATOR"
                and str(item.get("state") or "").upper() == "APPROVED"
            ]
            if approved_admin_orgs:
                organization_urn = approved_admin_orgs[0].get("organization")
        except Exception as exc:
            print(f"[WARN] Failed to resolve LinkedIn admin organizations during callback: {exc}")

    conn = (
        db.query(SocialConnection)
        .filter(
            SocialConnection.user_id == current_user.id,
            SocialConnection.platform == "linkedin",
        )
        .first()
    )
    if not conn:
        conn = SocialConnection(user_id=current_user.id, platform="linkedin")
        db.add(conn)

    conn.access_token = encrypt_secret(access_token)
    conn.expires_at = expires_at
    conn.account_name = account_name
    if organization_urn:
        conn.account_id = organization_urn
    db.commit()

    return {"status": "connected", "account_name": account_name, "organization_urn": organization_urn}


@router.post("/auth/linkedin/disconnect")
async def disconnect_linkedin(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conn = (
        db.query(SocialConnection)
        .filter(
            SocialConnection.user_id == current_user.id,
            SocialConnection.platform == "linkedin",
        )
        .first()
    )
    if conn:
        db.delete(conn)
        db.commit()
    return {"status": "disconnected"}


@router.post("/auth/notion/save")
async def save_notion_key(
    api_key: str = Form(...),
    page_id: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        import httpx
    except Exception:
        raise HTTPException(status_code=500, detail="HTTP client not available")

    async with httpx.AsyncClient() as client:
        headers = {"Authorization": f"Bearer {api_key}", "Notion-Version": "2022-06-28"}
        resp = await client.get("https://api.notion.com/v1/users/me", headers=headers)
        if resp.status_code != 200:
            raise HTTPException(status_code=400, detail="Invalid Notion API Key")
        bot_info = resp.json()
        bot_name = bot_info.get("name", "Notion Bot")

    conn = (
        db.query(SocialConnection)
        .filter(
            SocialConnection.user_id == current_user.id,
            SocialConnection.platform == "notion",
        )
        .first()
    )
    if not conn:
        conn = SocialConnection(user_id=current_user.id, platform="notion")
        db.add(conn)

    conn.access_token = encrypt_secret(api_key)
    conn.account_id = page_id
    conn.account_name = bot_name
    db.commit()

    return {"status": "connected", "account_name": bot_name}


@router.post("/auth/notion/disconnect")
async def disconnect_notion(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conn = (
        db.query(SocialConnection)
        .filter(
            SocialConnection.user_id == current_user.id,
            SocialConnection.platform == "notion",
        )
        .first()
    )
    if conn:
        db.delete(conn)
        db.commit()
    return {"status": "disconnected"}


@router.get("/api/social/connections")
def get_social_connections(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conns = db.query(SocialConnection).filter(SocialConnection.user_id == current_user.id).all()
    now = datetime.utcnow()
    payload = []
    for conn in conns:
        expires_at = conn.expires_at
        expired = bool(expires_at and expires_at <= now)
        payload.append(
            {
                "platform": conn.platform,
                "connected": True,
                "account_name": conn.account_name,
                "expires_at": expires_at.isoformat() if expires_at else None,
                "expired": expired,
            }
        )
    return payload
