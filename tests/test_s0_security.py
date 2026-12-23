"""S0 数据与凭证止血验收测试（环境变量由 conftest.py 统一注入）。"""
import base64
import hashlib

from cryptography.fernet import Fernet
from jose import jwt
import pytest

from backend import config
from backend.auth import create_access_token, create_refresh_token
import backend.social as social_mod


@pytest.fixture()
def test_user(make_user):
    u = make_user("s0")
    return u["id"], u["username"]


def test_refresh_token_rejected_as_access_token(client, test_user):
    _, username = test_user
    refresh = create_refresh_token({"sub": username})
    r = client.get("/users/me", headers={"Authorization": f"Bearer {refresh}"})
    assert r.status_code == 401

    forged = jwt.encode({"sub": username, "exp": 4102444800, "type": "refresh"}, config.SECRET_KEY, algorithm=config.ALGORITHM)
    assert client.get("/users/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_access_token_accepted(client, test_user):
    _, username = test_user
    access = create_access_token({"sub": username})
    r = client.get("/users/me", headers={"Authorization": f"Bearer {access}"})
    assert r.status_code == 200
    assert r.json()["username"] == username


def test_generate_internal_never_falls_back_to_openrouter_key(client, test_user, monkeypatch):
    uid, _ = test_user
    # 需要一个真实存在的组织 id 字段已移除，此处测试只关心鉴权拦截
    monkeypatch.setattr(config, "INTERNAL_SERVICE_TOKEN", None)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-openrouter-super-secret")
    monkeypatch.setenv("BACKEND_API_KEY", "legacy-back-key")
    body = {"prompt": "a leaf", "user_id": uid}
    r = client.post("/generate-internal", json=body, headers={"Authorization": "Bearer sk-openrouter-super-secret"})
    assert r.status_code == 503

    monkeypatch.setattr(config, "INTERNAL_SERVICE_TOKEN", "dedicated-internal-token-123")
    assert client.post("/generate-internal", json=body, headers={"Authorization": "Bearer sk-openrouter-super-secret"}).status_code == 403
    assert client.post("/generate-internal", json=body, headers={"Authorization": "Bearer legacy-back-key"}).status_code == 403
    # 正确的 token 才进入业务校验（此处因无 API_KEY 返回 500，但绝不会是 401/403/503）
    r_ok = client.post("/generate-internal", json=body, headers={"Authorization": "Bearer dedicated-internal-token-123"})
    assert r_ok.status_code not in (401, 403, 503)


def test_skills_upload_removed_and_detail_protected(client, test_user):
    assert client.post("/api/social/skills/upload").status_code in (404, 405)
    assert client.get("/api/social/skills").status_code == 401

    _, username = test_user
    access = create_access_token({"sub": username})
    headers = {"Authorization": f"Bearer {access}"}
    assert client.get("/api/social/skills", headers=headers).status_code == 200

    traversal = client.get("/api/social/skills/..%2F..%2Fbackend", headers=headers)
    assert traversal.status_code in (400, 404)


def test_fernet_uses_dedicated_key_and_decrypts_legacy(monkeypatch):
    new_key = Fernet.generate_key().decode()
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", new_key)
    monkeypatch.delenv("TOKEN_ENCRYPTION_KEYS", raising=False)
    monkeypatch.setattr(social_mod, "TOKEN_ENCRYPTION_KEY", new_key)
    social_mod._fernet = None

    token = social_mod.encrypt_secret("linkedin-access-token")
    assert token.startswith("enc:")
    assert social_mod.decrypt_secret(token) == "linkedin-access-token"
    assert social_mod.encrypt_secret(token) == token  # 幂等：已带 enc: 前缀的不重复加密

    # 用旧版 sha256(SECRET_KEY) 加密的密文仍可解出（平滑迁移）
    legacy_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(config.SECRET_KEY.encode()).digest()))
    legacy_stored = "enc:" + legacy_fernet.encrypt(b"old-secret").decode()
    assert social_mod.decrypt_secret(legacy_stored) == "old-secret"

    # 密钥轮换：新 key 加密、旧 key 列表仍可解
    rotated_key = Fernet.generate_key().decode()
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEYS", f"{rotated_key},{new_key}")
    social_mod._fernet = None
    t2 = social_mod.encrypt_secret("second-secret")
    assert social_mod.decrypt_secret(t2) == "second-secret"
    assert social_mod.decrypt_secret(token) == "linkedin-access-token"
    social_mod._fernet = None
