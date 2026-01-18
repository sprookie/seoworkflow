from typing import Any, Dict, List, Optional
from typing_extensions import TypedDict, Annotated
from pydantic import BaseModel, Field
from operator import add


def deduplicate_merge(left: Optional[List[str]], right: Optional[List[str]]) -> List[str]:
    if left is None:
        left = []
    if right is None:
        right = []
    
    # Preserve order of left, append non-duplicate items from right
    existing = set(left)
    result = list(left)
    for item in right:
        if item not in existing:
            result.append(item)
            existing.add(item)
    return result


class BlogState(TypedDict, total=False):
    schema_version: int  # P1-2: Schema Versioning (default: 1)
    task_id: str
    app_type: Optional[str]  # "seo_blog" or "linkedin"
    client_id: Optional[str]
    target_url: Optional[str]
    main_keyword: Optional[str]
    country: Optional[str]
    language: Optional[str]
    model_provider: Optional[str]
    product_name: Optional[str]
    product_applications: Optional[List[str]]
    product_highlights: Optional[List[str]]
    product_primary_countries: Optional[List[str]]
    priority: Optional[str]
    brand_profile: Dict[str, Any]
    auto_brand_profile: Optional[bool]
    brand_profile_id: Optional[int]
    product_info: Dict[str, Any]
    product_info_raw: Any
    topic_pool: Dict[str, Any]
    candidate_topics: List[Dict[str, Any]]
    candidate_topics_raw: Any
    scored_topics: List[Dict[str, Any]]
    scored_topics_raw: Any
    final_topic: Dict[str, Any]
    final_topic_raw: Any
    brief: Dict[str, Any]
    brief_raw: Any
    draft_v1: Any
    draft_en: Any
    draft_en_raw: Any
    draft_zh: Any
    draft_zh_raw: Any
    self_check_report: Dict[str, Any]
    self_check_raw: Any
    draft_v2: Any
    draft_v2_raw: Any
    draft_v2_zh: Optional[str]
    draft_v3: Any
    draft_v3_zh: Optional[str]
    auto_generate_images: bool
    reduce_ai_rate: Optional[bool]
    image_prompts: List[str]
    generated_images: List[str]
    final_article: Any
    final_article_zh: Optional[str]
    publish_info: Dict[str, Any]
    bilingual_pairs: List[Dict[str, str]]
    evaluation_score: Optional[float]
    score_breakdown: Dict[str, Any]
    improvement_suggestions: List[str]
    evaluation_raw: Any
    user_revision_prompt: Optional[str]
    logs: Annotated[List[str], deduplicate_merge]
    auto_generate_images: Optional[bool]
    image_prompts: Optional[List[str]]
    generated_images: Optional[List[str]]
    # social_tokens removed for security (P0-1)
    
    # LinkedIn Specific Fields
    linkedin_competitors: Optional[List[str]]  # URLs
    target_audience_persona: Optional[str]
    competitor_insights: Dict[str, Any]
    content_strategy_map: Dict[str, Any]  # N0-A Output
    asset_library: List[Dict[str, Any]]  # N1 Output


class GraphContext(TypedDict, total=False):
    client: Any
    deepseek_api_key: Optional[str]
    deepseek_base_url: Optional[str]
    deepseek_model: Optional[str]


class CandidateTopicModel(BaseModel):
    title: str = Field(description="面向目标读者的中文标题")
    summary: Optional[str] = Field(default=None, description="一句话概述选题内容与价值")
    highlights: List[str] = Field(default_factory=list, description="与产品或方案相关的亮点")
    suggestions: List[str] = Field(default_factory=list, description="内容写作建议与角度提示")
    primary_keyword: Optional[str] = Field(default=None, description="主要目标关键词")
    secondary_keywords: List[str] = Field(default_factory=list, description="次级关键词列表")
    long_tail_keywords: List[str] = Field(default_factory=list, description="长尾关键词列表")
    product_links: List[str] = Field(default_factory=list, description="与产品相关的链接")
    intent: Optional[str] = Field(default=None, description="搜索意图，如信息、交易、导航")
    audience: Optional[str] = Field(default=None, description="目标读者类型")


