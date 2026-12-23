"""S4 生产部署配置与迁移链校验。"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_prod_compose_is_hardened_and_has_scheduler():
    compose = yaml.safe_load((ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    assert {"caddy", "frontend", "backend", "langgraph", "worker", "scheduler", "postgres", "redis"} <= set(services)

    # 仅反向代理暴露公网端口
    assert set(services["caddy"]["ports"]) == {"80:80", "443:443", "443:443/udp"}
    for name in ("backend", "langgraph", "worker", "scheduler", "postgres", "redis"):
        assert "ports" not in services[name], f"{name} must not publish host ports"

    assert any(str(v).endswith("Caddyfile.prod:/etc/caddy/Caddyfile:ro") for v in services["caddy"]["volumes"])
    assert services["backend"]["environment"]["AGENT_RUNNER_MODE"] == "langgraph"
    assert services["backend"]["environment"]["AGENT_STORE_MODE"] == "postgres"
    assert services["backend"]["environment"]["LANGGRAPH_URL"] == "http://langgraph:8000"
    assert services["langgraph"]["environment"]["POSTGRES_URI"].startswith("postgres://")
    assert services["langgraph"]["environment"]["REDIS_URI"] == "redis://redis:6379"
    assert "LANGGRAPH_API_KEY" in services["langgraph"]["environment"]
    assert services["scheduler"]["command"] == ["python", "-m", "backend.scheduler"]

    # 无共享文件卷 / .runtime bind mount
    all_volumes = " ".join(str(v) for s in services.values() for v in s.get("volumes", []))
    assert ".runtime" not in all_volumes and "meco材料.zip" not in all_volumes

    dockerfiles = " ".join(
        (ROOT / f).read_text(encoding="utf-8") for f in ("Dockerfile.langgraph", "Dockerfile.backend.prod", "Dockerfile.backend")
    )
    # 生产镜像不再以命令方式启动 langgraph dev / langgraph up（直接使用官方 Server entrypoint）
    assert "langgraph dev" not in dockerfiles
    assert 'CMD ["langgraph' not in dockerfiles


def test_caddy_prod_routes_and_dependency_pinning():
    caddy = (ROOT / "Caddyfile.prod").read_text(encoding="utf-8")
    assert "handle /api/social/*" in caddy
    assert "handle_path /api/images/*" in caddy
    assert "/api/langgraph/*" not in caddy
    assert "Strict-Transport-Security" in caddy

    lg = (ROOT / "langgraph.json").read_text(encoding="utf-8")
    assert '"content_agent": "./agent/graph.py:agent"' in lg
    assert '"python_version": "3.12"' in lg

    reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "deepagents==0.7.56" in reqs
    assert "deepagents-backends==0.2.0" in reqs
    assert "langchain-openrouter==" in reqs
    assert "streamlit" not in reqs.lower() and "jupyterlab" not in reqs.lower()
