"""pytest 全局隔离配置：在任何 backend 模块导入前设置独立临时库与密钥。"""
import os
import tempfile
import uuid

_tmpdir = tempfile.mkdtemp(prefix="seoworkflow_pytest_")
os.environ["ALLOW_INSECURE_DEV_SECRET"] = "1"
os.environ["POSTGRES_URI"] = ""
os.environ["DATABASE_URL"] = f"sqlite:///{_tmpdir}/pytest_session.db"
os.environ["SECRET_KEY"] = "pytest-fixed-secret-key-0123456789abcdef"
os.environ["INTERNAL_SERVICE_TOKEN"] = "pytest-internal-service-token"
os.environ["OPENROUTER_API_KEY"] = "pytest-dummy-openrouter-key"
os.environ["AGENT_LEASE_MODE"] = "memory"
os.environ["AGENT_RUNNER_MODE"] = "inprocess"
os.environ["AGENT_STORE_MODE"] = "memory"
os.environ.pop("TOKEN_ENCRYPTION_KEY", None)

from cryptography.fernet import Fernet

os.environ["TOKEN_ENCRYPTION_KEY"] = Fernet.generate_key().decode()

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

from backend.agent_runner import InProcessAgentRunner, set_agent_runner_for_tests
from backend.auth import create_access_token, get_password_hash
from backend.db.models import User
from backend.db.session import SessionLocal
from backend.leases import InMemoryLeaseManager
from backend.agent_gateway import set_lease_manager_for_tests
from backend.store_provider import get_business_store, set_business_store_for_tests
import backend.agent_gateway as gateway
from backend_server import app

_store = InMemoryStore()
set_business_store_for_tests(_store)
set_lease_manager_for_tests(InMemoryLeaseManager())


class ScriptedChatModel(GenericFakeChatModel):
    """按脚本依次吐出 AIMessage（含 tool_calls），无真实 LLM 网络调用。"""

    def bind_tools(self, tools, **kwargs):
        return self


def _run_tools_as(user_id: int, tool_calls: list[dict], tools: list) -> list[str]:
    """用真实 LangChain create_agent + context user_id 执行工具调用（无真实 LLM）。"""
    from langchain.agents import create_agent

    messages = [AIMessage(content="", tool_calls=[tc]) for tc in tool_calls] + [AIMessage(content="done")]
    agent = create_agent(
        model=ScriptedChatModel(messages=iter(messages)),
        tools=tools,
        context_schema=dict,
        store=get_business_store(),
    )
    out = agent.invoke({"messages": [("user", "run")]}, context={"user_id": user_id})
    return [m.content for m in out["messages"] if getattr(m, "type", None) == "tool"]


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def business_store() -> BaseStore:
    return _store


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


@pytest.fixture()
def fake_agent_runner(monkeypatch):
    """Factory：用脚本化假模型构建真实的 DeepAgent 图（含双 subagent + skills + 权限 + HITL）。"""
    import deepagents.graph as dg
    from agent.graph import build_agent

    real_resolve = dg.resolve_model
    # 同一测试内多次构建图必须共享 checkpointer，否则 HITL 恢复时看不到中断快照
    checkpointers: list = []

    def _factory(messages: list[AIMessage], *, store: BaseStore | None = None) -> InProcessAgentRunner:
        model_spec = "openrouter:pytest-fake"
        if not checkpointers:
            checkpointers.append(MemorySaver())

        def _resolve(model):
            if model == model_spec:
                return ScriptedChatModel(messages=iter(messages))
            return real_resolve(model)

        monkeypatch.setattr(dg, "resolve_model", _resolve)
        graph = build_agent(
            model=model_spec,
            checkpointer=checkpointers[0],
            store=store or get_business_store(),
            enable_summarization=False,
        )
        runner = InProcessAgentRunner(graph)
        set_agent_runner_for_tests(runner)
        return runner

    yield _factory
    set_agent_runner_for_tests(None)
