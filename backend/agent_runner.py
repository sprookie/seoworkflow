"""统一 Agent 执行器接口：

- RemoteAgentRunner：生产模式，连接 `langgraph up` 的 LangGraph Server（内网 + x-api-key），
  使用 LangGraph Server 管理的 PostgresSaver / PostgresStore，真实支持跨副本并发与原生取消。
- InProcessAgentRunner：本地开发 / 单容器自包含模式，直接运行编译后的 content_agent 图。
两种模式都把已验证 JWT 的 user_id 写入 `context={"user_id": ...}`，子代理与 StoreBackend 共享该命名空间。
"""

from __future__ import annotations

import os
import uuid
from typing import Any, AsyncIterator, Optional

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command

from backend.config import LANGGRAPH_API_KEY, LANGGRAPH_URL


def _msg_to_dict(m: Any) -> dict[str, Any]:
    content = getattr(m, "content", "")
    if isinstance(content, list):
        content = " ".join(str(c.get("text", c)) if isinstance(c, dict) else str(c) for c in content)
    role = getattr(m, "type", None) or (
        "human" if isinstance(m, HumanMessage) else "ai" if isinstance(m, AIMessage) else "tool" if isinstance(m, ToolMessage) else "message"
    )
    return {"role": role, "content": str(content)}


def _last_ai_text(messages: list[Any]) -> str:
    for m in reversed(messages):
        if isinstance(m, AIMessage) and not getattr(m, "tool_calls", None):
            c = m.content
            if isinstance(c, list):
                return " ".join(str(x.get("text", "")) if isinstance(x, dict) else str(x) for x in c)
            return str(c)
    return ""


def _extract_interrupts_from_snapshot(snapshot: Any) -> list[dict[str, Any]]:
    tasks = getattr(snapshot, "tasks", None) if not isinstance(snapshot, dict) else snapshot.get("tasks")
    interrupts: list[Any] = []
    if tasks:
        for t in tasks:
            t_int = t.get("interrupts") if isinstance(t, dict) else getattr(t, "interrupts", None)
            if t_int:
                interrupts.extend(t_int)
    top_int = getattr(snapshot, "interrupts", None) if not isinstance(snapshot, dict) else snapshot.get("interrupts")
    if not interrupts and top_int:
        interrupts = list(top_int)
    out: list[dict[str, Any]] = []
    for it in interrupts:
        val = getattr(it, "value", it)
        iid = getattr(it, "id", None) or str(uuid.uuid4())
        if isinstance(val, dict) and "action_requests" in val:
            reqs = val["action_requests"]
        else:
            reqs = [{"value": val}]
        out.append({"interrupt_id": iid, "value": val, "action_requests": reqs})
    return out


