import json
import asyncio
import uuid
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage

from seoworkflow.config import brand
from seoworkflow.state import (
    BlogState,
    GraphContext,
    CandidateListModel,
    ProductInfoModel,
    ScoreListModel,
    FinalChoiceModel,
    ScoreAndChoiceModel,
    BriefModel,
    DraftModel,
    SelfCheckReportModel,
    EvaluationModel,
)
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
    SELF_CHECK_REPORT_PROMPT,
    FIX_DRAFT_PROMPT,
    EVALUATE_ARTICLE_PROMPT,
    USER_REVISION_PROMPT,
    PUBLISH_SYSTEM_PROMPT,
    PUBLISH_HUMAN_PROMPT_TEMPLATE,
)


def _has_value(data: Any) -> bool:
    if data is None:
        return False
    if isinstance(data, (str, list, dict, set, tuple)):
        return len(data) > 0
    return True


def clean_payload(data: Any) -> Any:
    """
    Recursively remove keys with empty values (None, empty string, empty list, empty dict)
    from dictionaries and lists.
    """
    if isinstance(data, dict):
        return {
            k: v
            for k, v in ((k, clean_payload(v)) for k, v in data.items())
            if _has_value(v)
        }
    if isinstance(data, list):
        return [v for v in (clean_payload(v) for v in data) if _has_value(v)]
    return data


async def n0_create_task(state: BlogState) -> BlogState:
    task_id = state.get("task_id") or str(uuid.uuid4())
    provider = "deepseek"
    return {"task_id": task_id, "model_provider": provider, "logs": ["n0_博客任务创建"]}


async def n1_load_brand_profile(state: BlogState) -> BlogState:
    brand_in = state.get("brand_profile")
    product_name = state.get("product_name") or ""
    main_keyword = state.get("main_keyword") or ""
    
    brand = get_default_brand_profile(product_name, main_keyword, brand_in)
    return {"brand_profile": brand, "logs": ["n1_品牌画像加载"]}


async def _get_client(runtime) -> LLMClient:
    try:
        ctx = getattr(runtime, "context", None)
        if ctx and isinstance(ctx, dict) and ctx.get("client"):
            return ctx["client"]
    except Exception:
        pass
    return await get_client()


