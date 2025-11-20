import uuid
from typing import Any, Dict, List, Optional

from seoworkflow.state import (
    BlogState,
    GraphContext,
    CandidateListModel,
    ProductInfoModel,
    ScoreListModel,
    FinalChoiceModel,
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
                # {"industry": "工厂自动化工程师", "role": "流程优化/质量控制"},
                # {"industry": "高校研究员", "role": "环境与材料相关研究"},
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
        structured = client.structured_chat([
            {"role": "system", "content": "分析输入的页面结构字段并输出结构化结果：page_title, meta_description, h1, h2_list, summary, primary_keywords, secondary_keywords, long_tail_keywords。"},
            {"role": "user", "content": str(parsed)},
        ], ProductInfoModel)
        info = (structured and structured.model_dump()) or parsed
        if isinstance(info, dict) and (info.get("summary") is None):
            gen2 = client.chat([
                {"role": "system", "content": "根据页面结构信息生成简短摘要，50-100字。"},
                {"role": "user", "content": str(parsed)},
            ])
            info["summary"] = gen2 or info.get("summary")
    else:
        payload = {
            "product_name": product_name,
            "main_keyword": main_keyword,
            "applications": state.get("product_applications") or [],
            "highlights": state.get("product_highlights") or [],
            "countries": state.get("product_primary_countries") or [],
        }
        structured = client.structured_chat([
            {"role": "system", "content": "根据输入生成结构化产品信息：page_title, meta_description, h1, h2_list, summary, primary_keywords, secondary_keywords, long_tail_keywords。摘要100-150字，突出应用与亮点。"},
            {"role": "user", "content": str(payload)},
        ], ProductInfoModel)
        info = (structured and structured.model_dump()) or {
            "page_title": None,
            "meta_description": None,
            "h1": None,
            "h2_list": [],
            "summary": None,
            "primary_keywords": [],
            "secondary_keywords": [],
            "long_tail_keywords": [],
        }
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
        "你是一名资深SEO内容策略专家。结合品牌画像、产品信息与话题池，生成最多2个候选选题，结构化输出items数组，每项包含title, summary, highlights, suggestions, primary_keyword, secondary_keywords, long_tail_keywords, product_links, intent, audience。"
    )
    brand = state.get("brand_profile", {})
    prod = state.get("product_info", {})
    topic_pool = state.get("topic_pool", {})
    structured = client.structured_chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str({"brand": brand, "product": prod, "topics": topic_pool})},
    ], CandidateListModel)
    candidates: List[Dict[str, Any]] = [i.model_dump() for i in (structured.items if structured else [])]
    # if not candidates:
    #     t = client.chat([
    #         {"role": "system", "content": "只输出10行中文标题，每行一个，围绕输入的品牌与产品生成。"},
    #         {"role": "user", "content": str({"brand": brand, "product": prod, "topics": topic_pool, "keyword": state.get("main_keyword")})},
    #     ])
    #     titles = [s.strip() for s in (t or "").splitlines() if s.strip()][:10]
    #     if titles:
    #         candidates = [
    #             {
    #                 "title": s,
    #                 "summary": (prod.get("summary") if isinstance(prod, dict) else None),
    #                 "highlights": state.get("product_highlights") or [],
    #                 "suggestions": [],
    #                 "primary_keyword": state.get("main_keyword"),
    #                 "secondary_keywords": [],
    #                 "long_tail_keywords": [],
    #                 "product_links": [state.get("target_url")] if state.get("target_url") else [],
    #                 "intent": "信息",
    #                 "audience": "潜在客户",
    #             }
    #             for s in titles
    #         ]
    # if not candidates:
    #     seed = state.get("main_keyword") or ((prod.get("summary") or "主题") if isinstance(prod, dict) else "主题")
    #     candidates = [
    #         {
    #             "title": f"{seed}-{i+1}",
    #             "summary": (prod.get("summary") if isinstance(prod, dict) else None),
    #             "highlights": state.get("product_highlights") or [],
    #             "suggestions": [],
    #             "primary_keyword": state.get("main_keyword"),
    #             "secondary_keywords": [],
    #             "long_tail_keywords": [],
    #             "product_links": [state.get("target_url")] if state.get("target_url") else [],
    #             "intent": "信息",
    #             "audience": "潜在客户",
    #         }
    #         for i in range(10)
    #     ]
    return {"candidate_topics": candidates, "logs": ["n4_选题生成"]}


