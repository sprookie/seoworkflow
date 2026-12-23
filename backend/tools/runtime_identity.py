"""从 LangChain ToolRuntime 解析经过网关认证的 user_id，绝不信任 LLM 传入的用户参数。"""

from typing import Any

from langchain.tools import ToolRuntime


def runtime_user_id(runtime: ToolRuntime[Any, Any]) -> int:
    ctx = getattr(runtime, "context", None)
    uid = None
    if isinstance(ctx, dict):
        uid = ctx.get("user_id")
    elif ctx is not None:
        uid = getattr(ctx, "user_id", None)

    if uid is None and getattr(runtime, "config", None):
        uid = (runtime.config.get("configurable") or {}).get("user_id")

    if uid is None:
        raise PermissionError("Missing authenticated user_id in runtime context")
    return int(uid)
