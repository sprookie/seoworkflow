"""统一 DeepAgent 主编排定义。

生产环境由 `langgraph up` 加载 `langgraph.json` 中的 `content_agent`，
并自动挂载 PostgresSaver / PostgresStore；FastAPI 网关通过 langgraph_sdk 携带
`context={"user_id": <jwt user.id>}` 调用，绝不暴露 LangGraph Server 到公网。
"""

from pathlib import Path
from typing import Optional

from deepagents import create_deep_agent
from langchain.agents.middleware import SummarizationMiddleware, TodoListMiddleware
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.store.base import BaseStore

from agent.backends import FILESYSTEM_PERMISSIONS, build_backend
from agent.context import AgentContext
from agent.models import register_no_gp_profile, resolve_model_spec
from agent.subagents import build_subagents
from agent.tools import get_brand_profile, list_materials, list_articles

ORCHESTRATOR_SYSTEM_PROMPT = """你是统一内容营销主编 Agent（Content Orchestrator），负责理解用户意图并协调专业子代理。

你手下有且仅有两个专业子代理（通过 `task` 工具委派）：
1. `seo-writer`：负责 SEO 选题、博客/长文撰写、文章修改、Markdown 导出。
2. `social-media`：负责 LinkedIn / Twitter / Instagram 等社媒文案、季度/月度内容计划、排期入库与发布申请。

协作规则：
- 写博客、长文、SEO 选题、文章导出请求 → 委派给 `seo-writer`。
- 社媒文案、发帖计划、内容排期请求 → 委派给 `social-media`。
- 跨领域任务（例如「先写一篇博客再改成 5 条 LinkedIn 帖子」）：先委派 `seo-writer` 完成文章并拿到返回的 `article_id`，再委派 `social-media` 并明确告知 `article_id` 让它用 `get_article` 读取文章后生成帖子。
- 用户上传了素材时，告知子代理可用 `list_materials` / `read_material` 读取（素材已按用户隔离）。
- 给子代理的 `task` 指令必须自包含完整上下文（用户需求、关键词、语言、目标平台、数量、campaign_id 或 article_id），因为子代理是独立上下文。
- 你自己只负责拆解需求、委派和汇总结果；不要越过子代理直接代写长文或直接保存帖子，也不要编造 article_id / post_id / campaign_id。
- 使用与用户一致的语言回复，结果汇报简洁清晰（含文章 ID / Markdown 下载路径或帖子数量与状态）。
"""


def build_agent(
    *,
    model: Optional[BaseChatModel | str] = None,
    checkpointer: Optional[BaseCheckpointSaver] = None,
    store: Optional[BaseStore] = None,
    skills_root: Optional[Path] = None,
    enable_summarization: bool = True,
):
    resolved_model = model or resolve_model_spec()
    if isinstance(resolved_model, str):
        register_no_gp_profile(resolved_model)
        summary_model: BaseChatModel | str = resolved_model
    else:
        summary_model = resolved_model

    middleware: list = [TodoListMiddleware()]
    if enable_summarization:
        middleware.append(
            SummarizationMiddleware(
                model=summary_model,
                trigger=("tokens", 80000),
                keep=("messages", 20),
            )
        )

    backend = build_backend(skills_root=skills_root, store=store)

    return create_deep_agent(
        model=resolved_model,
        tools=[get_brand_profile, list_materials, list_articles],
        system_prompt=ORCHESTRATOR_SYSTEM_PROMPT,
        subagents=build_subagents(),
        middleware=middleware,
        skills=None,
        permissions=FILESYSTEM_PERMISSIONS,
        backend=backend,
        context_schema=AgentContext,
        checkpointer=checkpointer,
        store=store,
        name="content_agent",
    )


# 供 `langgraph up` 通过 langgraph.json 加载：不绑定进程内 checkpointer/store，由 Server 注入持久化实现
agent = build_agent()
