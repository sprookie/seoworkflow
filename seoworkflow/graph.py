from typing import Dict, Any
from langgraph.graph import StateGraph, START, END

from seoworkflow.state import BlogState, GraphContext
from seoworkflow.nodes import (
    n0_create_task,
    n4_generate_candidates,
    n8_generate_draft,
    n9b_user_prompt_revision,
    n9c_auto_generate_images,
    n11_publish_and_archive,
)


def validate_schema(state: BlogState):
    """P1-2: Schema Version Validation"""
    version = state.get("schema_version", 0)
    if version < 1:
        print(f"Warning: Legacy schema version {version} detected. Upgrading to 1.")
    return state


workflow = StateGraph(BlogState, context_schema=GraphContext)

# 简化工作流：开始 -> 选题 -> 生文 -> 用户修改(可选) -> 配图(可选) -> 发布
workflow.add_node("n0_博客任务创建", n0_create_task)
workflow.add_node("n4_选题生成", n4_generate_candidates)
workflow.add_node("n8_生文", n8_generate_draft)
workflow.add_node("n9b_用户修改", n9b_user_prompt_revision)
workflow.add_node("n9c_自动配图", n9c_auto_generate_images)
workflow.add_node("n11_发布归档", n11_publish_and_archive)

workflow.add_edge(START, "n0_博客任务创建")
workflow.add_edge("n0_博客任务创建", "n4_选题生成")
workflow.add_edge("n4_选题生成", "n8_生文")
workflow.add_edge("n8_生文", "n9b_用户修改")
workflow.add_edge("n9b_用户修改", "n9c_自动配图")
workflow.add_edge("n9c_自动配图", "n11_发布归档")
workflow.add_edge("n11_发布归档", END)

graph = workflow.compile()


async def run_once(input_state: Dict[str, Any]) -> Dict[str, Any]:
    from seoworkflow.adapters.llm_client import get_client
    client = await get_client()
    ctx: GraphContext = {
        "client": client,
        "deepseek_api_key": None,
        "deepseek_base_url": None,
        "deepseek_model": None,
    }
    return await graph.ainvoke(input_state, context=ctx)


if __name__ == "__main__":
    import asyncio
    import json
    
    input_data = {
        "client_id": "demo-client",
        "product_name": "Yieryi",
        "main_keyword": "便携智能土壤检测仪",
        "country": "US",
        "language": "en",
        "priority": "普通",
    }
    
    result = asyncio.run(run_once(input_data))
    
    print(json.dumps({
        "task_id": result.get("task_id"),
        "final_topic": result.get("final_topic"),
        "publish_info": result.get("publish_info"),
        "logs": result.get("logs"),
    }, ensure_ascii=False, indent=2))
