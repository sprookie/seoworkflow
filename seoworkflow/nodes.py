import json
import asyncio
import uuid
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt

from seoworkflow.config import brand
from seoworkflow.state import BlogState, GraphContext
from seoworkflow.adapters.llm_client import get_client, LLMClient
from seoworkflow.utils.crawl import parse_page
from seoworkflow.utils.serp import build_topic_pool
from seoworkflow.config.brand import get_default_brand_profile
from seoworkflow.config.criteria import get_scoring_criteria
from seoworkflow.config.reference import get_check_criteria, get_reference_articles
from seoworkflow.prompts import (
    PARSE_PAGE_STRUCTURE_PROMPT,
    GENERATE_PRODUCT_INFO_PROMPT,
    GENERATE_CANDIDATES_PROMPT,
    SCORE_TOPICS_PROMPT,
    GENERATE_BRIEF_PROMPT,
    GENERATE_DRAFT_EN_PROMPT,
    GENERATE_DRAFT_ZH_PROMPT,
    ARTICLE_OPTIMIZATION_PROMPT,
    AI_PARAPHRASING_PROMPT,
    USER_REVISION_PROMPT,
    PUBLISH_SYSTEM_PROMPT,
    PUBLISH_HUMAN_PROMPT_TEMPLATE,
    LINKEDIN_STRATEGIC_RECON_PROMPT,
    LINKEDIN_ASSET_CLASSIFICATION_PROMPT,
    LINKEDIN_INDUSTRY_INSIGHT_PROMPT,
    LINKEDIN_GENERATE_CANDIDATES_PROMPT,
    LINKEDIN_SCORE_TOPICS_PROMPT,
    LINKEDIN_GENERATE_BRIEF_PROMPT,
    LINKEDIN_GENERATE_DRAFT_PROMPT,
    LINKEDIN_OPTIMIZE_PROMPT,
)


def _has_value(data: Any) -> bool:
    if data is None:
        return False
    if isinstance(data, (str, list, dict, set, tuple)):
        return len(data) > 0
    return True


def _resolve_provider(base_provider: Optional[str], require_reasoning: bool = False) -> str:
    """
    Resolve the actual model provider to use.
    If base_provider is 'deepseek', switch between 'deepseek_chat' and 'deepseek_reasoner'.
    """
    if not base_provider:
        return "deepseek"
    if base_provider == "deepseek":
        return "deepseek_reasoner" if require_reasoning else "deepseek_chat"
    return base_provider


def parse_json_output(text: str) -> Any:
    """
    Simple JSON parser that handles Markdown code blocks.
    """
    text = text.strip()
    # Remove markdown code blocks if present
    if "```" in text:
        lines = text.split("\n")
        new_lines = []
        in_block = False
        for line in lines:
            sline = line.strip()
            if sline.startswith("```"):
                in_block = not in_block
                continue
            if in_block:
                new_lines.append(line)
        
        # If we successfully extracted a block, use it.
        # If not (e.g. mismatched backticks), try to find JSON structure.
        if new_lines:
            text = "\n".join(new_lines)

    # Fallback: Find first { or [ and last } or ]
    start_brace = text.find("{")
    start_bracket = text.find("[")
    
    start = -1
    if start_brace != -1 and start_bracket != -1:
        start = min(start_brace, start_bracket)
    elif start_brace != -1:
        start = start_brace
    elif start_bracket != -1:
        start = start_bracket
        
    if start != -1:
        text = text[start:]
        # Find last valid closer
        end_brace = text.rfind("}")
        end_bracket = text.rfind("]")
        end = max(end_brace, end_bracket)
        if end != -1:
            text = text[:end+1]

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Return empty dict or list based on guess, or just None
        return {}


async def n0_create_task(state: BlogState) -> BlogState:
    task_id = state.get("task_id") or str(uuid.uuid4())
    print(f"[DEBUG] n0_create_task State Model Provider: {state.get('model_provider')}")
    # Don't overwrite model_provider here if it exists in state
    # Ensure it's passed from input
    return {"task_id": task_id, "logs": ["n0_任务创建"]}


async def n1_load_brand_profile(state: BlogState) -> BlogState:
    brand_in = state.get("brand_profile")
    product_name = state.get("product_name") or ""
    main_keyword = state.get("main_keyword") or ""
    
    brand = get_default_brand_profile(product_name, main_keyword, brand_in)
    return {"brand_profile": brand, "logs": ["n1_品牌画像/素材加载"]}


