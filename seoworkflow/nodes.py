import uuid
from typing import Any, Dict, List, Optional

from seoworkflow.state import BlogState, GraphContext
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
        summary_src = {
            "title": parsed.get("page_title"),
            "meta": parsed.get("meta_description"),
            "h1": parsed.get("h1"),
            "h2": parsed.get("h2_list"),
        }
        gen = client.chat([
            {"role": "system", "content": "你是一名资深SEO内容策略专家，根据页面结构信息生成seo博客简短的页面文案摘要，50-100字。"},
            {"role": "user", "content": str(summary_src)},
        ])
        parsed["summary"] = parsed.get("summary") or (gen or None)
        info = parsed
    else:
        payload = {
            "product_name": product_name,
            "main_keyword": main_keyword,
            "applications": state.get("product_applications") or [],
            "highlights": state.get("product_highlights") or [],
            "countries": state.get("product_primary_countries") or [],
        }
        gen = client.chat([
            {"role": "system", "content": "你是一名资深SEO内容策略专家，结合品牌画像、产品信息根据输入生成一个seo博客简短的产品简介草稿，100-150字，突出应用与亮点。"},
            {"role": "user", "content": str(payload)},
        ])
        info = {
            "page_title": None,
            "meta_description": None,
            "h1": None,
            "h2_list": [],
            "summary": gen,
        }
    return {"product_info": info, "logs": [f"n2_产品关键词解析{gen or ''}"]}


def n3_fetch_industry_competitor_topics(state: BlogState) -> BlogState:
    keyword = state.get("main_keyword") or (state.get("product_info", {}).get("summary") or "")
    country = state.get("country") or ""
    language = state.get("language") or ""
    topic_pool = build_topic_pool(keyword, country, language)
    return {"topic_pool": topic_pool, "logs": ["n3_行业竞品话题抓取"]}


def n4_generate_candidates(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    prompt = (
        "你是一名资深SEO内容策略专家。结合品牌画像、产品信息与话题池，生成最多10个候选选题，输出JSON数组，每项包含title, summary, highlights, suggestions, primary_keyword, secondary_keywords, long_tail_keywords, product_links, intent, audience。"
    )
    brand = state.get("brand_profile", {})
    prod = state.get("product_info", {})
    topic_pool = state.get("topic_pool", {})
    content = client.chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str({"brand": brand, "product": prod, "topics": topic_pool})},
    ])
    candidates: List[Dict[str, Any]] = []
    if content:
        try:
            import json
            candidates = json.loads(content)
        except Exception:
            candidates = []
    if not candidates:
        candidates = [
            {
                "title": f"{(state.get('main_keyword') or '主题')}指南 {i+1}",
                "summary": (prod.get("summary") if isinstance(prod, dict) else None),
                "highlights": state.get("product_highlights") or [],
                "suggestions": [],
                "primary_keyword": state.get("main_keyword"),
                "secondary_keywords": [],
                "long_tail_keywords": [],
                "product_links": [state.get("target_url")] if state.get("target_url") else [],
                "intent": "信息",
                "audience": "潜在客户",
            }
            for i in range(10)
        ]
    return {"candidate_topics": candidates, "logs": ["n4_选题生成"]}


def n5_score_topics(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    items = state.get("candidate_topics", [])
    prompt = (
        "根据选题标准为每个选题打分，返回JSON数组，每项包含title、score_total、scores(relevance,intent_match,monetization,brand_fit,serp_difficulty)、recommend_rank。"
    )
    content = client.chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str({"items": items})},
    ])
    scored: List[Dict[str, Any]] = []
    if content:
        try:
            import json
            scored = json.loads(content)
        except Exception:
            scored = []
    if not scored:
        scored = [
            {"title": i.get("title"), "score_total": 80 - idx, "scores": {"relevance": 20, "intent": 20, "monetization": 20, "brand_fit": 20}, "recommend_rank": idx + 1}
            for idx, i in enumerate(items[:10])
        ]
    return {"scored_topics": scored, "logs": ["n5_选题评估打分"]}


