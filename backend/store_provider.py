"""业务共享 BaseStore 单例（素材解析文本写入 LangGraph Store，与 Agent 共享）。"""

import os
from typing import Optional

from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

_STORE: Optional[BaseStore] = None


def get_business_store() -> BaseStore:
    global _STORE
    if _STORE is not None:
        return _STORE

    backend_mode = os.getenv("AGENT_STORE_MODE", "memory").lower()
    if backend_mode == "postgres":
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        from langgraph.store.postgres import PostgresStore

        from backend.config import SQLALCHEMY_DATABASE_URL

        pg_url = SQLALCHEMY_DATABASE_URL.replace("postgresql+psycopg://", "postgresql://")
        pool = ConnectionPool(
            conninfo=pg_url,
            min_size=1,
            max_size=int(os.getenv("AGENT_STORE_POOL_MAX", "5")),
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            open=True,
        )
        store = PostgresStore(conn=pool)
        store.setup()
        _STORE = store
    elif backend_mode == "memory":
        _STORE = InMemoryStore()
    else:
        raise ValueError(f"Unsupported AGENT_STORE_MODE: {backend_mode}")
    return _STORE


def set_business_store_for_tests(store: BaseStore) -> None:
    global _STORE
    _STORE = store
