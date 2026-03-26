"""
内容生成工具集
==============
Agent 用于生成文本内容的工具（封装 LLM 调用）。
注意：这只是基础工具，具体的"生成什么内容""遵循什么规范"由 skills.md 里的行为规范指导。
"""

import os

from langchain_core.tools import tool


@tool
def generate_text_with_llm(prompt: str) -> str:
    """
    通用 LLM 文本生成工具。接受一个 prompt，调用 LLM 并返回生成的文本。
    Agent 可以构造任意 prompt（如：分析品牌信息、生成帖子、制定发布计划等）
    再调用本工具获取 LLM 的输出。

    参数:
      prompt: 发送给 LLM 的完整提示文本
    """
    try:
        llm = _get_llm()
        response = llm.invoke(prompt)
        return response.content
    except Exception as exc:
        return f"[LLM 调用失败] {exc}"


def _get_llm():
    """获取 LLM 实例（优先 OpenRouter，回退 OpenAI）。"""
    from langchain_openai import ChatOpenAI

    openrouter_key = os.getenv("OPENROUTER_API_KEY")
    if openrouter_key:
        return ChatOpenAI(
            model=os.getenv("SOCIAL_AGENT_MODEL", "anthropic/claude-4.6-sonnet"),
            openai_api_key=openrouter_key,
            openai_api_base="https://openrouter.ai/api/v1",
            temperature=0.7,
        )
    return ChatOpenAI(
        model=os.getenv("SOCIAL_AGENT_MODEL", "anthropic/claude-4.6-sonnet"),
        temperature=0.7,
    )