def n6_confirm_topic(state: BlogState) -> BlogState:
    scored = state.get("scored_topics", [])
    final_item = sorted(scored, key=lambda x: -x.get("score_total", 0))[0] if scored else None
    final_topic = final_item or {"title": (state.get("candidate_topics", [{}])[0].get("title") if state.get("candidate_topics") else ""), "main_keyword": state.get("main_keyword")}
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
    prompt = "生成SEO写作Brief，JSON包含goal, audience, outline(H1/H2/H3), word_count, keywords(primary,secondary,long_tail), cta, internal_links, external_links."
    content = client.chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str(payload)},
    ])
    brief: Dict[str, Any] = {}
    if content:
        try:
            import json
            brief = json.loads(content)
        except Exception:
            brief = {}
    if not brief:
        brief = {
            "goal": "提升关键词排名",
            "audience": "目标读者",
            "outline": ["引言", "主体H2", "结论"],
            "word_count": 1500,
            "keywords": [state.get("main_keyword")],
            "cta": "联系我们",
        }
    return {"brief": brief, "logs": ["n7_SEO写作Brief生成"]}


def n8_generate_draft(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    brief = state.get("brief", {})
    prompt = "根据Brief生成英文完整博客草稿，Markdown输出，段落清晰、句子简洁。"
    content = client.chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": str(brief)},
    ])
    return {"draft_v1": content or "# 草稿\n\n段落占位。", "logs": ["n8_AI博客初稿生成"]}



def n8b_bilingual_translate(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    draft = state.get("draft_v1") or ""
    prompt = "将英文内容逐句翻译为中文，输出JSON数组，每项包含 en, zh，保持顺序一致。"
    content = client.chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": draft},
    ])
    pairs: List[Dict[str, str]] = []
    if content:
        try:
            import json
            pairs = json.loads(content)
        except Exception:
            pairs = []
    if not pairs:
        sents = [s.strip() for s in draft.split("\n") if s.strip()]
        pairs = [{"en": s, "zh": s} for s in sents]
    return {"bilingual_pairs": pairs, "logs": ["n8b_逐句中英翻译"]}


def n9_self_check_and_optimize(state: BlogState, runtime) -> BlogState:
    client = _get_client(runtime)
    draft = state.get("draft_v1") or ""
    prompt_check = "对照检验标准给出JSON自检报告，列出已满足与不足项。"
    report_text = client.chat([
        {"role": "system", "content": prompt_check},
        {"role": "user", "content": draft},
    ])
    report: Dict[str, Any] = {}
    if report_text:
        try:
            import json
            report = json.loads(report_text)
        except Exception:
            report = {"met": [], "miss": []}
    prompt_fix = "根据未达标项优化草稿，返回Markdown。"
    optimized = client.chat([
        {"role": "system", "content": prompt_fix},
        {"role": "user", "content": str({"draft": draft, "report": report})},
    ])
    score = None
    breakdown = {}
    suggest = []
    try:
        score_prompt = "为当前文章给出优化得分(0-100)与维度明细JSON：content_quality, keyword_optimization, structure_technical_seo, user_experience，并给出提升建议列表。"
        score_text = client.chat([
            {"role": "system", "content": score_prompt},
            {"role": "user", "content": optimized or draft},
        ])
        if score_text:
            import json
            data = json.loads(score_text)
            score = data.get("score")
            breakdown = data.get("breakdown") or {}
            suggest = data.get("suggestions") or []
    except Exception:
        pass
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
    draft = state.get("draft_v2") or state.get("draft_v1") or ""
    prompt_user = state.get("user_revision_prompt")
    if not prompt_user:
        return {"draft_v3": draft, "logs": ["n9b_用户提示二次修改"]}
    fix_text = client.chat([
        {"role": "system", "content": "根据用户提示对文章进行修改，返回Markdown。"},
        {"role": "user", "content": str({"draft": draft, "prompt": prompt_user})},
    ])
    pairs = state.get("bilingual_pairs") or []
    trans_text = client.chat([
        {"role": "system", "content": "将英文内容逐句翻译为中文，输出JSON数组，每项包含 en, zh。"},
        {"role": "user", "content": fix_text or draft},
    ])
    try:
        import json
        if trans_text:
            pairs = json.loads(trans_text)
    except Exception:
        pass
    return {"draft_v3": fix_text or draft, "bilingual_pairs": pairs, "logs": ["n9b_用户提示二次修改"]}


def n10_human_edit_and_confirm(state: BlogState) -> BlogState:
    final_article = state.get("draft_v3") or state.get("draft_v2") or state.get("draft_v1")
    return {"final_article": final_article, "logs": ["n10_人工编辑客户确认"]}


def n11_publish_and_archive(state: BlogState) -> BlogState:
    title = (state.get("final_topic") or {}).get("title") or "article"
    import re
    slug = re.sub(r"[^a-z0-9-]", "", re.sub(r"\s+", "-", title.lower()))
    url = f"https://example.com/blog/{slug}"
    return {"publish_info": {"url": url, "slug": slug}, "logs": ["n11_发布归档"]}