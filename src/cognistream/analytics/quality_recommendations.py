"""Actionable data-quality recommendations derived from DataQualityProfiler results."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping, Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.analytics.data_quality import DataQualityProfiler
from cognistream.data.models import ActivityRecord

PRIORITY_ORDER: dict[str, int] = {
    "High": 0,
    "Medium": 1,
    "Low": 2,
}


def _collect_group_details(
    warnings: Sequence[Mapping[str, Any]],
) -> tuple[list[str], list[str]]:
    """Extract sorted unique session IDs and developer IDs across grouped warnings."""
    session_ids: set[str] = set()
    developer_ids: set[str] = set()

    for warning in warnings:
        raw_session_ids = warning.get("session_ids")
        if isinstance(raw_session_ids, Sequence) and not isinstance(raw_session_ids, (str, bytes)):
            for sid in raw_session_ids:
                text = str(sid or "").strip()
                if text:
                    session_ids.add(text)
        else:
            sid = str(warning.get("session_id") or "").strip()
            if sid:
                session_ids.add(sid)

        dev_id = str(warning.get("developer_id") or "").strip()
        if dev_id:
            developer_ids.add(dev_id)

    return sorted(session_ids), sorted(developer_ids)


def _find_missing_developer_sessions(
    records: Sequence[ActivityRecord],
    already_invalid_ids: set[str],
) -> list[str]:
    """Identify records with blank or placeholder 'unknown' developer_id without mutating data."""
    missing: list[str] = []
    for idx, record in enumerate(records):
        if not isinstance(record, ActivityRecord):
            continue
        session_id = str(getattr(record, "session_id", "") or "").strip() or f"record-{idx}"
        if session_id in already_invalid_ids:
            continue
        dev_raw = getattr(record, "developer_id", None)
        dev_clean = str(dev_raw or "").strip().lower()
        if not dev_clean or dev_clean == "unknown":
            missing.append(session_id)
    return sorted(set(missing))


def _make_recommendation(
    *,
    recommendation_id: str,
    category: str,
    priority: str,
    title: str,
    explanation: str,
    recommended_action: str,
    affected_session_ids: Sequence[str],
    developer_ids: Sequence[str],
    warning_count: int | None = None,
) -> dict[str, Any]:
    """Construct a structured, explainable data-quality recommendation entry."""
    unique_sessions = sorted({str(sid).strip() for sid in affected_session_ids if str(sid).strip()})
    unique_devs = sorted({str(dev).strip() for dev in developer_ids if str(dev).strip()})
    affected_count = int(warning_count) if warning_count is not None else len(unique_sessions)
    return {
        "recommendation_id": recommendation_id,
        "category": category,
        "priority": priority,
        "title": title,
        "affected_count": affected_count,
        "affected_session_ids": unique_sessions,
        "developer_ids": unique_devs,
        "explanation": explanation,
        "recommended_action": recommended_action,
    }


def generate_quality_recommendations(
    quality_result: AnalyticsResult,
    records: Sequence[ActivityRecord] | None = None,
) -> AnalyticsResult:
    """Turn DataQualityProfiler output into prioritized, actionable recommendations.

    This function never modifies or deletes original activity records.
    """
    if not isinstance(quality_result, AnalyticsResult):
        raise TypeError("quality_result must be an AnalyticsResult instance.")

    qm = quality_result.metrics if isinstance(quality_result.metrics, Mapping) else {}
    raw_warnings = qm.get("warnings")
    warnings_list: list[Mapping[str, Any]] = (
        [w for w in raw_warnings if isinstance(w, Mapping)]
        if isinstance(raw_warnings, Sequence) and not isinstance(raw_warnings, (str, bytes))
        else []
    )
    record_count = int(quality_result.record_count or (len(records) if records is not None else 0))

    if quality_result.status == "insufficient_data" and not warnings_list and record_count == 0:
        return AnalyticsResult(
            analyzer="data_quality_recommendations",
            status="insufficient_data",
            record_count=0,
            metrics={
                "total_recommendations": 0,
                "priority_counts": {"High": 0, "Medium": 0, "Low": 0},
                "highest_priority": "None",
                "records_modified": False,
                "source_quality_status": str(qm.get("quality_status", "Insufficient Data")),
                "source_total_warnings": int(qm.get("total_warnings", 0)),
                "summary": "No activity records available to generate data-quality recommendations.",
                "recommendations": [],
            },
            notes=(
                "Recommendations are derived read-only from DataQualityProfiler results; "
                "no activity records are modified or removed."
            ),
        )

    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for warning in warnings_list:
        wtype = str(warning.get("warning_type") or "").strip() or "other"
        grouped[wtype].append(warning)

    recommendations: list[dict[str, Any]] = []

    if grouped["overlapping_interval"]:
        sids, devs = _collect_group_details(grouped["overlapping_interval"])
        count = len(grouped["overlapping_interval"])
        recommendations.append(
            _make_recommendation(
                recommendation_id="rec-overlapping-sessions",
                category="overlapping_sessions",
                priority="High",
                title="Review overlapping activity intervals",
                explanation=(
                    f"Detected {count} overlapping session interval(s) across {len(sids)} "
                    "session ID(s). Overlapping intervals within the same developer timeline can "
                    "double-count working duration and skew flow-state or daily trend totals."
                ),
                recommended_action=(
                    "Inspect the overlapping timestamps in your source export to confirm whether "
                    "sessions represent concurrent tasks or duplicate timers, and adjust boundaries "
                    "at the source before re-importing if needed."
                ),
                affected_session_ids=sids,
                developer_ids=devs,
                warning_count=count,
            )
        )

    invalid_session_ids: set[str] = set()
    if grouped["invalid_record"]:
        sids, devs = _collect_group_details(grouped["invalid_record"])
        invalid_session_ids.update(sids)
        count = len(grouped["invalid_record"])
        recommendations.append(
            _make_recommendation(
                recommendation_id="rec-missing-or-invalid-fields",
                category="invalid_or_missing_information",
                priority="High",
                title="Resolve missing or invalid activity fields",
                explanation=(
                    f"Detected {count} record(s) with missing required metadata or invalid "
                    "timestamps/numerical fields. Incomplete records are excluded from timeline "
                    "overlap checks and may under-report analytics totals."
                ),
                recommended_action=(
                    "Check source records for missing session_id, activity_type, or ISO-8601 "
                    "timestamps, and ensure duration_minutes, context_switches, and "
                    "interruption_count contain non-negative finite numbers."
                ),
                affected_session_ids=sids,
                developer_ids=devs,
                warning_count=count,
            )
        )

    if records:
        missing_dev_sessions = _find_missing_developer_sessions(records, invalid_session_ids)
        if missing_dev_sessions:
            recommendations.append(
                _make_recommendation(
                    recommendation_id="rec-missing-developer-id",
                    category="missing_developer_identifier",
                    priority="Medium",
                    title="Populate missing developer identifiers",
                    explanation=(
                        f"Found {len(missing_dev_sessions)} session(s) missing a specific "
                        "developer_id (blank or 'unknown'). Missing developer attribution merges "
                        "unrelated sessions together in developer comparisons and rhythm charts."
                    ),
                    recommended_action=(
                        "Populate a consistent developer_id in the source activity log before "
                        "running multi-developer comparisons or exports."
                    ),
                    affected_session_ids=missing_dev_sessions,
                    developer_ids=["unknown"],
                    warning_count=len(missing_dev_sessions),
                )
            )

    if grouped["zero_duration_session"]:
        sids, devs = _collect_group_details(grouped["zero_duration_session"])
        count = len(grouped["zero_duration_session"])
        recommendations.append(
            _make_recommendation(
                recommendation_id="rec-zero-duration-sessions",
                category="zero_duration_sessions",
                priority="Medium",
                title="Review zero-duration activity sessions",
                explanation=(
                    f"Detected {count} session(s) with 0.0 recorded minutes. Zero-duration entries "
                    "may represent canceled timers, instantaneous check-ins, or missing stop events, "
                    "and lower average session duration metrics."
                ),
                recommended_action=(
                    "Confirm whether these zero-minute records should retain their recorded event "
                    "metadata or require corrected duration values in the upstream tracker."
                ),
                affected_session_ids=sids,
                developer_ids=devs,
                warning_count=count,
            )
        )

    if grouped["unusually_long_session"]:
        sids, devs = _collect_group_details(grouped["unusually_long_session"])
        count = len(grouped["unusually_long_session"])
        threshold = qm.get("thresholds", {}).get("max_session_duration_minutes", 240.0)
        recommendations.append(
            _make_recommendation(
                recommendation_id="rec-unusually-long-sessions",
                category="unusually_long_sessions",
                priority="Medium",
                title="Verify unusually long activity sessions",
                explanation=(
                    f"Detected {count} session(s) exceeding {float(threshold):.0f} minutes. "
                    "Extended single records can indicate an unpaused timer left running across "
                    "breaks or off-hours, inflating single-day totals."
                ),
                recommended_action=(
                    "Review long sessions in the Session Explorer to verify whether they reflect "
                    "continuous work or need splitting into bounded intervals in the source log."
                ),
                affected_session_ids=sids,
                developer_ids=devs,
                warning_count=count,
            )
        )

    if grouped["high_context_switches"]:
        sids, devs = _collect_group_details(grouped["high_context_switches"])
        count = len(grouped["high_context_switches"])
        recommendations.append(
            _make_recommendation(
                recommendation_id="rec-high-context-switches",
                category="high_context_switches",
                priority="Low",
                title="Inspect sessions with elevated context-switch counts",
                explanation=(
                    f"Detected {count} session(s) above the context-switch review threshold. "
                    "Very high switch counts may stem from noisy automated window telemetry or "
                    "combined micro-tasks logged under one session."
                ),
                recommended_action=(
                    "Verify how context switches were captured for the flagged sessions and split "
                    "bundled tasks if finer granularity is desired."
                ),
                affected_session_ids=sids,
                developer_ids=devs,
                warning_count=count,
            )
        )

    if grouped["high_interruptions"]:
        sids, devs = _collect_group_details(grouped["high_interruptions"])
        count = len(grouped["high_interruptions"])
        recommendations.append(
            _make_recommendation(
                recommendation_id="rec-high-interruptions",
                category="high_interruptions",
                priority="Low",
                title="Inspect sessions with elevated interruption counts",
                explanation=(
                    f"Detected {count} session(s) above the interruption review threshold. "
                    "Reviewing these entries helps confirm whether interruption telemetry counts "
                    "individual notifications accurately."
                ),
                recommended_action=(
                    "Spot-check interruption logging granularity on flagged sessions before "
                    "comparing interruption rates across periods."
                ),
                affected_session_ids=sids,
                developer_ids=devs,
                warning_count=count,
            )
        )

    recommendations.sort(
        key=lambda item: (
            PRIORITY_ORDER.get(item["priority"], 99),
            -int(item["affected_count"]),
            item["recommendation_id"],
        )
    )

    priority_counts = {"High": 0, "Medium": 0, "Low": 0}
    for rec in recommendations:
        prio = rec["priority"]
        if prio in priority_counts:
            priority_counts[prio] += 1

    highest_priority = recommendations[0]["priority"] if recommendations else "None"
    if not recommendations:
        summary = (
            "No data-quality recommendations triggered; all profiled records appear clean "
            "under current thresholds."
        )
    else:
        summary = (
            f"Generated {len(recommendations)} actionable recommendation(s) "
            f"(High: {priority_counts['High']}, Medium: {priority_counts['Medium']}, "
            f"Low: {priority_counts['Low']}) without modifying original records."
        )

    return AnalyticsResult(
        analyzer="data_quality_recommendations",
        status="ok",
        record_count=record_count,
        metrics={
            "total_recommendations": len(recommendations),
            "priority_counts": priority_counts,
            "highest_priority": highest_priority,
            "records_modified": False,
            "source_quality_status": str(qm.get("quality_status", "Ready")),
            "source_total_warnings": int(qm.get("total_warnings", len(warnings_list))),
            "summary": summary,
            "recommendations": recommendations,
        },
        notes=(
            "Rule-based recommendations derived from DataQualityProfiler warnings for review "
            "only. Original ActivityRecord entries are never modified or deleted."
        ),
    )


class DataQualityRecommendationAnalyzer(BaseAnalyzer):
    """Generates prioritized, read-only recommendations from DataQualityProfiler results."""

    name = "data_quality_recommendations"

    def __init__(
        self,
        max_session_duration_minutes: float = 240.0,
        max_context_switches: int = 15,
        max_interruptions: int = 10,
    ) -> None:
        self._profiler = DataQualityProfiler(
            max_session_duration_minutes=max_session_duration_minutes,
            max_context_switches=max_context_switches,
            max_interruptions=max_interruptions,
        )

    def analyze(
        self,
        records: Sequence[ActivityRecord],
        *,
        quality_result: AnalyticsResult | None = None,
    ) -> AnalyticsResult:
        """Profile records (if needed) and generate prioritized data-quality recommendations."""
        effective_quality = (
            quality_result if quality_result is not None else self._profiler.analyze(records)
        )
        return generate_quality_recommendations(effective_quality, records=records)
