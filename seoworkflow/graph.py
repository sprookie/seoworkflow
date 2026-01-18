from typing import Dict, Any
from langgraph.graph import StateGraph, START, END

from seoworkflow.state import BlogState, GraphContext
from seoworkflow.nodes import (
    n0_create_task,
    n1_load_brand_profile,
    n2_parse_product_and_keywords,
    n3_fetch_industry_competitor_topics,
    n4_generate_candidates,
    n5_score_topics,
    n7_generate_brief,
    n8_generate_draft,
    n8b_generate_draft_zh,
    n9_self_check_and_optimize,
    n9b_user_prompt_revision,
    n9c_auto_generate_images,
    n10_human_edit_and_confirm,
    n11_publish_and_archive,
)


def validate_schema(state: BlogState):
    """P1-2: Schema Version Validation"""
    version = state.get("schema_version", 0)
    if version < 1:
        # Backward compatibility logic could go here
        # For now, we just log or set default
        print(f"Warning: Legacy schema version {version} detected. Upgrading to 1.")
        # We can't easily mutate state in a read-only check, but we can rely on nodes to handle defaults
    return state

workflow = StateGraph(BlogState, context_schema=GraphContext)
# Add a "schema_check" pass-through logic if needed, or just rely on nodes.
# For P1-2, we enforce version presence.

workflow.add_node("n0_博客任务创建", n0_create_task)
workflow.add_node("n1_品牌画像加载", n1_load_brand_profile)
workflow.add_node("n2_产品关键词解析", n2_parse_product_and_keywords)
workflow.add_node("n3_行业竞品话题抓取", n3_fetch_industry_competitor_topics)
workflow.add_node("n4_选题生成", n4_generate_candidates)
workflow.add_node("n5_选题评估打分", n5_score_topics)
workflow.add_node("n7_SEO写作Brief生成", n7_generate_brief)
workflow.add_node("n8_AI博客初稿生成", n8_generate_draft)
workflow.add_node("n8b_中文草稿生成", n8b_generate_draft_zh)
workflow.add_node("n9_AI自检二次优化", n9_self_check_and_optimize)
workflow.add_node("n9b_用户提示二次修改", n9b_user_prompt_revision)
workflow.add_node("n9c_自动配图", n9c_auto_generate_images)
workflow.add_node("n10_人工编辑客户确认", n10_human_edit_and_confirm)
workflow.add_node("n11_发布归档", n11_publish_and_archive)

workflow.add_edge(START, "n0_博客任务创建")
workflow.add_edge("n0_博客任务创建", "n1_品牌画像加载")
workflow.add_edge("n0_博客任务创建", "n2_产品关键词解析")
workflow.add_edge("n2_产品关键词解析", "n3_行业竞品话题抓取")
workflow.add_edge("n1_品牌画像加载", "n4_选题生成")
workflow.add_edge("n3_行业竞品话题抓取", "n4_选题生成")
workflow.add_edge("n4_选题生成", "n5_选题评估打分")
workflow.add_edge("n5_选题评估打分", "n7_SEO写作Brief生成")

def route_draft_generation(state: BlogState) -> str:
    lang = (state.get("language") or "en").strip().lower()
    if lang.startswith("zh"):
        return "n8b_中文草稿生成"
    return "n8_AI博客初稿生成"

workflow.add_conditional_edges(
    "n7_SEO写作Brief生成",
    route_draft_generation,
    {
        "n8_AI博客初稿生成": "n8_AI博客初稿生成",
        "n8b_中文草稿生成": "n8b_中文草稿生成"
    }
)
workflow.add_edge("n8_AI博客初稿生成", "n9_AI自检二次优化")
workflow.add_edge("n8b_中文草稿生成", "n9_AI自检二次优化")
workflow.add_edge("n9_AI自检二次优化", "n9b_用户提示二次修改")
workflow.add_edge("n9b_用户提示二次修改", "n9c_自动配图")
workflow.add_edge("n9c_自动配图", "n10_人工编辑客户确认")
workflow.add_edge("n10_人工编辑客户确认", "n11_发布归档")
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
        "brief": result.get("brief"),
        "publish_info": result.get("publish_info"),
        "logs": result.get("logs"),
    }, ensure_ascii=False, indent=2))
