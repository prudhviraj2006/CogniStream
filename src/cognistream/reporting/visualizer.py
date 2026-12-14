"""Visualization specification scaffolding for future dashboard charts."""

from __future__ import annotations

from cognistream.analytics.base import AnalyticsResult


def build_chart_spec(result: AnalyticsResult) -> dict[str, object]:
    """Return a lightweight, library-agnostic chart specification placeholder."""
    return {
        "title": f"{result.analyzer} ({result.status})",
        "record_count": result.record_count,
        "series": dict(result.metrics),
    }
