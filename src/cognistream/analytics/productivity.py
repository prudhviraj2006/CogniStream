"""Productivity trend analysis module (initial foundation interface)."""

from __future__ import annotations

from collections import defaultdict
from typing import Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.data.models import ActivityRecord


class ProductivityAnalyzer(BaseAnalyzer):
    """Baseline scaffold for future longitudinal productivity trend analysis."""

    name = "productivity_trends"

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Aggregate initial duration totals grouped by activity type."""
        minutes_by_type: dict[str, float] = defaultdict(float)
        for record in records:
            minutes_by_type[record.activity_type] += record.duration_minutes

        rounded_breakdown = {
            activity: round(total, 2) for activity, total in sorted(minutes_by_type.items())
        }
        return AnalyticsResult(
            analyzer=self.name,
            status="foundation_baseline",
            record_count=len(records),
            metrics={
                "total_minutes": round(sum(minutes_by_type.values()), 2),
                "minutes_by_activity_type": rounded_breakdown,
            },
            notes="Initial foundation baseline only; time-series trend modeling is planned.",
        )
