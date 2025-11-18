from typing import Any, Dict, List, Optional
from typing_extensions import TypedDict, Annotated
from operator import add


class BlogState(TypedDict, total=False):
    task_id: str
    client_id: Optional[str]
    target_url: Optional[str]
    main_keyword: Optional[str]
    country: Optional[str]
    language: Optional[str]
    product_name: Optional[str]
    product_applications: Optional[List[str]]
    product_highlights: Optional[List[str]]
    product_primary_countries: Optional[List[str]]
    priority: Optional[str]
    brand_profile: Dict[str, Any]
    product_info: Dict[str, Any]
    topic_pool: Dict[str, Any]
    candidate_topics: List[Dict[str, Any]]
    scored_topics: List[Dict[str, Any]]
    final_topic: Dict[str, Any]
    brief: Dict[str, Any]
    draft_v1: Any
    self_check_report: Dict[str, Any]
    draft_v2: Any
    draft_v3: Any
    final_article: Any
    publish_info: Dict[str, Any]
    bilingual_pairs: List[Dict[str, str]]
    evaluation_score: Optional[float]
    score_breakdown: Dict[str, Any]
    improvement_suggestions: List[str]
    user_revision_prompt: Optional[str]
    logs: Annotated[List[str], add]


class GraphContext(TypedDict, total=False):
    client: Any
    deepseek_api_key: Optional[str]
    deepseek_base_url: Optional[str]
    deepseek_model: Optional[str]