from typing import Any, Dict, List


def build_topic_pool(keyword: str, country: str, language: str) -> Dict[str, Any]:
    return {
        "competitor_titles": [],
        "serp_top": [],
        "related_searches": [],
        "people_also_ask": [],
        "seed": {
            "keyword": keyword,
            "country": country,
            "language": language,
        },
    }