async def _get_client(runtime) -> LLMClient:
    try:
        ctx = getattr(runtime, "context", None)
        if ctx and isinstance(ctx, dict) and ctx.get("client"):
            return ctx["client"]
    except Exception:
        pass
    return await get_client()


def _get_provider(state: BlogState, reasoner: bool = False) -> str:
    """
    Determine which provider to use based on state and task complexity.
    If base provider is deepseek, select chat or reasoner model.
    """
    base = state.get("model_provider", "deepseek")
    print(f"[DEBUG] _get_provider input: {base}, reasoner: {reasoner}")
    if base.startswith("deepseek"):
        if reasoner:
            return "deepseek_reasoner"
        return "deepseek_chat"
    return base


def _get_language_instruction(state: BlogState) -> str:
    lang = state.get("language", "en")
    if lang == "zh":
        return "请使用中文(Simplified Chinese)进行输出。"
    return "Please output in English."


async def n2_parse_product_and_keywords(state: BlogState, runtime) -> BlogState:
    app_type = state.get("app_type", "seo_blog")
    
    # LinkedIn: N2 Content Intelligent Classification
    if app_type == "linkedin":
        if _has_value(state.get("asset_library")):
             return {"logs": ["n2_内容智能分类(已完成)"]}
        
        client = await _get_client(runtime)
        provider = _get_provider(state, reasoner=False)
        
        data = {
            "internal_assets": state.get("brand_profile", {}), # Assuming brand profile contains assets
            "task_card": state.get("product_info", {}) # Using product_info as task card
        }
        
        raw_resp = await client.one_step_chat(
            [{"role": "user", "content": f"{LINKEDIN_ASSET_CLASSIFICATION_PROMPT}\n\nInput Data:\n{json.dumps(data, ensure_ascii=False, default=str)}"}],
            provider=provider
        )
        
        info = parse_json_output(raw_resp)
        assets = info.get("assets", []) if isinstance(info, dict) else []
        
        return {"asset_library": assets, "logs": ["n2_内容智能分类"]}

    # SEO Blog: Parse Product Page
    if _has_value(state.get("product_info")):
        return {"logs": ["n2_产品关键词解析"]}
    client = await _get_client(runtime)
    provider = _get_provider(state, reasoner=False) # Simple task -> Chat
    target_url = state.get("target_url")
    
    if target_url:
        parsed = await asyncio.to_thread(parse_page, target_url)
        prompt = PARSE_PAGE_STRUCTURE_PROMPT
        data = parsed
    else:
        return {"logs": ["n2_产品关键词解析"]}

    raw_resp = await client.one_step_chat(
        [{"role": "user", "content": f"{prompt}\n\nInput Data:\n{json.dumps(data, ensure_ascii=False, default=str)}"}],
        provider=provider
    )
    
    info = parse_json_output(raw_resp)
    if not isinstance(info, dict):
        info = {}
        
    return {"product_info": info, "product_info_raw": raw_resp, "logs": ["n2_产品关键词解析"]}


async def n3_fetch_industry_competitor_topics(state: BlogState, runtime) -> BlogState:
    app_type = state.get("app_type", "seo_blog")

    if app_type == "linkedin":
        # Combine N0-A (Strategic Recon) and N3 (Industry Insight)
        client = await _get_client(runtime)
        provider = _get_provider(state, reasoner=True)
        
        # Step 1: Strategic Recon (N0-A logic)
        recon_data = {
            "competitors": state.get("linkedin_competitors", []),
            "keywords": state.get("main_keyword"),
            "persona": state.get("target_audience_persona")
        }
        
        recon_resp = await client.one_step_chat(
             [{"role": "user", "content": f"{LINKEDIN_STRATEGIC_RECON_PROMPT}\n\nInput Data:\n{json.dumps(recon_data, ensure_ascii=False, default=str)}"}],
             provider=provider
        )
        recon_json = parse_json_output(recon_resp)
        
        # Step 2: Industry Insight (N3 logic)
        insight_data = {
            "recon_map": recon_json,
            "assets": state.get("asset_library", [])
        }
        
        insight_resp = await client.one_step_chat(
             [{"role": "user", "content": f"{LINKEDIN_INDUSTRY_INSIGHT_PROMPT}\n\nInput Data:\n{json.dumps(insight_data, ensure_ascii=False, default=str)}"}],
             provider=provider
        )
        insight_json = parse_json_output(insight_resp)
        
        return {
            "content_strategy_map": recon_json,
            "competitor_insights": insight_json,
            "logs": ["n3_行业洞察增强"]
        }

    # SEO Blog Logic
    keyword = state.get("main_keyword") or (state.get("product_info", {}).get("summary") or "")
    country = state.get("country") or ""
    language = state.get("language") or ""
    # Run blocking I/O in thread
    topic_pool = build_topic_pool(keyword, country, language)
    return {"topic_pool": topic_pool, "logs": ["n3_行业竞品话题抓取"]}


