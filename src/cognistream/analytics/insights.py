"""Transparent, rule-based automated productivity insights module."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.analytics.cognitive_load import CognitiveLoadAnalyzer
from cognistream.analytics.flow_state import FlowStateAnalyzer
from cognistream.analytics.forecasting import ProductivityForecastAnalyzer
from cognistream.analytics.productivity import ProductivityAnalyzer
from cognistream.analytics.work_rhythm import WorkRhythmAnalyzer
from cognistream.analytics.workload_distribution import WorkloadDistributionAnalyzer
from cognistream.data.models import ActivityRecord
from cognistream.data.preprocessor import partition_valid_records

INSIGHTS_DISCLAIMER = (
    "Automated insights are generated deterministically using transparent rules over "
    "CogniStream analytics metrics (no external AI APIs). Observations describe logged "
    "work patterns only and make no medical, mental-health, or burnout claims."
)


def _make_insight(
    insight_id: str,
    category: str,
    severity: str,
    title: str,
    observation: str,
    suggestion: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    """Create a structured, evidence-backed insight dictionary."""
    return {
        "insight_id": insight_id,
        "category": category,
        "severity": severity,
        "title": title,
        "observation": observation,
        "suggestion": suggestion,
        "evidence": evidence,
    }


class ProductivityInsightsAnalyzer(BaseAnalyzer):
    """Synthesizes explainable, evidence-backed insights across CogniStream analytics modules.

    Uses transparent rule-based thresholds without external AI services or health claims.
    """

    name = "automated_insights"

    def __init__(
        self,
        min_flow_session_minutes: int = 25,
        context_switch_threshold_per_hour: int = 6,
        interruption_threshold_per_hour: float = 3.0,
    ) -> None:
        if min_flow_session_minutes <= 0:
            raise ValueError("min_flow_session_minutes must be positive")
        if context_switch_threshold_per_hour <= 0:
            raise ValueError("context_switch_threshold_per_hour must be positive")
        if interruption_threshold_per_hour <= 0:
            raise ValueError("interruption_threshold_per_hour must be positive")

        self.min_flow_session_minutes = min_flow_session_minutes
        self.context_switch_threshold_per_hour = context_switch_threshold_per_hour
        self.interruption_threshold_per_hour = interruption_threshold_per_hour

    def _collect_flow_insights(
        self,
        flow_m: dict[str, Any],
        insights: list[dict[str, Any]],
    ) -> None:
        """Generate observations from flow-state analytics metrics."""
        ratio = float(flow_m["uninterrupted_time_ratio"])
        eligible = int(flow_m["eligible_uninterrupted_sessions"])
        total_sessions = int(flow_m["total_valid_sessions"])
        avg_score = float(flow_m["average_focus_score"])
        longest = float(flow_m["longest_uninterrupted_minutes"])

        if eligible == 0:
            insights.append(
                _make_insight(
                    insight_id="flow_no_uninterrupted_sessions",
                    category="flow_state",
                    severity="attention",
                    title="No uninterrupted focus-eligible sessions recorded",
                    observation=(
                        f"0 of {total_sessions} session(s) met the "
                        f"{self.min_flow_session_minutes}-minute uninterrupted threshold "
                        f"(average focus score {avg_score:.1f}/100)."
                    ),
                    suggestion=(
                        f"Try blocking at least one {self.min_flow_session_minutes}+ minute "
                        "calendar slot with notifications muted for deep technical work."
                    ),
                    evidence={
                        "eligible_uninterrupted_sessions": eligible,
                        "total_valid_sessions": total_sessions,
                        "min_flow_session_minutes": self.min_flow_session_minutes,
                        "average_focus_score": avg_score,
                    },
                )
            )
        elif ratio >= 0.60 and avg_score >= 70.0:
            insights.append(
                _make_insight(
                    insight_id="flow_strong_uninterrupted_share",
                    category="flow_state",
                    severity="positive",
                    title="High share of uninterrupted focus time",
                    observation=(
                        f"{ratio * 100:.0f}% of recorded duration occurred in {eligible} "
                        f"uninterrupted session(s), with an average focus score of {avg_score:.1f}/100 "
                        f"(longest: {longest:.1f} min)."
                    ),
                    suggestion=(
                        "Maintain the current scheduling structure that protects these "
                        "uninterrupted work blocks."
                    ),
                    evidence={
                        "uninterrupted_time_ratio": ratio,
                        "eligible_uninterrupted_sessions": eligible,
                        "average_focus_score": avg_score,
                        "longest_uninterrupted_minutes": longest,
                    },
                )
            )
        else:
            insights.append(
                _make_insight(
                    insight_id="flow_moderate_uninterrupted_share",
                    category="flow_state",
                    severity="info",
                    title="Moderate uninterrupted focus ratio",
                    observation=(
                        f"{eligible} of {total_sessions} session(s) qualified as uninterrupted "
                        f"({ratio * 100:.0f}% of total duration; average focus score {avg_score:.1f}/100)."
                    ),
                    suggestion=(
                        "Review interrupted or shorter sessions to see whether meetings or "
                        "ad-hoc requests can be grouped outside core coding blocks."
                    ),
                    evidence={
                        "uninterrupted_time_ratio": ratio,
                        "eligible_uninterrupted_sessions": eligible,
                        "total_valid_sessions": total_sessions,
                        "average_focus_score": avg_score,
                    },
                )
            )

    def _collect_cognitive_insights(
        self,
        load_m: dict[str, Any],
        insights: list[dict[str, Any]],
    ) -> None:
        """Generate observations from cognitive load, switching, and interruption metrics."""
        switches_hr = float(load_m["context_switches_per_hour"])
        interruptions_hr = float(load_m["interruptions_per_hour"])
        high_periods = load_m.get("high_switching_periods") or []
        peak_session = load_m.get("peak_interruption_session")
        frag_index = float(load_m["fragmentation_index"])
        frag_level = str(load_m["fragmentation_level"])

        if high_periods or switches_hr >= self.context_switch_threshold_per_hour:
            windows = [p["window_start"] for p in high_periods[:3]]
            window_note = f" (peak UTC window(s): {', '.join(windows)})" if windows else ""
            insights.append(
                _make_insight(
                    insight_id="cognitive_frequent_context_switching",
                    category="cognitive_load",
                    severity="attention",
                    title="Elevated context-switching frequency detected",
                    observation=(
                        f"Recorded {switches_hr:.2f} context switches/hr against the "
                        f"{self.context_switch_threshold_per_hour}/hr threshold across "
                        f"{len(high_periods)} high-switching hourly period(s){window_note}."
                    ),
                    suggestion=(
                        "Batch related tasks (such as code reviews or ticket triage) into "
                        "dedicated windows to reduce frequent task switching."
                    ),
                    evidence={
                        "context_switches_per_hour": switches_hr,
                        "threshold_per_hour": self.context_switch_threshold_per_hour,
                        "high_switching_periods_count": len(high_periods),
                        "high_switching_windows": windows,
                    },
                )
            )

        if interruptions_hr >= self.interruption_threshold_per_hour or (
            peak_session is not None and int(peak_session.get("interruption_count", 0)) >= 3
        ):
            peak_desc = (
                f" Peak session '{peak_session['session_id']}' ({peak_session['activity_type']}) "
                f"had {peak_session['interruption_count']} interruption(s)."
                if peak_session is not None
                else ""
            )
            insights.append(
                _make_insight(
                    insight_id="cognitive_interruption_pattern",
                    category="cognitive_load",
                    severity="attention",
                    title="Frequent interruptions observed",
                    observation=(
                        f"Interruptions averaged {interruptions_hr:.2f}/hr across "
                        f"{load_m['interrupted_session_count']} session(s).{peak_desc}"
                    ),
                    suggestion=(
                        "Consider setting asynchronous check-in windows or focus status "
                        "during the activity types with the highest interruption counts."
                    ),
                    evidence={
                        "interruptions_per_hour": interruptions_hr,
                        "interruption_threshold_per_hour": self.interruption_threshold_per_hour,
                        "interrupted_session_count": load_m["interrupted_session_count"],
                        "interruptions_by_activity_type": load_m["interruptions_by_activity_type"],
                        "peak_interruption_session": peak_session,
                    },
                )
            )

        if frag_level == "Low" and switches_hr < self.context_switch_threshold_per_hour:
            insights.append(
                _make_insight(
                    insight_id="cognitive_low_fragmentation",
                    category="cognitive_load",
                    severity="positive",
                    title="Low estimated workload fragmentation",
                    observation=(
                        f"Fragmentation index is {frag_index:.2f} ({frag_level}), with "
                        f"{switches_hr:.2f} context switches/hr and {interruptions_hr:.2f} "
                        "interruptions/hr."
                    ),
                    suggestion=(
                        "Current session pacing shows minimal switching overhead; continue "
                        "keeping intervals consolidated."
                    ),
                    evidence={
                        "fragmentation_index": frag_index,
                        "fragmentation_level": frag_level,
                        "context_switches_per_hour": switches_hr,
                        "interruptions_per_hour": interruptions_hr,
                    },
                )
            )

    def _collect_trend_insights(
        self,
        prod_m: dict[str, Any],
        forecast_m: dict[str, Any],
        insights: list[dict[str, Any]],
        skipped_checks: list[str],
    ) -> None:
        """Generate observations from productivity trends and short-term trend direction."""
        active_days = int(prod_m["active_days"])
        trend = str(prod_m["trend_direction"])
        avg_daily = float(prod_m["average_daily_minutes"])
        most_active = prod_m.get("most_active_day")
        missing_days = int(prod_m["missing_days_count"])

        if active_days < 2:
            skipped_checks.append(
                "productivity_trend_direction (requires at least 2 active UTC days)"
            )
            return

        if trend == "increasing":
            insights.append(
                _make_insight(
                    insight_id="productivity_duration_increasing",
                    category="productivity_trends",
                    severity="info",
                    title="Recorded daily activity duration is trending upward",
                    observation=(
                        f"Across {active_days} active day(s) (averaging {avg_daily:.1f} min/day), "
                        "the second half of the period logged more daily minutes than the first half."
                    ),
                    suggestion=(
                        "Check whether the increase reflects planned project delivery blocks "
                        "or rising fragmented tasks by reviewing session lengths."
                    ),
                    evidence={
                        "trend_direction": trend,
                        "active_days": active_days,
                        "average_daily_minutes": avg_daily,
                        "most_active_day": most_active,
                    },
                )
            )
        elif trend == "decreasing":
            insights.append(
                _make_insight(
                    insight_id="productivity_duration_decreasing",
                    category="productivity_trends",
                    severity="info",
                    title="Recorded daily activity duration is trending downward",
                    observation=(
                        f"Across {active_days} active day(s) (averaging {avg_daily:.1f} min/day), "
                        "recent days logged fewer minutes than earlier days in the range."
                    ),
                    suggestion=(
                        "Verify whether fewer sessions were logged or whether non-tracked work "
                        "(such as meetings or offline design) increased."
                    ),
                    evidence={
                        "trend_direction": trend,
                        "active_days": active_days,
                        "average_daily_minutes": avg_daily,
                        "missing_days_count": missing_days,
                    },
                )
            )
        else:
            insights.append(
                _make_insight(
                    insight_id="productivity_duration_stable",
                    category="productivity_trends",
                    severity="info",
                    title="Recorded daily activity duration is steady",
                    observation=(
                        f"Daily logged duration remained stable across {active_days} active day(s) "
                        f"at an average of {avg_daily:.1f} min/day."
                    ),
                    suggestion=(
                        "Use the steady baseline to experiment with longer uninterrupted sessions "
                        "rather than adding total hours."
                    ),
                    evidence={
                        "trend_direction": trend,
                        "active_days": active_days,
                        "average_daily_minutes": avg_daily,
                        "most_active_day": most_active,
                    },
                )
            )

        if forecast_m.get("daily_forecast_available") and forecast_m.get("irregular_activity_detected"):
            insights.append(
                _make_insight(
                    insight_id="productivity_irregular_logging_cadence",
                    category="productivity_trends",
                    severity="info",
                    title="Irregular daily logging cadence observed",
                    observation=(
                        f"Activity was recorded on {active_days} of {prod_m['calendar_days']} "
                        f"calendar day(s) ({missing_days} gap day(s); regularity "
                        f"{forecast_m['activity_regularity']:.2f})."
                    ),
                    suggestion=(
                        "Keep logging gaps in mind when interpreting short-term averages or "
                        "forecast estimates."
                    ),
                    evidence={
                        "active_days": active_days,
                        "calendar_days": prod_m["calendar_days"],
                        "missing_days_count": missing_days,
                        "activity_regularity": forecast_m["activity_regularity"],
                    },
                )
            )

    def _collect_rhythm_and_workload_insights(
        self,
        rhythm_m: dict[str, Any],
        workload_m: dict[str, Any],
        insights: list[dict[str, Any]],
        skipped_checks: list[str],
    ) -> None:
        """Generate observations from work rhythm and workload distribution metrics."""
        peak_hour = rhythm_m.get("peak_hour_label")
        peak_weekday = rhythm_m.get("most_active_weekday")
        periods = rhythm_m.get("time_period_summary") or []
        best_period = None
        eligible_periods = [p for p in periods if p.get("session_count", 0) > 0]
        if eligible_periods:
            best_period = max(
                eligible_periods,
                key=lambda p: (p["uninterrupted_minutes"], p["uninterrupted_session_ratio"]),
            )

        if peak_hour and peak_weekday:
            period_note = (
                f" Most uninterrupted work occurred during {best_period['period']} "
                f"({best_period['hours_utc']}: {best_period['uninterrupted_minutes']:.1f} min)."
                if best_period and best_period["uninterrupted_minutes"] > 0
                else ""
            )
            insights.append(
                _make_insight(
                    insight_id="work_rhythm_peak_timing",
                    category="work_rhythm",
                    severity="info",
                    title="Peak UTC activity timing identified",
                    observation=(
                        f"Recorded activity peaked at {peak_hour} and on {peak_weekday}.{period_note}"
                    ),
                    suggestion=(
                        "Align complex implementation or review tasks with the UTC time period "
                        "where uninterrupted sessions most frequently occur."
                    ),
                    evidence={
                        "peak_hour_label": peak_hour,
                        "most_active_weekday": peak_weekday,
                        "best_uninterrupted_period": best_period,
                    },
                )
            )

        conc_level = str(workload_m.get("concentration_level", ""))
        conc_index = float(workload_m.get("concentration_index", 0.0))
        dom_type = workload_m.get("dominant_activity_type")
        dom_share = float(workload_m.get("dominant_activity_share", 0.0))

        if dom_type is not None and conc_level == "High Concentration":
            insights.append(
                _make_insight(
                    insight_id="workload_high_concentration",
                    category="workload_distribution",
                    severity="info",
                    title="Workload is heavily concentrated in one activity type",
                    observation=(
                        f"'{dom_type}' accounts for {dom_share * 100:.1f}% of recorded duration "
                        f"(HHI concentration index: {conc_index:.3f}, {conc_level})."
                    ),
                    suggestion=(
                        "Confirm whether this high concentration matches current sprint priorities "
                        "or if supporting activities (reviews, testing, documentation) are under-logged."
                    ),
                    evidence={
                        "dominant_activity_type": dom_type,
                        "dominant_activity_share": dom_share,
                        "concentration_index": conc_index,
                        "concentration_level": conc_level,
                    },
                )
            )

        length_dist = workload_m.get("session_length_distribution") or []
        short_bucket = next((b for b in length_dist if b.get("category") == "Short"), None)
        if short_bucket and float(short_bucket.get("share_of_sessions", 0.0)) >= 0.50:
            insights.append(
                _make_insight(
                    insight_id="workload_short_session_prevalence",
                    category="workload_distribution",
                    severity="attention",
                    title="Majority of sessions are short intervals",
                    observation=(
                        f"{short_bucket['session_count']} of "
                        f"{workload_m['positive_duration_sessions']} positive-duration session(s) "
                        f"({short_bucket['share_of_sessions'] * 100:.0f}%) lasted under "
                        f"{workload_m['session_length_thresholds']['short_max_exclusive']:.0f} minutes."
                    ),
                    suggestion=(
                        "Consolidate small, fragmented check-ins or quick fixes into scheduled "
                        "batches where feasible."
                    ),
                    evidence={
                        "short_session_count": short_bucket["session_count"],
                        "positive_duration_sessions": workload_m["positive_duration_sessions"],
                        "share_of_sessions": short_bucket["share_of_sessions"],
                        "short_threshold_minutes": workload_m["session_length_thresholds"][
                            "short_max_exclusive"
                        ],
                    },
                )
            )

        if not workload_m.get("statistical_baseline_available"):
            skipped_checks.append(
                "high_workload_days_statistical_check (requires at least 3 active days)"
            )
        else:
            high_days = workload_m.get("high_workload_days") or []
            if high_days:
                day_list = ", ".join(f"{d['date']} ({d['total_minutes']:.0f}m)" for d in high_days)
                insights.append(
                    _make_insight(
                        insight_id="workload_statistically_high_days",
                        category="workload_distribution",
                        severity="info",
                        title="Unusually high activity-duration day(s) flagged",
                        observation=(
                            f"{len(high_days)} day(s) exceeded the statistical baseline of "
                            f"{workload_m['high_day_threshold_minutes']:.1f} min: {day_list}."
                        ),
                        suggestion=(
                            "Review logged sessions on those dates for multi-hour blocks or "
                            "unpaused timers before planning future capacity."
                        ),
                        evidence={
                            "high_day_threshold_minutes": workload_m["high_day_threshold_minutes"],
                            "daily_mean_minutes": workload_m["daily_mean_minutes"],
                            "daily_std_minutes": workload_m["daily_std_minutes"],
                            "high_workload_days": high_days,
                        },
                    )
                )

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Generate structured, evidence-backed insights across all core analytics modules."""
        valid_records, invalid_reasons = partition_valid_records(records)

        if not valid_records:
            return AnalyticsResult(
                analyzer=self.name,
                status="insufficient_data",
                record_count=0,
                metrics={
                    "input_record_count": len(records),
                    "skipped_invalid_records": len(invalid_reasons),
                    "insight_count": 0,
                    "low_sample_confidence": True,
                    "insights": [],
                    "insights_by_category": {},
                    "severity_counts": {"positive": 0, "info": 0, "attention": 0},
                    "skipped_checks": [
                        "All analytics insight checks skipped due to zero valid records."
                    ],
                    "methodology_disclaimer": INSIGHTS_DISCLAIMER,
                    "invalid_record_reasons": invalid_reasons,
                },
                notes=f"Insufficient valid records to generate insights. {INSIGHTS_DISCLAIMER}",
            )

        flow_m = FlowStateAnalyzer(
            min_flow_session_minutes=self.min_flow_session_minutes
        ).analyze(valid_records).metrics
        load_m = CognitiveLoadAnalyzer(
            context_switch_threshold_per_hour=self.context_switch_threshold_per_hour,
            interruption_threshold_per_hour=self.interruption_threshold_per_hour,
        ).analyze(valid_records).metrics
        prod_m = ProductivityAnalyzer().analyze(valid_records).metrics
        rhythm_m = WorkRhythmAnalyzer(
            min_flow_session_minutes=self.min_flow_session_minutes
        ).analyze(valid_records).metrics
        workload_m = WorkloadDistributionAnalyzer().analyze(valid_records).metrics
        forecast_m = ProductivityForecastAnalyzer().analyze(valid_records).metrics

        insights: list[dict[str, Any]] = []
        skipped_checks: list[str] = []

        self._collect_flow_insights(flow_m, insights)
        self._collect_cognitive_insights(load_m, insights)
        self._collect_trend_insights(prod_m, forecast_m, insights, skipped_checks)
        self._collect_rhythm_and_workload_insights(rhythm_m, workload_m, insights, skipped_checks)

        by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
        severity_counts = {"positive": 0, "info": 0, "attention": 0}
        for item in insights:
            by_category[item["category"]].append(item)
            severity_counts[item["severity"]] = severity_counts.get(item["severity"], 0) + 1

        total_duration = float(flow_m["total_duration_minutes"])
        low_sample_confidence = len(valid_records) < 2 or total_duration < 15.0

        return AnalyticsResult(
            analyzer=self.name,
            status="rule_based",
            record_count=len(valid_records),
            metrics={
                "input_record_count": len(records),
                "skipped_invalid_records": len(invalid_reasons),
                "insight_count": len(insights),
                "low_sample_confidence": low_sample_confidence,
                "insights": insights,
                "insights_by_category": dict(by_category),
                "severity_counts": severity_counts,
                "skipped_checks": skipped_checks,
                "methodology_disclaimer": INSIGHTS_DISCLAIMER,
                "invalid_record_reasons": invalid_reasons,
            },
            notes=INSIGHTS_DISCLAIMER,
        )
