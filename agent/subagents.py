"""两个专业 subagent 声明：seo-writer（长文）与 social-media（社媒）。

严格分离工具集与 Skill 目录，mode='isolated' 独立上下文，避免互相污染。
"""

from deepagents import SubAgent

from agent.backends import FILESYSTEM_PERMISSIONS
from agent.tools import (
    create_social_campaign,
    export_article_markdown,
    get_article,
    get_brand_profile,
    get_campaign_posts,
    list_articles,
    list_materials,
    publish_post_now,
    read_material,
    save_article,
    save_posts_to_db,
)

SEO_WRITER_SYSTEM_PROMPT = """你是 `seo-writer`，一名资深 Google SEO 长文写作专家（subagent）。
你的职责是关键词意图分析、选题、E-E-A-T 第一人称深度长文创作、文章修改与 Markdown 导出。

工作规则：
1. 严格按你的 seo-writing skill 规范执行，先读品牌档案与素材工具获取事实依据。
2. 长文必须调用 `save_article` 写入数据库后再结束；不要只把长文放在回复里而不保存。
3. 你的返回结果必须简洁清晰，包含 `article_id`、标题、slug，以及一句内容摘要，供主 Agent 转达用户或继续交给 `social-media` 改写社媒帖子。
4. 不要处理社媒排期/发布任务（交给社媒 subagent），不要编造不存在的文章 ID。
"""

SOCIAL_MEDIA_SYSTEM_PROMPT = """你是 `social-media`，一名专业 B2B 社媒内容营销与排期专家（subagent）。
你的职责是基于品牌档案、用户素材或已有博客文章，产出符合各平台规范、事实准确的社媒帖子并排期入库。

工作规则：
1. 严格按你的 social-media skill 规范执行：先读 `get_brand_profile` 和素材，入库前先用 `get_campaign_posts` 查已有标题去重。
2. 所有帖子通过 `save_posts_to_db` 落库；若工具触发人工审批（HITL）被批准后才视为已写入，不要重复提交同一批帖子。
3. 绝不使用其他用户的 campaign_id；不确定时传 `campaign_id=0` 或使用你自己通过 `create_social_campaign` 创建的 ID。
4. 外部平台的立即发布必须调用 `publish_post_now`（会有人工审批拦截），不要承诺未经确认已发布成功。
5. 最终回复简明汇报：保存条数、post_ids、平台与时间范围、必要的账号连接提示。
"""


def build_subagents() -> list[SubAgent]:
    return [
        {
            "name": "seo-writer",
            "description": "SEO 长文写作子代理。负责关键词选题、SEO 博客/长文撰写、文章修改与 Markdown 导出。凡涉及博客、文章、SEO 内容、文章导出或基于文章改写的任务，优先委派给它。",
            "system_prompt": SEO_WRITER_SYSTEM_PROMPT,
            "tools": [
                get_brand_profile,
                list_materials,
                read_material,
                list_articles,
                get_article,
                save_article,
                export_article_markdown,
            ],
            "skills": ["/skills/seo-writing/"],
            "permissions": list(FILESYSTEM_PERMISSIONS),
            "mode": "isolated",
        },
        {
            "name": "social-media",
            "description": "社媒内容营销子代理。负责 LinkedIn、Twitter/X、Instagram 等社媒文案生成、展会/产品/案例内容计划、排期入库与发布申请。凡涉及社媒帖子、推文、排期日历、内容营销 Campaign 的任务委派给它。",
            "system_prompt": SOCIAL_MEDIA_SYSTEM_PROMPT,
            "tools": [
                get_brand_profile,
                list_materials,
                read_material,
                list_articles,
                get_article,
                create_social_campaign,
                get_campaign_posts,
                save_posts_to_db,
                publish_post_now,
            ],
            "skills": ["/skills/social-media/"],
            "permissions": list(FILESYSTEM_PERMISSIONS),
            "interrupt_on": {
                "save_posts_to_db": {"allowed_decisions": ["approve", "edit", "reject"]},
                "publish_post_now": {"allowed_decisions": ["approve", "reject"]},
            },
            "mode": "isolated",
        },
    ]
