"""基础接口冒烟测试（环境由 conftest.py 隔离，不在仓库生成 db 文件）。"""


def test_read_root(client):
    response = client.get("/")
    assert response.status_code == 200


def test_upload_requires_auth(client):
    response = client.post("/upload", files={"file": ("t.png", b"\x89PNG\r\n", "image/png")})
    assert response.status_code == 401


def test_generate_requires_auth(client):
    response = client.post("/generate", json={"prompt": "cat"})
    assert response.status_code == 401


def test_healthz(client):
    assert client.get("/healthz").json()["status"] == "healthy"
