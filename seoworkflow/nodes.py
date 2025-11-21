import uuid
from typing import Any, Dict, List, Optional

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
from seoworkflow.adapters.deepseek import get_client, DeepSeekClient
from seoworkflow.utils.crawl import parse_page
from seoworkflow.utils.serp import build_topic_pool


def n0_create_task(state: BlogState) -> BlogState:
    task_id = state.get("task_id") or str(uuid.uuid4())
    return {"task_id": task_id, "logs": ["n0_博客任务创建"]}


def n1_load_brand_profile(state: BlogState) -> BlogState:
    brand_in = state.get("brand_profile") or {}
    product_name = state.get("product_name") or ""
    main_keyword = state.get("main_keyword") or ""
    b2_type = brand_in.get("audience", {}).get("type") or ("B2B" if product_name else "B2C")
    statement = brand_in.get("statement") or (
        f"{product_name or 'Brand'} 专注于{main_keyword or '专业领域'}，提供精准、可靠的解决方案，帮助用户以数据驱动的方式提升效率与决策质量。"
    )
    brand: Dict[str, Any] = {
        "statement": statement,
        "tone_of_voice": brand_in.get("tone_of_voice") or [
            "Professional",
            "Educational",
            "Trustworthy",
            "Clear & Concise",
        ],
        "style_guide": brand_in.get("style_guide") or {
            "sentence_preference": "简短、主动语态、逻辑清晰",
            "tone_preference": "理性中带温度，避免营销腔",
            "word_style": "避免浮夸词汇，倾向数据与事实（例如 precision, reliability）",
            "examples_valid": ["Accurate measurement for smarter decisions."],
            "examples_invalid": ["The best product in the world for all your needs."],
        },
        "core_values": brand_in.get("core_values") or [
            "Science & Accuracy",
            "Sustainability & Efficiency",
            "Reliability & Trust",
            "Continuous Innovation",
        ],
        "audience": brand_in.get("audience") or {
            "type": b2_type,
            "personas": [
                {"industry": "温室农业从业者", "role": "运营/技术负责人"},
            ],
            "decision_drivers": ["效率提升", "成本控制", "数据可靠性", "售后服务"] ,
            "pain_points": ["缺乏精准检测", "维护成本高", "技术门槛高"],
            "content_goals": ["寻找专业解决方案", "比较技术原理", "了解市场趋势"],
        },
        "content_output_pref": brand_in.get("content_output_pref") or {
            "blog_style": "以用户痛点为中心，提供实用解决方案",
            "title": "简洁清晰，自然嵌入关键词，传递价值承诺",
            "rhythm": "结构明确，H2层次清晰，便于扫描阅读",
            "visuals": "适度使用数据、图表、图片",
            "ending": "自然型CTA，引导了解产品或应用案例",
        },
    }
    return {"brand_profile": brand, "logs": ["n1_品牌画像加载"]}

def _get_client(runtime) -> DeepSeekClient:
    try:
        ctx = getattr(runtime, "context", None)
        if ctx and isinstance(ctx, dict) and ctx.get("client"):
            return ctx["client"]
    except Exception:
        pass
    return get_client()


