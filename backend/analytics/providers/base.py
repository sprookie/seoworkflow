from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass
class AnalyticsSnapshot:
    provider: str
    is_live: bool
    connected: bool
    message: str
    stats: List[Dict[str, Any]]
    meta: Dict[str, Any]


class AnalyticsProvider:
    provider_name = "base"

    async def get_snapshot(self, connection: Optional[Any]) -> AnalyticsSnapshot:
        raise NotImplementedError