class InProcessAgentRunner:
    def __init__(self, graph: Any):
        self.graph = graph

    async def ensure_thread(self, thread_id: str) -> None:
        return None

    async def get_messages(self, thread_id: str) -> list[dict[str, Any]]:
        snap = await self.graph.aget_state({"configurable": {"thread_id": thread_id}})
        values = (getattr(snap, "values", None) or {}) if not isinstance(snap, dict) else snap.get("values", {})
        return [_msg_to_dict(m) for m in values.get("messages", []) if isinstance(m, (HumanMessage, AIMessage, ToolMessage))]

    async def get_pending_interrupts(self, thread_id: str) -> list[dict[str, Any]]:
        snap = await self.graph.aget_state({"configurable": {"thread_id": thread_id}})
        return _extract_interrupts_from_snapshot(snap)

    async def stream_turn(
        self,
        thread_id: str,
        *,
        user_id: int,
        message: Optional[str] = None,
        resume: Any = None,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        cfg = {"configurable": {"thread_id": thread_id}}
        payload: Any = Command(resume=resume) if resume is not None else {"messages": [{"role": "user", "content": message or ""}]}
        try:
            async for part in self.graph.astream(
                payload,
                config=cfg,
                context={"user_id": user_id},
                stream_mode=["updates"],
                subgraphs=True,
            ):
                # LangGraph 1.x: subgraphs=True + 列表 stream_mode -> (namespace, mode, update)
                chunk = part
                if isinstance(part, tuple):
                    if len(part) == 3:
                        _, _, chunk = part
                    elif len(part) == 2:
                        _, chunk = part
                    else:
                        continue
                if isinstance(chunk, dict):
                    for node, val in chunk.items():
                        if node.startswith("__") and node != "__interrupt__":
                            continue
                        yield ("step", {"node": node, "update_keys": list(val.keys()) if isinstance(val, dict) else []})
        except Exception as exc:
            yield ("error", {"message": str(exc)})
            return

        snap = await self.graph.aget_state(cfg)
        interrupts = _extract_interrupts_from_snapshot(snap)
        if interrupts:
            yield ("interrupt", {"thread_id": thread_id, "interrupts": interrupts})
        else:
            values = (getattr(snap, "values", None) or {}) if not isinstance(snap, dict) else snap.get("values", {})
            yield ("final", {"thread_id": thread_id, "reply": _last_ai_text(values.get("messages", [])), "status": "done"})

    async def cancel(self, thread_id: str) -> None:
        return None


class RemoteAgentRunner:
    def __init__(self, client: Any, assistant_id: str = "content_agent"):
        self.client = client
        self.assistant_id = assistant_id

    @classmethod
    def from_env(cls) -> "RemoteAgentRunner":
        from langgraph_sdk import get_client

        headers = {"x-api-key": LANGGRAPH_API_KEY} if LANGGRAPH_API_KEY else {}
        client = get_client(url=LANGGRAPH_URL, headers=headers, timeout=300)
        return cls(client)

    async def ensure_thread(self, thread_id: str) -> None:
        await self.client.threads.create(thread_id=thread_id, if_exists="do_nothing")

    async def get_messages(self, thread_id: str) -> list[dict[str, Any]]:
        state = await self.client.threads.get_state(thread_id)
        values = (state or {}).get("values") or {}
        msgs = values.get("messages") or []
        out = []
        for m in msgs:
            if isinstance(m, dict):
                out.append({"role": m.get("type") or m.get("role") or "message", "content": m.get("content", "")})
        return out

    async def get_pending_interrupts(self, thread_id: str) -> list[dict[str, Any]]:
        state = await self.client.threads.get_state(thread_id)
        return _extract_interrupts_from_snapshot(state or {})

    async def stream_turn(
        self,
        thread_id: str,
        *,
        user_id: int,
        message: Optional[str] = None,
        resume: Any = None,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        kwargs: dict[str, Any] = {
            "thread_id": thread_id,
            "assistant_id": self.assistant_id,
            "context": {"user_id": user_id},
            "stream_mode": ["metadata", "updates"],
            "multitask_strategy": "reject",
        }
        if resume is not None:
            kwargs["command"] = {"resume": resume}
        else:
            kwargs["input"] = {"messages": [{"role": "user", "content": message or ""}]}

        external_run_id = None
        try:
            async with self.client.runs.stream(**kwargs) as stream:
                async for part in stream:
                    event = getattr(part, "event", None)
                    data = getattr(part, "data", None)
                    if event == "metadata" and isinstance(data, dict):
                        external_run_id = data.get("run_id")
                        yield ("run_id", {"external_run_id": external_run_id})
                    elif event == "updates" and isinstance(data, dict):
                        for node, val in data.items():
                            if node == "__interrupt__" or (isinstance(val, dict) and "__interrupt__" in val):
                                continue
                            yield ("step", {"node": node, "update_keys": list(val.keys()) if isinstance(val, dict) else []})
        except Exception as exc:
            yield ("error", {"message": str(exc)})
            return

        state = await self.client.threads.get_state(thread_id)
        interrupts = _extract_interrupts_from_snapshot(state or {})
        if interrupts:
            yield ("interrupt", {"thread_id": thread_id, "interrupts": interrupts})
        else:
            values = (state or {}).get("values") or {}
            msgs = values.get("messages") or []
            last_ai = ""
            for m in reversed(msgs):
                if isinstance(m, dict) and (m.get("type") == "ai" or m.get("role") == "assistant") and not m.get("tool_calls"):
                    last_ai = str(m.get("content") or "")
                    break
            yield ("final", {"thread_id": thread_id, "reply": last_ai, "status": "done", "external_run_id": external_run_id})

    async def cancel(self, thread_id: str) -> None:
        runs = await self.client.runs.list(thread_id, status="running", limit=10)
        for r in runs:
            rid = r.get("run_id") or r.get("id")
            if rid:
                await self.client.runs.cancel(thread_id, rid)
        pending = await self.client.runs.list(thread_id, status="pending", limit=10)
        for r in pending:
            rid = r.get("run_id") or r.get("id")
            if rid:
                await self.client.runs.cancel(thread_id, rid)


_RUNNER: Optional[Any] = None


def get_agent_runner():
    global _RUNNER
    if _RUNNER is not None:
        return _RUNNER
    mode = os.getenv("AGENT_RUNNER_MODE", "inprocess").lower()
    if mode == "langgraph":
        _RUNNER = RemoteAgentRunner.from_env()
    else:
        from langgraph.checkpoint.memory import MemorySaver

        from agent.graph import build_agent
        from backend.store_provider import get_business_store

        graph = build_agent(checkpointer=MemorySaver(), store=get_business_store())
        _RUNNER = InProcessAgentRunner(graph)
    return _RUNNER


def set_agent_runner_for_tests(runner: Any) -> None:
    global _RUNNER
    _RUNNER = runner