def n5_score_topics(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    items = state.get("candidate_topics", [])
    prompt = (
        "你是一名资深SEO内容策略专家，对输入选题进行结构化评分，返回一个顶层对象，其中items为数组：每项包含title, score_total, relevance, intent_match, monetization, brand_fit, serp_difficulty, recommend_rank。"
    )
    structured = client.structured_chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str({"items": items})},
    ], ScoreListModel)
    scored: List[Dict[str, Any]] = [i.model_dump() for i in (structured.items if structured else [])]
    if not scored and items:
        import json
        text = client.chat([
            {"role": "system", "content": "严格JSON输出，顶层对象包含items，items为数组，字段如前述。"},
            {"role": "user", "content": str({"items": items})},
        ])
        try:
            data = json.loads(text) if text else {}
            if isinstance(data, list):
                data = {"items": data}
            from seoworkflow.state import ScoredTopicModel
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                parsed_items = []
                for it in data["items"]:
                    try:
                        parsed_items.append(ScoredTopicModel.model_validate(it).model_dump())
                    except Exception:
                        pass
                scored = parsed_items
        except Exception:
            scored = []
    if not scored and items:
        scored = [
            {
                "title": i.get("title"),
                "score_total": 60.0,
                "relevance": 60.0,
                "intent_match": 60.0,
                "monetization": 60.0,
                "brand_fit": 60.0,
                "serp_difficulty": 60.0,
                "recommend_rank": idx + 1,
            }
            for idx, i in enumerate(items[:10])
        ]
    candidates = items
    final_prompt = "你是一名资深SEO内容策略专家，在候选选题与其评分基础上，选择一个最佳选题并给出理由，结构化输出item与reason。"
    final_struct = client.structured_chat([
        {"role": "system", "content": final_prompt},
        {"role": "user", "content": str({"candidates": candidates, "scored": scored})},
    ], FinalChoiceModel)
    if final_struct and final_struct.item:
        final_topic = final_struct.item.model_dump()
    else:
        best = None
        try:
            best = sorted(scored, key=lambda x: -float(x.get("score_total", 0)))[0]
        except Exception:
            best = None
        if best:
            title = best.get("title")
            match = next((c for c in candidates if c.get("title") == title), None)
            final_topic = match or {"title": title, "primary_keyword": state.get("main_keyword")}
        else:
            final_topic = candidates[0] if candidates else {"title": state.get("main_keyword") or "主题"}
    return {"scored_topics": scored, "final_topic": final_topic, "logs": ["n5_选题评估打分与确认"]}


