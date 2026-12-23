"""模型 spec 解析与 HarnessProfile 配置（关闭默认 general-purpose subagent）。"""

import os

from deepagents import (
    GeneralPurposeSubagentProfile,
    HarnessProfile,
    register_harness_profile,
)

KNOWN_PROVIDER_PREFIXES = ("openrouter:", "openai:", "anthropic:", "google_genai:", "deepseek:")


def resolve_model_spec(model_spec: str | None = None) -> str:
    """返回 `provider:model` 形式的标准模型 spec（默认走 OpenRouter）。"""
    raw = (model_spec or os.getenv("AGENT_MODEL") or "anthropic/claude-4.6-sonnet").strip()
    if raw.lower().startswith(KNOWN_PROVIDER_PREFIXES):
        return raw
    if os.getenv("OPENROUTER_API_KEY") or model_spec is not None:
        return f"openrouter:{raw}"
    if os.getenv("OPENAI_API_KEY"):
        return f"openai:{raw}"
    if os.getenv("ANTHROPIC_API_KEY"):
        return f"anthropic:{raw}"
    return f"openrouter:{raw}"


def register_no_gp_profile(model_spec: str) -> None:
    """按精确模型 spec 注册无 GP subagent 的 profile，不影响其他模型或全局 provider。"""
    register_harness_profile(
        model_spec,
        HarnessProfile(
            general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
        ),
    )
