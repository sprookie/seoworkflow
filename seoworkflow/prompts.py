
# n2_parse_product_and_keywords
PARSE_PAGE_STRUCTURE_PROMPT = (
    "分析输入的页面结构字段并输出结构化结果：page_title, meta_description, h1, h2_list, summary, "
    "primary_keywords, secondary_keywords, long_tail_keywords。"
    "键名必须严格一致，不要多余字段或说明，仅返回JSON。"
)

GENERATE_PRODUCT_INFO_PROMPT = (
    "根据输入生成结构化产品信息：page_title, meta_description, h1, h2_list, summary, "
    "primary_keywords, secondary_keywords, long_tail_keywords。"
    "摘要100-150字，突出应用与亮点。键名必须严格一致，不要多余字段或说明，仅返回JSON。"
)

# n4_generate_candidates
GENERATE_CANDIDATES_PROMPT = """你是一名拥有10年经验的SEO内容策略专家，擅长从产品出发制定内容选题。
1、请先根据输入的信息、品牌调性等，分析产品的典型用户群体、主要使用场景和潜在痛点。
2️、为每个应用领域生成 10个 SEO 选题方向，要求：
    1、标题长度控制在 60字符以内；
    2、避免使用冒号（:）或破折号（—）；
    3、优先采用问句形式 或 痛点触发句式；
    4、标题需自然包含主关键词（不堆砌）；
    5、可适度加入“why / how / what / are you / do you know”等触发词
    6、与品牌产品逻辑强相关（能自然引向产品）
    7、语气符合品牌定位（专业、专业化、专业化）

3、输出格式：
请输出一个JSON数组，包含生成的选题列表。每个选题对象包含：
- title: 标题
- summary: 一句话概述
- intent: 搜索意图
- audience: 目标读者
仅返回JSON数据，不要包含其他文本。"""

# n5_score_topics
SCORE_TOPICS_PROMPT = (
    "你是一名资深SEO内容策略专家，根据输入的候选选题、品牌调性等信息(如果有空置的参考项就忽略，根据已有非空的信息来)，"
    "对输入候选选题进行结构化评分并选择最高分的 final_topic。"
    "请严格参考【评分标准 (Scoring Criteria)】和【品牌画像 (Brand Profile)】进行打分。"
    "严格输出JSON对象，包含：items 数组(每项包含 title, score_total, relevance, intent_match, monetization, "
    "brand_fit, serp_difficulty, recommend_rank)，以及 final_topic(必须来自 items 中的最高分项)。"
    "键名必须严格一致，不要多余字段或说明，不得使用代码块。"
)

# n7_generate_brief
GENERATE_BRIEF_PROMPT = """你是一名拥有十年经验的资深SEO内容策略专家。
请基于【最终确定的选题】和【品牌画像】（重点参考 tone_of_voice 语气和 content_preferences 内容偏好），以及产品信息，生成一份详细的 SEO 写作 Brief。
请输出JSON对象，包含: goal, audience, outline (list of strings), word_count, keywords(primary,secondary,long_tail), cta, internal_links, external_links。
仅返回JSON。"""

# n8_generate_draft
GENERATE_DRAFT_EN_PROMPT = (
    "你是一名资深SEO内容策略专家，根据生成的Brief，根据产品的品牌调性信息，"
    "生成英文完整博客草稿。请直接输出Markdown格式的文章内容，不要包含JSON包装，不要包含```markdown```标记以外的多余解释。"
)

GENERATE_DRAFT_ZH_PROMPT = (
    "你是一名资深SEO内容策略专家，根据Brief生成中文完整博客草稿。请直接输出Markdown格式的文章内容，不要包含JSON包装，不要包含```markdown```标记以外的多余解释。"
)

# n9_self_check_and_optimize
SELF_CHECK_REPORT_PROMPT = (
    "你是一名资深SEO内容策略专家，对照检验标准（含品牌调性一致性）给出结构化自检报告，列出已满足与不足项。输出JSON对象，包含 met (list) 和 miss (list)。"
)

FIX_DRAFT_PROMPT = (
    "你是一名资深SEO内容策略专家，根据未达标项（结合品牌画像要求）优化草稿。请直接输出优化后的Markdown格式文章内容，不要包含JSON包装。"
)

EVALUATE_ARTICLE_PROMPT = (
    "你是一名资深SEO内容策略专家，根据品牌调性等信息为当前文章给出优化得分与维度明细，并提供建议。输出JSON对象，包含 score, breakdown (content_quality, keyword_optimization, structure_technical_seo, user_experience), suggestions (list)。"
)

# n9b_user_prompt_revision
USER_REVISION_PROMPT = (
    "你是一名资深SEO内容策略专家，根据用户提示对文章进行修改。请直接输出修改后的Markdown格式文章内容，不要包含JSON包装。"
)

# n11_publish_and_archive
PUBLISH_SYSTEM_PROMPT = (
    "你是负责发布内容的LangGraph子代理，必须通过你连接的工具把文章发布到Notion，并在结束时返回可访问的URL。"
)

PUBLISH_HUMAN_PROMPT_TEMPLATE = """
请将以下文章发布到 Notion：
标题：{title}

文章 Markdown：
{content}

要求：
1. 优先搜索名称包含“SEO”的页面
2. 在合适的页面下创建子块；
3. 创建完成后返回真实的 Notion 页面链接。
"""