def n2_parse_product_and_keywords(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    target_url = state.get("target_url")
    main_keyword = state.get("main_keyword")
    product_name = state.get("product_name")
    info: Dict[str, Any] = {}
    if target_url:
        parsed = parse_page(target_url)
        both = client.structured_both([
            {"role": "system", "content": "分析输入的页面结构字段并输出结构化结果：page_title, meta_description, h1, h2_list, summary, primary_keywords, secondary_keywords, long_tail_keywords。键名必须严格一致，不要多余字段或说明。"},
            {"role": "user", "content": str(parsed)},
        ], ProductInfoModel)
        if both.get("parsed") is not None:
            info = both["parsed"].model_dump()
        else:
            refmt = client.reformat_to_model(both.get("raw"), ProductInfoModel)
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
        both = client.structured_both([
            {"role": "system", "content": "根据输入生成结构化产品信息：page_title, meta_description, h1, h2_list, summary, primary_keywords, secondary_keywords, long_tail_keywords。摘要100-150字，突出应用与亮点。键名必须严格一致，不要多余字段或说明。"},
            {"role": "user", "content": str(payload)},
        ], ProductInfoModel)
        if both.get("parsed") is not None:
            info = both["parsed"].model_dump()
        else:
            refmt = client.reformat_to_model(both.get("raw"), ProductInfoModel)
            if refmt is not None:
                info = refmt.model_dump()
            else:
                return {"product_info": {}, "product_info_raw": both.get("raw"), "logs": ["n2_产品关键词解析"]}
    return {"product_info": info, "logs": ["n2_产品关键词解析"]}


def n3_fetch_industry_competitor_topics(state: BlogState) -> BlogState:
    keyword = state.get("main_keyword") or (state.get("product_info", {}).get("summary") or "")
    country = state.get("country") or ""
    language = state.get("language") or ""
    topic_pool = build_topic_pool(keyword, country, language)
    return {"topic_pool": topic_pool, "logs": ["n3_行业竞品话题抓取"]}


def n4_generate_candidates(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    prompt = (
        "你是一名资深SEO内容策略专家。结合品牌画像、产品信息与话题池，生成最多2个SEO博客候选选题。顶层必须是对象，字段 items 为数组，且每项包含 title, summary, highlights, suggestions, primary_keyword, secondary_keywords, long_tail_keywords, product_links, intent, audience。键名必须严格一致，不要多余字段或说明，不得使用代码块。"
    )
    brand = state.get("brand_profile", {})
    prod = state.get("product_info", {})
    prod_raw = state.get("product_info_raw")
    topic_pool = state.get("topic_pool", {})
    both = client.structured_both([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str({"brand": brand, "product": prod, "product_raw": prod_raw, "topics": topic_pool})},
    ], CandidateListModel)
    if both.get("parsed") is not None and both["parsed"].items:
        candidates: List[Dict[str, Any]] = [i.model_dump() for i in both["parsed"].items]
    else:
        refmt = client.reformat_to_model(both.get("raw"), CandidateListModel)
        if refmt is not None and refmt.items:
            candidates = [i.model_dump() for i in refmt.items]
        else:
            return {"candidate_topics": [], "candidate_topics_raw": both.get("raw"), "logs": ["n4_选题生成"]}
    return {"candidate_topics": candidates, "logs": ["n4_选题生成"]}


def n5_score_topics(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    items = state.get("candidate_topics", [])
    prompt = (
        "你是一名资深SEO内容策略专家，一次性对输入候选选题进行结构化评分并选择最高分的 final_topic。严格输出顶层对象：items 数组(每项包含 title, score_total, relevance, intent_match, monetization, brand_fit, serp_difficulty, recommend_rank)，以及 final_topic(必须来自 items 中的最高分项)。键名必须严格一致，不要多余字段或说明，不得使用代码块。"
    )
    both = client.structured_both([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str({"items": items, "items_raw": state.get("candidate_topics_raw")})},
    ], ScoreAndChoiceModel)
    if both.get("parsed") is not None:
        scored: List[Dict[str, Any]] = [i.model_dump() for i in both["parsed"].items]
        final_topic: Dict[str, Any] = both["parsed"].final_topic.model_dump()
        return {"scored_topics": scored, "final_topic": final_topic, "logs": ["n5_选题评估打分与确认"]}
    refmt = client.reformat_to_model(both.get("raw"), ScoreAndChoiceModel)
    if refmt is not None:
        scored = [i.model_dump() for i in refmt.items]
        final_topic = refmt.final_topic.model_dump()
        return {"scored_topics": scored, "final_topic": final_topic, "logs": ["n5_选题评估打分与确认"]}
    return {"scored_topics": [], "scored_topics_raw": both.get("raw"), "final_topic": {}, "final_topic_raw": both.get("raw"), "logs": ["n5_选题评估打分与确认"]}


def n7_generate_brief(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    payload = {
        "final_topic": state.get("final_topic"),
        "main_keyword": state.get("main_keyword"),
        "brand_profile": state.get("brand_profile"),
        "product_info": state.get("product_info"),
        "product_applications": state.get("product_applications"),
        "product_highlights": state.get("product_highlights"),
        "product_primary_countries": state.get("product_primary_countries"),
    }
    prompt = "你是一名资深SEO内容策略专家，根据最终确定的选题，生成SEO写作Brief，结构化输出：goal, audience, outline, word_count, keywords(primary,secondary,long_tail), cta, internal_links, external_links。"
    both = client.structured_both([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str(payload)},
    ], BriefModel)
    if both.get("parsed") is not None:
        brief: Dict[str, Any] = both["parsed"].model_dump()
        return {"brief": brief, "logs": ["n7_SEO写作Brief生成"]}
    refmt = client.reformat_to_model(both.get("raw"), BriefModel)
    if refmt is not None:
        brief = refmt.model_dump()
        return {"brief": brief, "logs": ["n7_SEO写作Brief生成"]}
    return {"brief": {}, "brief_raw": both.get("raw"), "logs": ["n7_SEO写作Brief生成"]}


def n8_generate_draft(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    brief = state.get("brief", {})
    prompt = "你是一名资深SEO内容策略专家，根据Brief生成英文完整博客草稿，结构化输出content_md为Markdown文本，可选language。仅输出JSON，键名必须严格一致。"
    both = client.structured_both([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str(brief or state.get("brief_raw"))},
    ], DraftModel)
    if both.get("parsed") is not None and both["parsed"].content_md:
        content_md = both["parsed"].content_md
        return {"draft_en": content_md, "draft_en_raw": both.get("raw"), "logs": ["n8_AI博客初稿生成"]}
    refmt = client.reformat_to_model(both.get("raw"), DraftModel)
    if refmt is not None and refmt.content_md:
        return {"draft_en": refmt.content_md, "draft_en_raw": both.get("raw"), "logs": ["n8_AI博客初稿生成"]}
    return {"draft_en": "", "draft_en_raw": both.get("raw"), "logs": ["n8_AI博客初稿生成"]}



def n8b_generate_draft_zh(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    brief = state.get("brief", {})
    prompt = "你是一名资深SEO内容策略专家，根据Brief生成中文完整博客草稿，结构化输出content_md为Markdown文本。仅输出JSON，键名必须严格一致。"
    both = client.structured_both([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str(brief or state.get("brief_raw"))},
    ], DraftModel)
    if both.get("parsed") is not None and both["parsed"].content_md:
        content_md = both["parsed"].content_md
        return {"draft_zh": content_md, "draft_zh_raw": both.get("raw"), "logs": ["n8b_中文草稿生成"]}
    refmt = client.reformat_to_model(both.get("raw"), DraftModel)
    if refmt is not None and refmt.content_md:
        return {"draft_zh": refmt.content_md, "draft_zh_raw": both.get("raw"), "logs": ["n8b_中文草稿生成"]}
    return {"draft_zh": "", "draft_zh_raw": both.get("raw"), "logs": ["n8b_中文草稿生成"]}


def n9_self_check_and_optimize(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    lang_pref = (state.get("language") or "").lower()
    use_zh = "zh" in lang_pref
    draft = (state.get("draft_zh") if use_zh else state.get("draft_en")) or ""
    prompt_check = "你是一名资深SEO内容策略专家，对照检验标准给出结构化自检报告，列出已满足与不足项。仅输出JSON，键名必须严格一致。"
    both_report = client.structured_both([
        {"role": "system", "content": prompt_check},
        {"role": "user", "content": draft or (state.get("draft_zh_raw") if use_zh else state.get("draft_en_raw"))},
    ], SelfCheckReportModel)
    if both_report.get("parsed") is not None:
        report: Dict[str, Any] = both_report["parsed"].model_dump()
    else:
        refmt_rep = client.reformat_to_model(both_report.get("raw"), SelfCheckReportModel)
        if refmt_rep is not None:
            report = refmt_rep.model_dump()
        else:
            report = {}
    prompt_fix = "你是一名资深SEO内容策略专家，根据未达标项优化草稿，结构化输出content_md为优化后的Markdown。仅输出JSON，键名必须严格一致。"
    both_fix = client.structured_both([
        {"role": "system", "content": prompt_fix},
        {"role": "user", "content": str({"draft": draft, "report": report})},
    ], DraftModel)
    if both_fix.get("parsed") is not None and both_fix["parsed"].content_md:
        optimized = both_fix["parsed"].content_md
    else:
        refmt_fix = client.reformat_to_model(both_fix.get("raw"), DraftModel)
        optimized = (refmt_fix and refmt_fix.content_md) or draft
    score = None
    breakdown = {}
    suggest = []
    both_eval = client.structured_both([
        {"role": "system", "content": "你是一名资深SEO内容策略专家，为当前文章给出优化得分与维度明细，并提供建议，结构化输出。仅输出JSON，键名必须严格一致。"},
        {"role": "user", "content": optimized},
    ], EvaluationModel)
    if both_eval.get("parsed") is not None:
        score = both_eval["parsed"].score
        breakdown = both_eval["parsed"].breakdown.model_dump()
        suggest = both_eval["parsed"].suggestions
    else:
        refmt_eval = client.reformat_to_model(both_eval.get("raw"), EvaluationModel)
        if refmt_eval is not None:
            score = refmt_eval.score
            breakdown = refmt_eval.breakdown.model_dump()
            suggest = refmt_eval.suggestions
    return {
        "draft_v2": optimized or draft,
        "self_check_report": report,
        "evaluation_score": score,
        "score_breakdown": breakdown,
        "improvement_suggestions": suggest,
        "logs": ["n9_AI自检二次优化"],
    }


def n9b_user_prompt_revision(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    draft = state.get("draft_v2") or (state.get("draft_zh") or state.get("draft_en") or "")
    prompt_user = state.get("user_revision_prompt")
    if not prompt_user:
        return {"draft_v3": draft, "logs": ["n9b_用户提示二次修改"]}
    both_fix = client.structured_both([
        {"role": "system", "content": "你是一名资深SEO内容策略专家，根据用户提示对文章进行修改，结构化输出content_md为Markdown。"},
        {"role": "user", "content": str({"draft": draft, "prompt": prompt_user})},
    ], DraftModel)
    fixed = (both_fix.get("parsed") and both_fix["parsed"].content_md) or draft
    return {"draft_v3": fixed, "logs": ["n9b_用户提示二次修改"]}


def n10_human_edit_and_confirm(state: BlogState) -> BlogState:
    final_article = state.get("draft_v3") or state.get("draft_v2") or state.get("draft_zh") or state.get("draft_en")
    return {"final_article": final_article, "logs": ["n10_人工编辑客户确认"]}


def n11_publish_and_archive(state: BlogState) -> BlogState:
    title = (state.get("final_topic") or {}).get("title") or "article"
    import re
    slug = re.sub(r"[^a-z0-9-]", "", re.sub(r"\s+", "-", title.lower()))
    url = f"https://example.com/blog/{slug}"
    return {"publish_info": {"url": url, "slug": slug}, "logs": ["n11_发布归档"]}