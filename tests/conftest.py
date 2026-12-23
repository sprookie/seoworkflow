"""pytest 全局隔离配置：在任何 backend 模块导入前设置独立临时数据库与密钥。"""
import os
import tempfile
import uuid

_tmpdir = tempfile.mkdtemp(prefix="seoworkflow_pytest_")
os.environ["ALLOW_INSECURE_DEV_SECRET"] = "1"
os.environ["POSTGRES_URI"] = ""
os.environ["DATABASE_URL"] = f"sqlite:///{_tmpdir}/pytest_session.db"
os.environ["SECRET_KEY"] = "pytest-fixed-secret-key-0123456789abcdef"
os.environ["INTERNAL_SERVICE_TOKEN"] = "pytest-internal-service-token"
os.environ.pop("TOKEN_ENCRYPTION_KEY", None)

from cryptography.fernet import Fernet

os.environ["TOKEN_ENCRYPTION_KEY"] = Fernet.generate_key().decode()

import pytest
from fastapi.testclient import TestClient

from backend.auth import create_access_token, get_password_hash
from backend.db.models import User
from backend.db.session import SessionLocal
from backend_server import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def make_user():
    created_ids: list[int] = []

    def _make(prefix: str = "u"):
        username = f"{prefix}_{uuid.uuid4().hex[:10]}"
        db = SessionLocal()
        try:
            u = User(username=username, hashed_password=get_password_hash("password123"))
            db.add(u)
            db.commit()
            db.refresh(u)
            created_ids.append(u.id)
            token = create_access_token({"sub": u.username})
            return {"id": u.id, "username": u.username, "token": token, "headers": {"Authorization": f"Bearer {token}"}}
        finally:
            db.close()

    yield _make
