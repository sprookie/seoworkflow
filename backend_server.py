from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend import api_router
from backend.config import CORS_ORIGINS


def _maybe_run_alembic_upgrade() -> None:
    try:
        from alembic import command as alembic_command
        from alembic.config import Config as AlembicConfig

        cfg = AlembicConfig("alembic.ini")
        alembic_command.upgrade(cfg, "head")
    except Exception as e:
        print(f"Warning: alembic upgrade failed: {e}")


_maybe_run_alembic_upgrade()


app = FastAPI(title="SEO Workflow Backend", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/")
def read_root():
    return {"message": "Image Studio API is running"}


@app.get("/healthz")
def health_check():
    """健康检查端点 - 用于容器健康检查和负载均衡"""
    return {"status": "healthy", "service": "seo-workflow-backend"}

