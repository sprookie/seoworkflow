from typing import Any, Dict, List, Optional
from typing_extensions import TypedDict, Annotated
from pydantic import BaseModel, Field
from operator import add


def deduplicate_merge(left: Optional[List[str]], right: Optional[List[str]]) -> List[str]:
    if left is None:
        left = []
    if right is None:
        right = []
    
    existing = set(left)
    result = list(left)
    for item in right:
        if item not in existing:
            result.append(item)
            existing.add(item)
    return result


class BlogState(TypedDict, total=False):
    schema_version: int
    task_id: str
    client_id: Optional[str]
    user_id: Optional[int]
    organization_id: Optional[int]
    main_keyword: Optional[str]
    country: Optional[str]
    language: Optional[str]
    model_provider: Optional[str]
    product_name: Optional[str]
    priority: Optional[str]
    candidate_topics: List[Dict[str, Any]]
    candidate_topics_raw: Any
    final_topic: Dict[str, Any]
    draft_en: Optional[str]
    draft_en_raw: Any
    draft_v3: Optional[str]
    auto_generate_images: bool
    auto_mode: Optional[bool]
    image_model_name: Optional[str]
    image_prompts: List[str]
    generated_images: List[str]
    final_article: Optional[str]
    publish_info: Dict[str, Any]
    user_revision_prompt: Optional[str]
    selected_topic: Optional[Dict[str, Any]]
    conversation_history: Optional[List[Dict[str, str]]]
    logs: Annotated[List[str], deduplicate_merge]


class GraphContext(TypedDict, total=False):
    client: Any


class CandidateTopicModel(BaseModel):
    title: str = Field(description="文章标题")
    summary: Optional[str] = Field(default=None, description="5-6句简要描述")
    intent: Optional[str] = Field(default=None, description="搜索意图")
    eeat_focus: Optional[str] = Field(default=None, description="主要体现的E-E-A-T维度")


class CandidateListModel(BaseModel):
    items: List[CandidateTopicModel] = Field(description="候选选题列表")
