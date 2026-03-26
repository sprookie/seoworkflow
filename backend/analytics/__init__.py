from backend.analytics.providers.base import AnalyticsProvider, AnalyticsSnapshot
from backend.analytics.providers.mock import MockAnalyticsProvider


def get_analytics_provider() -> AnalyticsProvider:
    return MockAnalyticsProvider()