class CandidateListModel(BaseModel):
    items: List[CandidateTopicModel] = Field(description="候选选题列表，最多10项")


class ProductInfoModel(BaseModel):
    page_title: Optional[str] = Field(default=None, description="页面标题或建议的H1")
    meta_description: Optional[str] = Field(default=None, description="页面描述或建议的Meta Description")
    h1: Optional[str] = Field(default=None, description="主标题H1")
    h2_list: List[str] = Field(default_factory=list, description="页面或建议的H2列表")
    primary_keywords: List[str] = Field(default_factory=list, description="主要关键词")
    secondary_keywords: List[str] = Field(default_factory=list, description="次级关键词")
    long_tail_keywords: List[str] = Field(default_factory=list, description="长尾关键词")


class ScoredTopicModel(BaseModel):
    title: str = Field(description="候选选题标题")
    relevance: float = Field(description="主题与品牌/产品的相关性(0-100)")
    intent_match: float = Field(description="与目标搜索意图的匹配度(0-100)")
    monetization: float = Field(description="商业转化潜力(0-100)")
    brand_fit: float = Field(description="品牌调性与核心价值的契合度(0-100)")
    serp_difficulty: float = Field(description="SERP竞争难度(0-100，值越高越难)")
    score_total: float = Field(description="综合得分(0-100)")
    recommend_rank: int = Field(description="推荐排序(1为最高)")


class ScoreListModel(BaseModel):
    items: List[ScoredTopicModel] = Field(description="打分后的选题列表")


class FinalChoiceModel(BaseModel):
    item: CandidateTopicModel = Field(description="最终选择的最佳选题")
    reason: str = Field(description="选择该选题的理由与依据")


class ScoreAndChoiceModel(BaseModel):
    items: List[ScoredTopicModel] = Field(description="打分后的选题列表")
    final_topic: CandidateTopicModel = Field(description="最高分或综合最优的选题")
    reason: str = Field(description="选择该选题的依据")


class BriefKeywordsModel(BaseModel):
    primary: List[str] = Field(default_factory=list, description="主要关键词")
    secondary: List[str] = Field(default_factory=list, description="次级关键词")
    long_tail: List[str] = Field(default_factory=list, description="长尾关键词")


class BriefModel(BaseModel):
    goal: str = Field(description="本次内容的目标")
    audience: str = Field(description="目标读者")
    outline: List[str] = Field(default_factory=list, description="章节标题列表")
    word_count: int = Field(description="建议字数")
    keywords: BriefKeywordsModel = Field(description="关键词结构化集合")
    cta: str = Field(description="行动召唤文案")
    internal_links: List[str] = Field(default_factory=list, description="内部链接列表")
    external_links: List[str] = Field(default_factory=list, description="外部链接列表")


class DraftModel(BaseModel):
    content_md: str = Field(description="Markdown格式的文章内容")
    language: Optional[str] = Field(default=None, description="内容语言标识")


class SelfCheckReportModel(BaseModel):
    met: List[str] = Field(default_factory=list, description="已满足的要求")
    miss: List[str] = Field(default_factory=list, description="未满足的要求")


class EvaluationBreakdownModel(BaseModel):
    content_quality: float = Field(description="内容质量(0-100)")
    keyword_optimization: float = Field(description="关键词优化程度(0-100)")
    structure_technical_seo: float = Field(description="结构与技术SEO(0-100)")
    user_experience: float = Field(description="用户体验(0-100)")


class EvaluationModel(BaseModel):
    score: float = Field(description="综合评分(0-100)")
    breakdown: EvaluationBreakdownModel = Field(description="各维度评分明细")
    suggestions: List[str] = Field(default_factory=list, description="优化建议列表")
