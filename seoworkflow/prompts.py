
# --- Blog Prompts ---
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

BRAND_PROFILE_ANALYZE_PROMPT = (
    "你是一名资深品牌策略与内容运营专家。"
    "请基于输入的产品名称(product_name)、核心关键词(main_keyword)、可选的品牌线索(brand_seed)，"
    "自动生成一份可用于内容生产的品牌画像(JSON)。"
    "输出必须是一个JSON对象，且仅包含以下键："
    "brand_name, positioning, tone_of_voice, language_style, brand_values, target_audience, content_preferences。"
    "其中：brand_values 为字符串数组；content_preferences 为字符串数组；target_audience 为对象，包含 client_type, personas(字符串数组), geo_lang。"
    "如果 brand_seed 中有明确字段，请在不冲突的前提下吸收并保持一致。"
    "不要输出任何额外解释、不要使用代码块。"
)

# n4_generate_candidates
GENERATE_CANDIDATES_PROMPT = """你是一名拥有10年经验的SEO内容策略专家，擅长从产品出发制定内容选题。
1、请先根据输入的信息、品牌调性等，分析产品的典型用户群体、主要使用场景和潜在痛点。
2️、生成 5个 SEO 选题方向，要求：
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
ARTICLE_OPTIMIZATION_PROMPT = """你是一名资深SEO内容策略专家。
请根据输入的草稿，按照以下要求进行优化：
1. **品牌一致性**：根据【品牌画像】调整内容语气和风格。
2. **合规性检查**：确保内容符合【审核标准】中的各项指标。
3. **参考优化**：参考【参考文章】优化文章结构和信息密度。
请直接输出优化后的Markdown格式文章内容，不要包含JSON包装，不要包含```markdown```标记以外的多余解释。"""

AI_PARAPHRASING_PROMPT = """你是一名资深SEO内容编辑。
请对输入的文章进行重写和重构，以确保低ai生成内容比例（不超过30%）。
处理要求：
1. 保持文章原始语义，避免改变原意。
2. 优化句子长度和段落分布，提高可读性。
3. 根据目标受众调整语言风格，符合品牌定位。
质量要求：
- 输出内容必须通过ai生成内容比例检测（低于30%）。
- 保持专业性和可读性。
请直接输出重构后的Markdown格式文章内容，不要包含JSON包装，不要包含```markdown```标记以外的多余解释。"""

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

# --- LinkedIn Prompts ---

LINKEDIN_STRATEGIC_RECON_PROMPT = """你是一名LinkedIn营销战略专家。
分析输入的竞品LinkedIn主页URL、核心关键词和目标客户画像。
核心处理：
1. 分析竞品内容发布频率、时间规律。
2. 识别高互动内容主题和视觉偏好（图文/视频/文档）。
3. 提取评论区高频问题与关键词。
输出一个结构化的“LinkedIn竞品内容作战地图” (JSON)，包含：
- competitor_analysis: 竞品分析详情
- opportunity_quadrant: 差异化机会象限 (High Value/Low Competition)
- content_heatmap: 内容格式效果热力图
- trend_timeline: 行业话题热度时间轴
- key_differentiators: 至少3个清晰的差异化切入点
仅返回JSON数据。"""

LINKEDIN_ASSET_CLASSIFICATION_PROMPT = """你是一名LinkedIn内容运营专家。
对输入的品牌素材进行打标签和分类。
核心处理：
1. 识别素材优势点（成本/效率/质量/服务）。
2. 识别证据类型（数据/案例/证书/客户证言）。
3. 竞争对比价值（针对竞品弱点）。
4. 适合的内容格式（图文/视频/案例研究）。
输出结构化分类结果 (JSON)，包含：
- assets: 列表，每项包含 file_name, tags, competitive_advantage, recommended_format。
仅返回JSON数据。"""

LINKEDIN_INDUSTRY_INSIGHT_PROMPT = """你是一名行业洞察分析师。
基于分类标签、竞品数据和行业报告，生成“话题竞争分析简报”。
核心处理：
1. 生成“竞品-我⽅”对⽐洞察。
2. 识别竞品薄弱环节或未覆盖点。
3. 提炼我方独特价值主张。
4. 风险提示（避免同质化）。
输出简报 (JSON)，包含：
- comparison_insights: 对比洞察
- unique_value_props: 独特价值主张建议
- industry_data_points: 可引用的行业数据点
- risk_warnings: 风险提示
- differentiation_angles: 至少2个差异化论述方向
仅返回JSON数据。"""

LINKEDIN_GENERATE_CANDIDATES_PROMPT = """你是一名LinkedIn内容创作专家。
基于话题竞争分析简报、素材库和历史高互动模式，生成 10条 LinkedIn 内容选题。
每条选题必须包含：
- title: 吸引人的标题（3个变体）
- summary: 内容概要（150字以内）
- differentiation: 竞争力分析（与竞品对比的差异化点）
- format: 推荐内容格式及理由
- asset_requirements: 所需素材清单（从素材库匹配）
输出一个JSON数组，包含10个选题对象。仅返回JSON数据。"""

LINKEDIN_SCORE_TOPICS_PROMPT = """你是一名LinkedIn内容策略专家。
对输入的10条选题进行评分（100分制）。
评分维度：
1. 竞争差异化指数 (30分)
2. 品牌战略契合度 (25分)
3. 素材支撑完整度 (20分)
4. 互动潜力预测 (15分)
5. 生产可行性 (10分)
输出 Top 5 选题及其详细评分卡 (JSON)。
结构包含：
- items: Top 5 选题列表，每项包含 title, score_breakdown (各维度得分), total_score, recommend_reason (为什么胜出)。
仅返回JSON数据。"""

LINKEDIN_GENERATE_BRIEF_PROMPT = """你是一名LinkedIn内容策划。
基于确认的选题，生成结构化创作指南 (Brief)。
包含：
1. 竞争上下文（重申差异化要点）。
2. 目标受众具体角色画像（如“制造业CTO”）。
3. 核心信息层级（主要信息 -> 支撑点 -> 证据）。
4. 内容结构模板（基于类型的已验证结构）。
5. 素材调用指令。
6. 优化检查清单。
输出 JSON 对象。仅返回JSON数据。"""

LINKEDIN_GENERATE_DRAFT_PROMPT = """你是一名LinkedIn资深文案。
根据Brief生成完整文案。
核心处理：
1. 选择最合适的语言模型风格。
2. 按结构生成完整文案。
3. 自动生成 3个 Hook 变体。
4. 建议 5个 相关话题标签。
5. 输出配图/视频制作需求说明。
输出 JSON 对象，包含：
- draft_content: 文案初稿（含Hook、正文、CTA）
- visual_requirements: 视觉需求文档
- hashtags: 话题标签列表
仅返回JSON数据。"""

LINKEDIN_OPTIMIZE_PROMPT = """你是一名LinkedIn内容优化师。
对文案初稿进行平台优化。
核心处理：
1. 段落拆分（每段2-3行）。
2. 重点加粗（关键数据/主张）。
3. 添加相关 emoji 增强可读性。
4. 风格统一（语气一致性、专业术语）。
5. 优化 CTA 清晰度。
直接输出优化后的文案内容 (Markdown)，不要包含JSON包装。"""

# n9c_auto_generate_images
ANALYZE_IMAGES_PROMPT = """你是一名资深内容视觉总监。
请分析这篇博客文章，构思 2 张配图的提示词。
这些图片应该有助于说明文章的核心观点，或者增加文章的吸引力。
输出一个JSON数组，每个元素是一个字符串（即英文Image Prompt）。
提示词要求：
1. 英文描述，画面感强。
2. 包含风格描述（如 "photorealistic", "illustration style", "minimalist" 等，需符合品牌调性）。
3. 避免包含文字（unless specifically needed for diagrams）。
仅返回JSON数组。"""
