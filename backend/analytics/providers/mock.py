from typing import Any, Optional

from backend.analytics.providers.base import AnalyticsProvider, AnalyticsSnapshot


class MockAnalyticsProvider(AnalyticsProvider):
    provider_name = "mock"

    async def get_snapshot(self, connection: Optional[Any]) -> AnalyticsSnapshot:
        connected = connection is not None
        stats = [
            {
                "title": "曝光度",
                "value": "--",
                "raw_value": None,
                "change": "待接入",
                "trend": "down",
                "subtitle": "Connect a third-party analytics provider to unlock impressions",
                "source": "provider_pending",
            },
            {
                "title": "粉丝增长",
                "value": "--",
                "raw_value": None,
                "change": "待接入",
                "trend": "down",
                "subtitle": "Follower analytics will come from the configured provider",
                "source": "provider_pending",
            },
            {
                "title": "互动率",
                "value": "--",
                "raw_value": None,
                "change": "待接入",
                "trend": "down",
                "subtitle": "Engagement metrics are reserved for external analytics integration",
                "source": "provider_pending",
            },
            {
                "title": "点击率(CTR)",
                "value": "--",
                "raw_value": None,
                "change": "待接入",
                "trend": "down",
                "subtitle": "CTR requires a third-party social analytics provider",
                "source": "provider_pending",
            },
        ]
        message = (
            "LinkedIn account is connected, but analytics are awaiting a third-party provider integration."
            if connected
            else "Connect a social account and analytics provider to unlock performance metrics."
        )
        return AnalyticsSnapshot(
            provider=self.provider_name,
            is_live=False,
            connected=connected,
            message=message,
            stats=stats,
            meta={"provider_ready": False},
        )