async def n4_generate_candidates(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("candidate_topics")):
        return {"logs": ["n4_选题生成"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    app_type = state.get("app_type", "seo_blog")
    
    if app_type == "linkedin":
        data = {
            "insight_brief": state.get("competitor_insights", {}),
            "assets": state.get("asset_library", [])
        }
        prompt = LINKEDIN_GENERATE_CANDIDATES_PROMPT
    else:
        data = {
            "brand": state.get("brand_profile", {}),
            "product": state.get("product_info", {}),
            "product_raw": state.get("product_info_raw"),
            "topics": state.get("topic_pool", {})
        }
        prompt = GENERATE_CANDIDATES_PROMPT
    
    lang_inst = _get_language_instruction(state)
    raw_resp = await client.one_step_chat(
        [{"role": "user", "content": f"{prompt}\n\n{lang_inst}\n\nInput Data:\n{json.dumps(data, ensure_ascii=False, default=str)}"}],
        provider=_resolve_provider(provider, require_reasoning=True)
    )
    
    parsed = parse_json_output(raw_resp)
    candidates = []
    if isinstance(parsed, list):
        candidates = parsed
    elif isinstance(parsed, dict) and "items" in parsed:
        candidates = parsed["items"]
        
    return {"candidate_topics": candidates, "candidate_topics_raw": raw_resp, "logs": ["n4_选题生成"]}


async def n5_score_topics(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("scored_topics")) and _has_value(state.get("final_topic")):
        return {"logs": ["n5_选题评估打分与确认"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    app_type = state.get("app_type", "seo_blog")
    
    if app_type == "linkedin":
        data = {"items": state.get("candidate_topics", [])}
        prompt = LINKEDIN_SCORE_TOPICS_PROMPT
    else:
        data = {
            "items": state.get("candidate_topics", []),
            "brand_profile": state.get("brand_profile", {}),
            "scoring_criteria": get_scoring_criteria()
        }
        prompt = SCORE_TOPICS_PROMPT
    
    raw_resp = await client.one_step_chat(
        [{"role": "user", "content": f"{prompt}\n\nInput Data:\n{json.dumps(data, ensure_ascii=False, default=str)}"}],
        provider=_resolve_provider(provider, require_reasoning=True)
    )
    
    parsed = parse_json_output(raw_resp)
    scored = []
    final_topic = {}
    
    if isinstance(parsed, dict):
        scored = parsed.get("items", [])
        final_topic = parsed.get("final_topic", {})
        
        # For LinkedIn, if final_topic is not explicit, take the first top item
        if not final_topic and scored:
             final_topic = scored[0]

    return {
        "scored_topics": scored, 
        "final_topic": final_topic, 
        "scored_topics_raw": raw_resp,
        "final_topic_raw": raw_resp,
        "logs": ["n5_选题评估打分与确认"]
    }


async def n7_generate_brief(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("brief")):
        return {"logs": ["n7_写作Brief生成"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    app_type = state.get("app_type", "seo_blog")
    
    data = {
        "final_topic": state.get("final_topic"),
        "brand_profile": state.get("brand_profile", {}),
        "product_info": state.get("product_info"),
    }
    
    if app_type == "linkedin":
        prompt = LINKEDIN_GENERATE_BRIEF_PROMPT
    else:
        data.update({
             "main_keyword": state.get("main_keyword"),
             "product_applications": state.get("product_applications"),
             "product_highlights": state.get("product_highlights"),
             "product_primary_countries": state.get("product_primary_countries"),
        })
        prompt = GENERATE_BRIEF_PROMPT
    
    lang_inst = _get_language_instruction(state)
    raw_resp = await client.one_step_chat(
        [{"role": "user", "content": f"{prompt}\n\n{lang_inst}\n\nInput Data:\n{json.dumps(data, ensure_ascii=False, default=str)}"}],
        provider=_resolve_provider(provider, require_reasoning=True)
    )
    
    brief = parse_json_output(raw_resp)
    if not isinstance(brief, dict):
        brief = {}
        
    return {"brief": brief, "brief_raw": raw_resp, "logs": ["n7_写作Brief生成"]}


async def n8_generate_draft(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("draft_en")):
        return {"logs": ["n8_AI初稿生成"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    app_type = state.get("app_type", "seo_blog")
    
    brief = state.get("brief", {}) or state.get("brief_raw", {})
    brand_profile = state.get("brand_profile", {})
    product_info = state.get("product_info", {})
    
    data = {
        "brief": brief,
        "brand_profile": brand_profile,
        "product_info": product_info,
    }

    if app_type == "linkedin":
        prompt = LINKEDIN_GENERATE_DRAFT_PROMPT
        # Note: LinkedIn prompt returns JSON, not Markdown directly in the prompt I wrote?
        # Let's check prompt again. Yes, it returns JSON with draft_content.
    else:
        reference_articles = get_reference_articles() if state.get("use_reference", True) else []
        data["reference_articles"] = reference_articles
        prompt = GENERATE_DRAFT_EN_PROMPT
    
    lang_inst = _get_language_instruction(state)
    raw_resp = await client.one_step_chat(
        [{"role": "user", "content": f"{prompt}\n\n{lang_inst}\n\nInput Data:\n{json.dumps(data, ensure_ascii=False, default=str)}"}],
        provider=provider
    )
    
    content_md = raw_resp
    if app_type == "linkedin":
        parsed = parse_json_output(raw_resp)
        if isinstance(parsed, dict):
            content_md = parsed.get("draft_content", raw_resp)
            # You might want to save visual_requirements somewhere too
    
    return {"draft_en": content_md, "draft_en_raw": raw_resp, "logs": ["n8_AI初稿生成"]}


async def n8b_generate_draft_zh(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("draft_zh")):
        return {"logs": ["n8b_中文草稿生成"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    
    brief = state.get("brief", {})
    brand_profile = state.get("brand_profile", {})
    
    data = {
        "brief": brief,
        "brand_profile": brand_profile
    }
    
    raw_resp = await client.one_step_chat(
        [{"role": "user", "content": f"{GENERATE_DRAFT_ZH_PROMPT}\n\nInput Data:\n{json.dumps(data, ensure_ascii=False, default=str)}"}],
        provider=provider
    )
    
    content_md = raw_resp
    return {"draft_zh": content_md, "draft_zh_raw": raw_resp, "logs": ["n8b_中文草稿生成"]}


async def n9_self_check_and_optimize(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("draft_v2")):
        return {"logs": ["n9_AI自检二次优化"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    app_type = state.get("app_type", "seo_blog")
    
    lang_pref = (state.get("language") or "").lower()
    use_zh = "zh" in lang_pref
    draft = (state.get("draft_zh") if use_zh else state.get("draft_en")) or ""
    brand_profile = state.get("brand_profile", {})
    
    if app_type == "linkedin":
        data_optimize = {
            "draft": draft,
            "brand_profile": brand_profile
        }
        lang_inst = _get_language_instruction(state)
        optimized_draft = await client.one_step_chat(
            [{"role": "user", "content": f"{LINKEDIN_OPTIMIZE_PROMPT}\n\n{lang_inst}\n\nInput Data:\n{json.dumps(data_optimize, ensure_ascii=False, default=str)}"}],
            provider=_resolve_provider(provider, require_reasoning=False)
        )
        # LinkedIn doesn't need the second paraphrase step for AI detection avoidance typically, 
        # or we can skip it for now.
        final_draft = optimized_draft
    else:
        check_criteria = get_check_criteria() if state.get("use_check_criteria", True) else []
        reference_articles = get_reference_articles() if state.get("use_reference", True) else []
        
        # 1. Article Optimization Module
        data_optimize = {
            "draft": draft,
            "brand_profile": brand_profile,
            "check_criteria": check_criteria,
            "reference_articles": reference_articles
        }
        
        lang_inst = _get_language_instruction(state)
        optimized_draft = await client.one_step_chat(
            [{"role": "user", "content": f"{ARTICLE_OPTIMIZATION_PROMPT}\n\n{lang_inst}\n\nInput Data:\n{json.dumps(data_optimize, ensure_ascii=False, default=str)}"}],
            provider=_resolve_provider(provider, require_reasoning=False)
        )
        
        # 2. AI Paraphrasing & Refactoring Module
        data_paraphrase = {
            "draft": optimized_draft
        }
        
        final_draft = await client.one_step_chat(
            [{"role": "user", "content": f"{AI_PARAPHRASING_PROMPT}\n\n{lang_inst}\n\nInput Data:\n{json.dumps(data_paraphrase, ensure_ascii=False, default=str)}"}],
            provider=_resolve_provider(provider, require_reasoning=True)
        )

    return {
        "draft_v2": final_draft,
        "draft_v2_raw": final_draft,
        "logs": ["n9_AI自检二次优化"],
    }


async def n9b_user_prompt_revision(state: BlogState, runtime) -> BlogState:
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    draft = state.get("draft_v2") or (state.get("draft_zh") or state.get("draft_en") or "")
    prompt_user = state.get("user_revision_prompt")
    brand_profile = state.get("brand_profile", {})
    
    if not prompt_user and _has_value(state.get("draft_v3")):
        return {"draft_v3": state.get("draft_v3"), "logs": ["n9b_用户提示二次修改"]}
    if not prompt_user:
        return {"draft_v3": draft, "logs": ["n9b_用户提示二次修改"]}
        
    data = {
        "draft": draft,
        "prompt": prompt_user,
        "brand_profile": brand_profile,
        "reference_articles": get_reference_articles() if state.get("use_reference", True) else []
    }
    
    raw_resp = await client.one_step_chat(
        [{"role": "user", "content": f"{USER_REVISION_PROMPT}\n\nInput Data:\n{json.dumps(data, ensure_ascii=False, default=str)}"}],
        provider=provider
    )
    
    return {"draft_v3": raw_resp, "logs": ["n9b_用户提示二次修改"]}


async def n9c_auto_generate_images(state: BlogState, runtime) -> BlogState:
    if not state.get("auto_generate_images"):
        return {"logs": ["n9c_自动配图(跳过)"]}
    
    if _has_value(state.get("generated_images")):
        return {"logs": ["n9c_自动配图(已完成)"]}

    from seoworkflow.utils.image_gen import generate_image
    from seoworkflow.prompts import ANALYZE_IMAGES_PROMPT
    import os

    client = await _get_client(runtime)
    provider = state.get("model_provider")
    
    # 1. Analyze draft to get prompts
    current_draft = state.get("draft_v3") or state.get("draft_v2") or state.get("draft_zh") or state.get("draft_en")
    
    # Simple truncate to avoid context limit if draft is huge
    draft_sample = current_draft[:10000] 
    
    raw_resp = await client.one_step_chat(
        [{"role": "user", "content": f"{ANALYZE_IMAGES_PROMPT}\n\nDraft Content (Partial):\n{draft_sample}"}],
        provider=_resolve_provider(provider, require_reasoning=False)
    )
    
    prompts = parse_json_output(raw_resp)
    if not isinstance(prompts, list):
        prompts = []
    
    # Limit to 3 images max
    prompts = prompts[:3]
    
    generated_paths = []
    
    # Get API Key for Image Gen (Using Google or OpenAI key from env, but image_gen.py uses OpenRouter usually)
    # seoworkflow/utils/image_gen.py uses "api_key" param.
    # In backend_server.py, API_KEY is loaded from GOOGLE_API_KEY.
    # Let's try to get a key.
    api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("OPENAI_API_KEY")
    
    if not api_key:
         print("[ERROR] No API Key found for image generation")
         return {"logs": ["n9c_自动配图(失败:无Key)"]}

    tasks = []
    for i, p in enumerate(prompts):
        t_id = state.get("task_id", "unk").replace("-", "")[:8]
        prefix = f"generated_img_{t_id}_{i}"
        
        tasks.append(asyncio.to_thread(
            generate_image,
            prompt=p,
            api_key=api_key,
            output_prefix=prefix
        ))
    
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    for i, res in enumerate(results):
        if isinstance(res, Exception):
            print(f"[ERROR] Image gen failed for prompt {i}: {res}")
        elif res:
            generated_paths.extend(res)
            
    return {
        "image_prompts": prompts,
        "generated_images": generated_paths,
        "logs": ["n9c_自动配图"]
    }


async def n10_human_edit_and_confirm(state: BlogState) -> BlogState:
    current_draft = state.get("draft_v3") or state.get("draft_v2") or state.get("draft_zh") or state.get("draft_en")
    
    # Interrupt for human review/editing
    # The workflow will pause and return this value in __interrupt__
    response = interrupt({
        "type": "human_review",
        "current_draft": current_draft,
        "msg": "Please review and edit the draft if needed."
    })
    
    # When resumed, response will contain the input provided by the user (via Command)
    if response is None:
        response = {}
    elif not isinstance(response, dict):
        # If it's a direct string or something else, wrap it
        response = {"final_article": response}
        
    # Priority: 1. Response from interrupt, 2. State (if updated via update_state), 3. Current draft
    final_article = response.get("final_article") or state.get("final_article") or current_draft
    
    return {"final_article": final_article, "logs": ["n10_人工编辑客户确认"]}


async def n11_publish_and_archive(state: BlogState, runtime) -> BlogState:
    from seoworkflow.utils.social_publisher import publish_to_linkedin, publish_to_instagram, publish_to_notion
    import os
    
    # 1. Get Social Connection info from state (passed from backend or need to fetch?)
    # LangGraph state usually doesn't have DB access directly.
    # However, we can access the "user_id" if we put it in state at the beginning,
    # OR we rely on the backend to inject tokens into the state?
    # BETTER APPROACH:
    # The `backend_server.py` invokes the graph. It knows the user.
    # It should inject the `social_tokens` into the input state or config.
    
    social_tokens = state.get("social_tokens", {})
    final_article = state.get("final_article", "")
    images = state.get("generated_images", [])
    product_name = state.get("product_name", "Untitled")
    main_keyword = state.get("main_keyword", "")
    
    # Simple logic: extract first image if available
    first_image = images[0] if images else None
    
    logs = ["n11_发布归档"]
    
    # LinkedIn
    if "linkedin" in social_tokens:
        logs.append("正在发布到 LinkedIn...")
        success = await publish_to_linkedin(
            access_token=social_tokens["linkedin"],
            text=final_article[:3000], # Limit length
            image_path=first_image
        )
        logs.append(f"LinkedIn 发布{'成功' if success else '失败'}")

    # Instagram
    if "instagram" in social_tokens and first_image:
        # IG requires Public URL. If we are local, we can't really do it without ngrok or uploading to S3.
        # For now, we simulate or skip if local path.
        if first_image.startswith("http"):
            logs.append("正在发布到 Instagram...")
            success = await publish_to_instagram(
                access_token=social_tokens["instagram"],
                text=final_article[:2200],
                image_url=first_image
            )
            logs.append(f"Instagram 发布{'成功' if success else '失败'}")
        else:
             logs.append("Instagram 发布跳过 (需公网图片URL)")
    
    # Notion
    if "notion" in social_tokens:
        notion_token = social_tokens["notion"]
        # In backend_server.py, we store the target page_id in 'account_id' field of connection
        # But here in state, social_tokens is just a dict of tokens.
        # We need to pass the page_id as well.
        # FIX: social_tokens should be a dict of dicts or we pass a separate config?
        # Let's assume social_tokens["notion"] = "token:page_id" convention for simplicity in this MVP
        # OR better, update backend to pass it separately.
        # Let's parse it: "token:::page_id"
        
        token_parts = notion_token.split(":::")
        if len(token_parts) == 2:
            r_token, r_page_id = token_parts
            logs.append("正在发布到 Notion...")
            title = f"{product_name} - {main_keyword}"
            success = await publish_to_notion(
                access_token=r_token,
                parent_id=r_page_id,
                title=title,
                content=final_article,
                image_path=first_image
            )
            logs.append(f"Notion 发布{'成功' if success else '失败'}")
        else:
            logs.append("Notion 配置格式错误 (跳过)")

    return {"logs": logs}
