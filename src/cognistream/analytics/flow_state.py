"""Flow-state analytics module (initial foundation interface)."""

from __future__ import annotations

from typing import Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.data.models import ActivityRecord


class FlowStateAnalyzer(BaseAnalyzer):
    """Baseline scaffold for future developer flow-state detection and scoring."""

    name = "flow_state"

    def __init__(self, min_flow_session_minutes: int = 25) -> None:
        self.min_flow_session_minutes = min_flow_session_minutes

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Compute initial baseline session metrics for flow-state eligibility."""
        eligible_sessions = [
            record
            for record in records
            if record.duration_minutes >= self.min_flow_session_minutes
            and record.interruption_count == 0
        ]
        return AnalyticsResult(
            analyzer=self.name,
            status="foundation_baseline",
            record_count=len(records),
            metrics={
                "min_flow_session_minutes": self.min_flow_session_minutes,
                "eligible_uninterrupted_sessions": len(eligible_sessions),
            },
            notes="Initial foundation baseline only; full flow-state modeling is planned.",
        )
