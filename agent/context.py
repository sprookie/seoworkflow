"""Agent 运行时上下文：user_id 只由网关侧从已验证 JWT 注入。"""

from typing import Any
from typing_extensions import TypedDict


class AgentContext(TypedDict):
    user_id: int


def context_user_id(runtime: Any) -> int:
    """从 Runtime / ToolRuntime 提取已认证 user_id，禁止从 LLM 工具参数获取。"""
    ctx = getattr(runtime, "context", None)
    uid = ctx.get("user_id") if isinstance(ctx, dict) else getattr(ctx, "user_id", None)
    if uid is None:
        cfg = getattr(runtime, "config", None) or {}
        uid = (cfg.get("configurable") or {}).get("user_id")
    if uid is None:
        raise PermissionError("Authenticated user_id is required in agent runtime context")
    return int(uid)
