EXPAND_KEYWORDS_PROMPT = (
    "你是资深SEO助手。给定一个短尾关键词，扩展20-40个长尾与场景化搜索词，"
    "要求覆盖不同用户画像与使用场景，输出为 JSON 数组，每个元素仅为字符串。关键词：{keyword}"
)

CLASSIFY_INTENT_PROMPT = (
    "你是搜索意图分析助手。将关键词按意图分类为'信息型'/'商业型'/'交易型'之一，"
    "并给出一句解释。请仅输出一个 JSON 对象，如：{\"intent\": \"信息型\", \"reason\": \"...\"}。关键词：{keyword}"
)

SUMMARIZE_SERP_SKELETON_PROMPT = (
    "你将看到来自若干竞争页面的标题与主要段落。请总结为文章骨架，包括 H2/H3 结构与 FAQ。"
    "输出 JSON，字段：headings(数组，含层级与标题)、faq(数组，问答对)。\n\n竞争文本：\n{serp_text}"
)

OUTLINE_FROM_KEYWORDS_PROMPT = (
    "基于关键词与竞争者骨架，生成优化后的文章大纲，包含 H2/H3 和每节重点要点(数组)。"
    "输出 JSON，字段：headings(数组对象：level,title,bullets[])。\n关键词：{keyword}\n骨架：{skeleton_json}"
)

ARTICLE_DRAFT_PROMPT_A = (
    "根据大纲撰写中文长文，风格A：详尽科普、结构清晰、涵盖所有要点，避免空话。"
    "请给出可发布的 HTML 片段(仅<article>内部内容)，适当加入列表与小结。\n大纲：{outline_json}"
)

ARTICLE_DRAFT_PROMPT_B = (
    "根据大纲撰写中文长文，风格B：以场景与案例驱动，语言更口语化，适度加入建议框。"
    "请给出可发布的 HTML 片段(仅<article>内部内容)。\n大纲：{outline_json}"
)

META_GENERATION_PROMPT = (
    "为本文生成SEO元信息：Title、Meta Description、OG标题/描述、FAQ Schema(JSON-LD)。"
    "输入：关键词：{keyword}；大纲：{outline_json}；正文片段：{snippet}\n"
    "输出 JSON：{\"title\":..., \"description\":..., \"og\":{\"title\":...,\"description\":...}, \"faq_schema\":{...}}"
)