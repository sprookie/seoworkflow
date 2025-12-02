from typing import Any, Dict, List

def get_scoring_criteria() -> List[Dict[str, Any]]:
    """
    返回选题评分标准配置。
    """
    return [
        {
            "dimension": "关键词搜索量 & 潜在流量 (Search Volume & Traffic Potential)",
            "weight": "25% (High Priority)",
            "description": "这个主题有没有足够的搜索需求？",
            "criteria": "主关键词搜索量≥目标基线（如100+/月）/可扩展长尾词/关键词趋势稳定或上升"
        },
        {
            "dimension": "搜索意图匹配度 (Search Intent Match)",
            "weight": "15%",
            "description": "这个选题是否能满足用户真正想要的？",
            "criteria": "明确对应搜索意图（信息型 / 商业型 / 交易型），与用户问题或需求紧密相关，标题语义清晰、无歧义"
        },
        {
            "dimension": "品牌相关性 (Brand Relevance)",
            "weight": "15%",
            "description": "内容能否与客户产品/服务产生自然关联？",
            "criteria": "主题与品牌主营业务直接关联/能自然引入产品或解决方案/不偏离品牌定位或语调"
        },
        {
            "dimension": "SEO竞争程度 (Keyword Difficulty)",
            "weight": "10%",
            "description": "排名是否有机会？竞争是否过高？",
            "criteria": "KD≤30（中低竞争）为理想，现有域名权重是否足以竞争首页，SERP前10是否有内容空白"
        },
        {
            "dimension": "转化潜力 (Conversion Potential)",
            "weight": "10%",
            "description": "是否能带来潜在销售/咨询/引流？",
            "criteria": "文章中能自然嵌入产品CTA或内链，目标关键词具备商业或决策意图，读者群体与目标客户重合"
        },
        {
            "dimension": "内容差异化空间 (Differentiation)",
            "weight": "10%",
            "description": "是否有新角度、案例、独家数据？",
            "criteria": "能提供独到观点、趋势或实操方法，与SERP前10内容不同（AI可辅助对比）"
        },
        {
            "dimension": "本地化与市场契合度 (Localization & Market Fit)",
            "weight": "5%",
            "description": "是否符合主推国家/地区的语言和痛点？",
            "criteria": "用词、案例、法规符合目标国家，满足当地文化与需求（例如：英式/美式/行业差异）"
        },
        {
            "dimension": "内容深度与可执行性 (Depth & Actionability)",
            "weight": "5%",
            "description": "这个题能写出“干货”吗？有足够信息支持吗？",
            "criteria": "资料可查、内容可扩展/主题足够具体，不会太空或太窄"
        },
        {
            "dimension": "话题时效性 / 趋势热度 (Timeliness & Trends)",
            "weight": "3%",
            "description": "这个话题是否符合当前趋势或新技术？",
            "criteria": "有近期搜索上升趋势或行业新闻关联，与年度、季节、政策热点相关"
        },
        {
            "dimension": "内部链接价值 (Internal Linking Value)",
            "weight": "2%",
            "description": "能否增强网站结构权重？",
            "criteria": "可与现有博客或产品页互链，有助于主题集群的SEO建设"
        }
    ]