def n6_confirm_topic(state: BlogState) -> BlogState:
    client = get_client()
    candidates = state.get("candidate_topics", [])
    scored = state.get("scored_topics", [])
    prompt = "你是一名资深SEO内容策略专家，在候选选题与其评分基础上，选择一个最佳选题并给出理由，结构化输出item与reason。"
    structured = client.structured_chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str({"candidates": candidates, "scored": scored, "brand": state.get("brand_profile"), "product": state.get("product_info")})},
    ], FinalChoiceModel)
    if structured and structured.item:
        final_topic = structured.item.model_dump()
    else:
        best = None
        try:
            best = sorted(scored, key=lambda x: -float(x.get("score_total", 0)))[0]
        except Exception:
            best = None
        final_topic = None
        if best:
            title = best.get("title")
            match = next((c for c in candidates if c.get("title") == title), None)
            final_topic = match or {"title": title, "primary_keyword": state.get("main_keyword")}
        else:
            final_topic = candidates[0] if candidates else {"title": state.get("main_keyword") or "主题"}
    return {"final_topic": final_topic, "logs": ["n6_本次主题确认"]}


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
    prompt = "你是一名资深SEO内容策略专家，生成SEO写作Brief，结构化输出：goal, audience, outline, word_count, keywords(primary,secondary,long_tail), cta, internal_links, external_links。"
    structured = client.structured_chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str(payload)},
    ], BriefModel)
    brief: Dict[str, Any] = (structured and structured.model_dump()) or {}
    if not brief:
        brief = {
            "goal": "提升关键词排名",
            "audience": "目标读者",
            "outline": ["引言", "主体H2", "结论"],
            "word_count": 1500,
            "keywords": {"primary": [state.get("main_keyword")], "secondary": [], "long_tail": []},
            "cta": "联系我们",
        }
    return {"brief": brief, "logs": ["n7_SEO写作Brief生成"]}


def n8_generate_draft(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    brief = state.get("brief", {})
    prompt = "你是一名资深SEO内容策略专家，根据Brief生成英文完整博客草稿，结构化输出content_md为Markdown文本，可选language。"
    structured = client.structured_chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str(brief)},
    ], DraftModel)
    content_md = (structured and structured.content_md) or None
    return {"draft_en": content_md or "# Draft\n\nPlaceholder.", "logs": ["n8_AI博客初稿生成"]}



def n8b_generate_draft_zh(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    brief = state.get("brief", {})
    prompt = "你是一名资深SEO内容策略专家，根据Brief生成中文完整博客草稿，结构化输出content_md为Markdown文本。"
    structured = client.structured_chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str(brief)},
    ], DraftModel)
    content_md = (structured and structured.content_md) or None
    return {"draft_zh": content_md or "# 草稿\n\n占位内容。", "logs": ["n8b_中文草稿生成"]}


def n9_self_check_and_optimize(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    lang_pref = (state.get("language") or "").lower()
    use_zh = "zh" in lang_pref
    draft = (state.get("draft_zh") if use_zh else state.get("draft_en")) or ""
    prompt_check = "你是一名资深SEO内容策略专家，对照检验标准给出结构化自检报告，列出已满足与不足项。"
    report_struct = client.structured_chat([
        {"role": "system", "content": prompt_check},
        {"role": "user", "content": draft},
    ], SelfCheckReportModel)
    report: Dict[str, Any] = (report_struct and report_struct.model_dump()) or {"met": [], "miss": []}
    prompt_fix = "你是一名资深SEO内容策略专家，根据未达标项优化草稿，结构化输出content_md为优化后的Markdown。"
    optimized_struct = client.structured_chat([
        {"role": "system", "content": prompt_fix},
        {"role": "user", "content": str({"draft": draft, "report": report})},
    ], DraftModel)
    optimized = (optimized_struct and optimized_struct.content_md) or draft
    score = None
    breakdown = {}
    suggest = []
    eval_struct = client.structured_chat([
        {"role": "system", "content": "你是一名资深SEO内容策略专家，为当前文章给出优化得分与维度明细，并提供建议，结构化输出。"},
        {"role": "user", "content": optimized},
    ], EvaluationModel)
    if eval_struct:
        score = eval_struct.score
        breakdown = eval_struct.breakdown.model_dump()
        suggest = eval_struct.suggestions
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
    fix_struct = client.structured_chat([
        {"role": "system", "content": "你是一名资深SEO内容策略专家，根据用户提示对文章进行修改，结构化输出content_md为Markdown。"},
        {"role": "user", "content": str({"draft": draft, "prompt": prompt_user})},
    ], DraftModel)
    fixed = (fix_struct and fix_struct.content_md) or draft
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