async def n2_parse_product_and_keywords(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("product_info")):
        return {"logs": ["n2_产品关键词解析"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    target_url = state.get("target_url")
    main_keyword = state.get("main_keyword")
    product_name = state.get("product_name")
    info: Dict[str, Any] = {}
    
    if target_url:
        parsed = await asyncio.to_thread(parse_page, target_url)
        both = await client.agent_structured(
            PARSE_PAGE_STRUCTURE_PROMPT,
            clean_payload(parsed),
            ProductInfoModel,
            provider=provider,
        )
        if both.get("parsed") is not None:
            info = both["parsed"].model_dump()
        else:
            refmt = await client.reformat_to_model(both.get("raw"), ProductInfoModel, provider=provider)
            if refmt is not None:
                info = refmt.model_dump()
            else:
                return {"product_info": {}, "product_info_raw": both.get("raw"), "logs": ["n2_产品关键词解析"]}
    else:
        payload = {
            "product_name": product_name,
            "main_keyword": main_keyword,
            "applications": state.get("product_applications") or [],
            "highlights": state.get("product_highlights") or [],
            "countries": state.get("product_primary_countries") or [],
        }
        both = await client.agent_structured(
            GENERATE_PRODUCT_INFO_PROMPT,
            clean_payload(payload),
            ProductInfoModel,
            provider=provider,
        )
        if both.get("parsed") is not None:
            info = both["parsed"].model_dump()
        else:
            refmt = await client.reformat_to_model(both.get("raw"), ProductInfoModel, provider=provider) 
            if refmt is not None:
                info = refmt.model_dump()
            else:
                return {"product_info": {}, "product_info_raw": both.get("raw"), "logs": ["n2_产品关键词解析"]}
    return {"product_info": info, "logs": ["n2_产品关键词解析"]}


async def n3_fetch_industry_competitor_topics(state: BlogState) -> BlogState:
    keyword = state.get("main_keyword") or (state.get("product_info", {}).get("summary") or "")
    country = state.get("country") or ""
    language = state.get("language") or ""
    # Run blocking I/O in thread
    topic_pool = await build_topic_pool(keyword, country, language)
    return {"topic_pool": topic_pool, "logs": ["n3_行业竞品话题抓取"]}


async def n4_generate_candidates(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("candidate_topics")):
        return {"logs": ["n4_选题生成"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    
    brand = state.get("brand_profile", {})
    prod = state.get("product_info", {})
    prod_raw = state.get("product_info_raw")
    topic_pool = state.get("topic_pool", {})
    
    both = await client.agent_structured(
        GENERATE_CANDIDATES_PROMPT,
        clean_payload({"brand": brand, "product": prod, "product_raw": prod_raw, "topics": topic_pool}),
        CandidateListModel,
        provider=provider,
    )
    if both.get("parsed") is not None and both["parsed"].items:
        candidates: List[Dict[str, Any]] = [i.model_dump() for i in both["parsed"].items]
    else:
        refmt = await client.reformat_to_model(both.get("raw"), CandidateListModel, provider=provider)
        if refmt is not None and refmt.items:
            candidates = [i.model_dump() for i in refmt.items]
        else:
            return {"candidate_topics": [], "candidate_topics_raw": both.get("raw"), "logs": ["n4_选题生成"]}
    return {"candidate_topics": candidates, "logs": ["n4_选题生成"]}


async def n5_score_topics(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("scored_topics")) and _has_value(state.get("final_topic")):
        return {"logs": ["n5_选题评估打分与确认"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    items = state.get("candidate_topics", [])
    scoring_criteria = get_scoring_criteria()
    
    both = await client.agent_structured(
        SCORE_TOPICS_PROMPT,
        clean_payload({
            "items": items,
            "items_raw": state.get("candidate_topics_raw"),
            "brand_profile": state.get("brand_profile", {}),
            "scoring_criteria": scoring_criteria
        }),
        ScoreAndChoiceModel,
        provider=provider,
    )
    if both.get("parsed") is not None:
        scored: List[Dict[str, Any]] = [i.model_dump() for i in both["parsed"].items]
        final_topic: Dict[str, Any] = both["parsed"].final_topic.model_dump()
        return {"scored_topics": scored, "final_topic": final_topic, "logs": ["n5_选题评估打分与确认"]}
    refmt = await client.reformat_to_model(both.get("raw"), ScoreAndChoiceModel, provider=provider)
    if refmt is not None:
        scored = [i.model_dump() for i in refmt.items]
        final_topic = refmt.final_topic.model_dump()
        return {"scored_topics": scored, "final_topic": final_topic, "logs": ["n5_选题评估打分与确认"]}
    return {"scored_topics": [], "scored_topics_raw": both.get("raw"), "final_topic": {}, "final_topic_raw": both.get("raw"), "logs": ["n5_选题评估打分与确认"]}


async def n7_generate_brief(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("brief")):
        return {"logs": ["n7_SEO写作Brief生成"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    payload = {
        "final_topic": state.get("final_topic"),
        "final_topic_raw": state.get("final_topic_raw"),
        "main_keyword": state.get("main_keyword"),
        "brand_profile": state.get("brand_profile", {}),
        "product_info": state.get("product_info"),
        "product_applications": state.get("product_applications"),
        "product_highlights": state.get("product_highlights"),
        "product_primary_countries": state.get("product_primary_countries"),
    }
    
    both = await client.agent_structured(
        GENERATE_BRIEF_PROMPT,
        clean_payload(payload),
        BriefModel,
        provider=provider,
    )
    if both.get("parsed") is not None:
        brief: Dict[str, Any] = both["parsed"].model_dump()
        return {"brief": brief, "logs": ["n7_SEO写作Brief生成"]}
    refmt = await client.reformat_to_model(both.get("raw"), BriefModel, provider=provider)
    if refmt is not None:
        brief = refmt.model_dump()
        return {"brief": brief, "logs": ["n7_SEO写作Brief生成"]}
    return {"brief": {}, "brief_raw": both.get("raw"), "logs": ["n7_SEO写作Brief生成"]}


async def n8_generate_draft(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("draft_en")):
        return {"draft_en": state.get("draft_en"), "draft_en_raw": state.get("draft_en_raw"), "logs": ["n8_AI博客初稿生成"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    brief = state.get("brief", {}) or state.get("brief_raw", {})
    brand_profile = state.get("brand_profile", {})
    product_info = state.get("product_info", {})
    
    # 获取参考文章配置
    reference_articles = get_reference_articles() if state.get("use_reference", True) else []

    both = await client.agent_structured(
        GENERATE_DRAFT_EN_PROMPT,
        clean_payload({
            "brief": brief,
            "brand_profile": brand_profile,
            "product_info": product_info,
            "reference_articles": reference_articles
        }),
        DraftModel,
        provider=provider,
    )
    if both.get("parsed") is not None and both["parsed"].content_md:
        content_md = both["parsed"].content_md
        return {"draft_en": content_md, "draft_en_raw": both.get("raw"), "logs": ["n8_AI博客初稿生成"]}
    refmt = await client.reformat_to_model(both.get("raw"), DraftModel, provider=provider)
    if refmt is not None and refmt.content_md:
        return {"draft_en": refmt.content_md, "draft_en_raw": both.get("raw"), "logs": ["n8_AI博客初稿生成"]}
    return {"draft_en": "", "draft_en_raw": both.get("raw"), "logs": ["n8_AI博客初稿生成"]}


async def n8b_generate_draft_zh(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("draft_zh")):
        return {"draft_zh": state.get("draft_zh"), "draft_zh_raw": state.get("draft_zh_raw"), "logs": ["n8b_中文草稿生成"]}
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    brief = state.get("brief", {})
    brand_profile = state.get("brand_profile", {}) or state.get("brand_profile_raw", {})
    
    both = await client.agent_structured(
        GENERATE_DRAFT_ZH_PROMPT,
        clean_payload({"brief": brief or state.get("brief_raw"), "brand_profile": brand_profile}),
        DraftModel,
        provider=provider,
    )
    if both.get("parsed") is not None and both["parsed"].content_md:
        content_md = both["parsed"].content_md
        return {"draft_zh": content_md, "draft_zh_raw": both.get("raw"), "logs": ["n8b_中文草稿生成"]}
    refmt = await client.reformat_to_model(both.get("raw"), DraftModel, provider=provider)
    if refmt is not None and refmt.content_md:
        return {"draft_zh": refmt.content_md, "draft_zh_raw": both.get("raw"), "logs": ["n8b_中文草稿生成"]}
    return {"draft_zh": "", "draft_zh_raw": both.get("raw"), "logs": ["n8b_中文草稿生成"]}


async def n9_self_check_and_optimize(state: BlogState, runtime) -> BlogState:
    if _has_value(state.get("draft_v2")) and _has_value(state.get("self_check_report")):
        return {
            "draft_v2": state.get("draft_v2"),
            "draft_v2_raw": state.get("draft_v2_raw"),
            "self_check_report": state.get("self_check_report"),
            "self_check_raw": state.get("self_check_raw"),
            "evaluation_score": state.get("evaluation_score"),
            "score_breakdown": state.get("score_breakdown"),
            "improvement_suggestions": state.get("improvement_suggestions"),
            "evaluation_raw": state.get("evaluation_raw"),
            "logs": ["n9_AI自检二次优化"],
        }
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    lang_pref = (state.get("language") or "").lower()
    use_zh = "zh" in lang_pref
    draft = (state.get("draft_zh") if use_zh else state.get("draft_en")) or ""
    
    # 获取检验标准和参考文章
    check_criteria = get_check_criteria() if state.get("use_check_criteria", True) else []
    reference_articles = get_reference_articles() if state.get("use_reference", True) else []
    brand_profile = state.get("brand_profile", {}) or state.get("brand_profile_raw", {})
    
    both_report = await client.agent_structured(
        SELF_CHECK_REPORT_PROMPT,
        clean_payload({
            "draft": draft or (state.get("draft_zh_raw") if use_zh else state.get("draft_en_raw")),
            "brand_profile": state.get("brand_profile", {}),
            "check_criteria": check_criteria,
            "reference_articles": reference_articles
        }),
        SelfCheckReportModel,
        provider=provider,
    )
    report_raw = both_report.get("raw")
    if both_report.get("parsed") is not None:
        report: Dict[str, Any] = both_report["parsed"].model_dump()
        if not report_raw:
            try:
                report_raw = json.dumps(report, ensure_ascii=False)
            except Exception:
                report_raw = str(report)
    else:
        refmt_rep = await client.reformat_to_model(both_report.get("raw"), SelfCheckReportModel, provider=provider)
        if refmt_rep is not None:
            report = refmt_rep.model_dump()
            if not report_raw:
                try:
                    report_raw = json.dumps(report, ensure_ascii=False)
                except Exception:
                    report_raw = str(report)
        else:
            report = {}
            report_raw = report_raw or ""
            
    both_fix = await client.agent_structured(
        FIX_DRAFT_PROMPT,
        clean_payload({
            "draft": draft,
            "report": report,
            "brand_profile": state.get("brand_profile", {}),
            "reference_articles": reference_articles
        }),
        DraftModel,
        provider=provider,
    )
    draft_v2_raw = both_fix.get("raw")
    if both_fix.get("parsed") is not None and both_fix["parsed"].content_md:
        optimized = both_fix["parsed"].content_md
        if not draft_v2_raw:
            try:
                draft_v2_raw = json.dumps(both_fix["parsed"].model_dump(), ensure_ascii=False)
            except Exception:
                draft_v2_raw = optimized
    else:
        refmt_fix = await client.reformat_to_model(both_fix.get("raw"), DraftModel, provider=provider)
        if refmt_fix is not None and refmt_fix.content_md:
            optimized = refmt_fix.content_md
            if not draft_v2_raw:
                try:
                    draft_v2_raw = json.dumps(refmt_fix.model_dump(), ensure_ascii=False)
                except Exception:
                    draft_v2_raw = refmt_fix.content_md
        else:
            optimized = draft
            draft_v2_raw = draft_v2_raw or draft
    score = None
    breakdown = {}
    suggest = []
    both_eval = await client.agent_structured(
        EVALUATE_ARTICLE_PROMPT,
        clean_payload({"draft": optimized, "brand_profile": brand_profile}),
        EvaluationModel,
        provider=provider,
    )
    evaluation_raw = both_eval.get("raw")
    if both_eval.get("parsed") is not None:
        score = both_eval["parsed"].score
        breakdown = both_eval["parsed"].breakdown.model_dump()
        suggest = both_eval["parsed"].suggestions
        if not evaluation_raw:
            try:
                evaluation_raw = json.dumps(both_eval["parsed"].model_dump(), ensure_ascii=False)
            except Exception:
                evaluation_raw = str(both_eval["parsed"].model_dump())
    else:
        refmt_eval = await client.reformat_to_model(both_eval.get("raw"), EvaluationModel, provider=provider)
        if refmt_eval is not None:
            score = refmt_eval.score
            breakdown = refmt_eval.breakdown.model_dump()
            suggest = refmt_eval.suggestions
            if not evaluation_raw:
                try:
                    evaluation_raw = json.dumps(refmt_eval.model_dump(), ensure_ascii=False)
                except Exception:
                    evaluation_raw = str(refmt_eval.model_dump())
        else:
            evaluation_raw = evaluation_raw or ""
    return {
        "draft_v2": optimized or draft,
        "draft_v2_raw": draft_v2_raw,
        "self_check_report": report,
        "self_check_raw": report_raw,
        "evaluation_score": score,
        "score_breakdown": breakdown,
        "improvement_suggestions": suggest,
        "evaluation_raw": evaluation_raw,
        "logs": ["n9_AI自检二次优化"],
    }


async def n9b_user_prompt_revision(state: BlogState, runtime) -> BlogState:
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    draft = state.get("draft_v2") or (state.get("draft_zh") or state.get("draft_en") or "")
    prompt_user = state.get("user_revision_prompt")
    brand_profile = state.get("brand_profile", {}) or state.get("brand_profile_raw", {})
    
    # 获取参考文章配置
    reference_articles = get_reference_articles() if state.get("use_reference", True) else []

    if not prompt_user and _has_value(state.get("draft_v3")):
        return {"draft_v3": state.get("draft_v3"), "logs": ["n9b_用户提示二次修改"]}
    if not prompt_user:
        return {"draft_v3": draft, "logs": ["n9b_用户提示二次修改"]}
    both_fix = await client.agent_structured(
        USER_REVISION_PROMPT,
        clean_payload({
            "draft": draft,
            "prompt": prompt_user,
            "brand_profile": brand_profile,
            "reference_articles": reference_articles
        }),
        DraftModel,
        provider=provider,
    )
    fixed = (both_fix.get("parsed") and both_fix["parsed"].content_md) or draft
    return {"draft_v3": fixed, "logs": ["n9b_用户提示二次修改"]}


async def n10_human_edit_and_confirm(state: BlogState) -> BlogState:
    final_article = state.get("draft_v3") or state.get("draft_v2") or state.get("draft_zh") or state.get("draft_en")
    return {"final_article": final_article, "logs": ["n10_人工编辑客户确认"]}


async def n11_publish_and_archive(state: BlogState, runtime) -> BlogState:
    client = await _get_client(runtime)
    provider = state.get("model_provider")
    final_article = state.get("final_article") or (state.get("final_topic") or {}).get("summary") or "Content missing"
    title = (state.get("final_topic") or {}).get("title") or "New Article"

    human_prompt = PUBLISH_HUMAN_PROMPT_TEMPLATE.format(title=title, content=final_article)
    logs = ["n11_发布归档"]
    try:
        agent_result = await client.agent_invoke(
            [
                SystemMessage(content=PUBLISH_SYSTEM_PROMPT),
                HumanMessage(content=human_prompt.strip()),
            ],
            provider=provider,
        )
    except Exception as exc:
        logs.append(f"agent_error:{exc}")
        slug = "notion-published"
        return {
            "publish_info": {"url": "", "slug": slug, "status": "failed", "error": str(exc)},
            "logs": logs,
        }

    messages = agent_result.get("messages", [])
    content_text = ""
    if messages:
        last = messages[-1]
        raw_content = getattr(last, "content", "")
        if isinstance(raw_content, list):
            content_text = "".join(part.get("text", "") for part in raw_content if isinstance(part, dict))
        else:
            content_text = str(raw_content)

    import re

    urls = re.findall(r"https?://[^\s]+", content_text)
    publish_url = urls[0] if urls else ""
    slug = "notion-published"
    status = "success" if publish_url else "failed"
    return {"publish_info": {"url": publish_url, "slug": slug, "status": status, "agent_result": agent_result}, "logs": logs}
