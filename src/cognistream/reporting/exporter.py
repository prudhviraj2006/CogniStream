"""Report assembly and export helpers (JSON, CSV, and Markdown)."""

from __future__ import annotations

import csv
from dataclasses import asdict
from datetime import datetime, timezone
import io
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from cognistream.analytics.base import AnalyticsResult
from cognistream.data.models import DatasetSummary
from cognistream.reporting.privacy import PRIVACY_LIMITATIONS_NOTE, sanitize_report_payload

METHODOLOGY_NOTE = (
    "All CogniStream flow-state scores, cognitive-load indicators, and productivity "
    "trend metrics are transparent, rule-based estimates derived from ActivityRecord "
    "metadata. They are not medical or scientifically validated cognitive measurements."
)


def build_report_payload(
    summary: DatasetSummary,
    results: Sequence[AnalyticsResult],
    *,
    privacy_metadata: Mapping[str, Any] | None = None,
) -> dict[str, object]:
    """Combine dataset summary and analyzer outputs into a structured report payload."""
    payload: dict[str, object] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stage": "initial_foundation",
        "dataset_summary": asdict(summary),
        "analytics_results": [asdict(result) for result in results],
        "methodology_note": METHODOLOGY_NOTE,
    }
    if privacy_metadata is not None:
        payload["privacy"] = dict(privacy_metadata)
    return payload


def format_report_json(
    payload: Mapping[str, Any],
    *,
    anonymize_developers: bool = False,
    redact_notes: bool = False,
) -> str:
    """Serialize a report payload as formatted JSON text."""
    effective = sanitize_report_payload(
        payload,
        anonymize_developers=anonymize_developers,
        redact_notes=redact_notes,
    )
    return json.dumps(effective, indent=2)


def export_report_json(
    payload: Mapping[str, Any],
    target_path: Path,
    *,
    anonymize_developers: bool = False,
    redact_notes: bool = False,
) -> Path:
    """Write a report payload to disk as formatted JSON."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(
        format_report_json(
            payload,
            anonymize_developers=anonymize_developers,
            redact_notes=redact_notes,
        ),
        encoding="utf-8",
    )
    return target_path


def _stringify_cell(value: Any) -> str:
    """Convert scalar or nested values into clean CSV-safe strings."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _flatten_metrics(
    prefix: str,
    mapping: Mapping[str, Any],
    rows: list[tuple[str, str, str, str]],
    notes: str = "",
) -> None:
    """Append flattened metric rows for CSV export while preserving nested structures safely."""
    for key, val in mapping.items():
        metric_name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(val, Mapping) and val:
            _flatten_metrics(metric_name, val, rows, notes="")
        elif isinstance(val, Mapping):
            rows.append((prefix or "metrics", metric_name, "{}", notes))
        else:
            rows.append((prefix or "metrics", metric_name, _stringify_cell(val), notes))


def format_report_csv(
    payload: Mapping[str, Any],
    *,
    anonymize_developers: bool = False,
    redact_notes: bool = False,
) -> str:
    """Format dataset summaries and analytics metrics as a structured CSV string."""
    effective = sanitize_report_payload(
        payload,
        anonymize_developers=anonymize_developers,
        redact_notes=redact_notes,
    )
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["section", "metric", "value", "notes"])

    generated_at = _stringify_cell(effective.get("generated_at"))
    writer.writerow(["metadata", "generated_at", generated_at, ""])
    writer.writerow(["metadata", "stage", _stringify_cell(effective.get("stage")), ""])
    writer.writerow(
        [
            "methodology",
            "rule_based_estimates_disclaimer",
            _stringify_cell(effective.get("methodology_note") or METHODOLOGY_NOTE),
            "",
        ]
    )
    privacy = effective.get("privacy")
    if isinstance(privacy, Mapping):
        writer.writerow(
            [
                "privacy",
                "anonymized_developers",
                _stringify_cell(bool(privacy.get("anonymized_developers", False))),
                "",
            ]
        )
        writer.writerow(
            [
                "privacy",
                "redacted_notes",
                _stringify_cell(bool(privacy.get("redacted_notes", False))),
                "",
            ]
        )
        writer.writerow(
            [
                "privacy",
                "privacy_notice",
                _stringify_cell(privacy.get("note") or PRIVACY_LIMITATIONS_NOTE),
                "",
            ]
        )

    summary = effective.get("dataset_summary")
    rows: list[tuple[str, str, str, str]] = []
    if isinstance(summary, Mapping):
        rows.append(("dataset_summary", "record_count", _stringify_cell(summary.get("record_count", 0)), ""))
        rows.append(
            (
                "dataset_summary",
                "total_duration_minutes",
                _stringify_cell(summary.get("total_duration_minutes", 0.0)),
                "",
            )
        )
        activity_types = summary.get("activity_types") or []
        rows.append(
            (
                "dataset_summary",
                "activity_types",
                ", ".join(str(item) for item in activity_types),
                "",
            )
        )
    else:
        rows.append(("dataset_summary", "record_count", "0", "Dataset summary unavailable"))

    results = effective.get("analytics_results")
    if isinstance(results, Sequence) and not isinstance(results, (str, bytes)) and results:
        for entry in results:
            if not isinstance(entry, Mapping):
                continue
            analyzer_name = str(entry.get("analyzer") or "unknown_analyzer")
            status = _stringify_cell(entry.get("status"))
            record_count = _stringify_cell(entry.get("record_count", 0))
            analyzer_notes = _stringify_cell(entry.get("notes"))

            rows.append((analyzer_name, "status", status, analyzer_notes))
            rows.append((analyzer_name, "record_count", record_count, ""))

            metrics = entry.get("metrics")
            if isinstance(metrics, Mapping) and metrics:
                _flatten_metrics(analyzer_name, metrics, rows)
    else:
        rows.append(("analytics_results", "status", "empty", "No analytics results available"))

    for row in rows:
        writer.writerow(row)
    return output.getvalue()


def export_report_csv(
    payload: Mapping[str, Any],
    target_path: Path,
    *,
    anonymize_developers: bool = False,
    redact_notes: bool = False,
) -> Path:
    """Write a report payload to disk as a UTF-8 CSV file."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(
        format_report_csv(
            payload,
            anonymize_developers=anonymize_developers,
            redact_notes=redact_notes,
        ),
        encoding="utf-8",
        newline="",
    )
    return target_path


def _md_escape(value: Any) -> str:
    """Escape Markdown table delimiters and line breaks safely."""
    if value is None:
        return "N/A"
    text = str(value)
    return text.replace("|", "\\|").replace("\r\n", " ").replace("\n", " ")


def _find_analyzer(payload: Mapping[str, Any], name: str) -> Mapping[str, Any] | None:
    """Locate an analyzer result dictionary by analyzer name."""
    results = payload.get("analytics_results")
    if not isinstance(results, Sequence) or isinstance(results, (str, bytes)):
        return None
    for entry in results:
        if isinstance(entry, Mapping) and entry.get("analyzer") == name:
            return entry
    return None


def format_report_markdown(
    payload: Mapping[str, Any],
    *,
    anonymize_developers: bool = False,
    redact_notes: bool = False,
) -> str:
    """Generate a readable Markdown analytics report from a report payload."""
    effective = sanitize_report_payload(
        payload,
        anonymize_developers=anonymize_developers,
        redact_notes=redact_notes,
    )
    generated_at = effective.get("generated_at") or "N/A"
    summary = effective.get("dataset_summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    record_count = summary_map.get("record_count", 0)
    total_duration = summary_map.get("total_duration_minutes", 0.0)
    activity_types = summary_map.get("activity_types") or []
    activity_display = ", ".join(_md_escape(item) for item in activity_types) if activity_types else "None"

    lines: list[str] = [
        "# CogniStream Analytics Report",
        "",
        f"**Generated At:** `{_md_escape(generated_at)}`",
        "",
        "## Dataset Summary",
        "",
        f"- **Record Count:** {record_count}",
        f"- **Total Working Duration:** {total_duration} minutes",
        f"- **Activity Types:** {activity_display}",
        "",
    ]

    # Flow-State Section
    lines.extend(["## Flow-State Analytics", ""])
    flow = _find_analyzer(effective, "flow_state")
    if flow is None:
        lines.append("_No flow-state analytics results available._")
    else:
        fm = flow.get("metrics") if isinstance(flow.get("metrics"), Mapping) else {}
        lines.extend(
            [
                f"- **Status:** `{_md_escape(flow.get('status', 'unknown'))}`",
                f"- **Eligible Uninterrupted Sessions:** {fm.get('eligible_uninterrupted_sessions', 0)}",
                f"- **Uninterrupted Duration:** {fm.get('uninterrupted_duration_minutes', 0.0)} min",
                f"- **Average Focus Score:** {fm.get('average_focus_score', 0.0)} / 100",
                f"- **Overall Focus Level:** {_md_escape(fm.get('overall_focus_level', 'N/A'))}",
            ]
        )
        dist = fm.get("focus_level_distribution")
        if isinstance(dist, Mapping) and dist:
            dist_str = ", ".join(f"{_md_escape(k)}: {v}" for k, v in dist.items())
            lines.append(f"- **Focus Level Distribution:** {dist_str}")
        breakdown = fm.get("session_breakdown")
        if isinstance(breakdown, Sequence) and not isinstance(breakdown, (str, bytes)) and breakdown:
            lines.extend(
                [
                    "",
                    "| Session ID | Activity | Duration (min) | Score | Focus Level |",
                    "| --- | --- | ---: | ---: | --- |",
                ]
            )
            for item in breakdown:
                if not isinstance(item, Mapping):
                    continue
                lines.append(
                    f"| {_md_escape(item.get('session_id'))} | "
                    f"{_md_escape(item.get('activity_type'))} | "
                    f"{item.get('duration_minutes', 0.0)} | "
                    f"{item.get('focus_score', 0.0)} | "
                    f"{_md_escape(item.get('focus_level'))} |"
                )
    lines.append("")

    # Cognitive-Load Section
    lines.extend(["## Cognitive Load Analytics", ""])
    load = _find_analyzer(effective, "cognitive_load")
    if load is None:
        lines.append("_No cognitive-load analytics results available._")
    else:
        lm = load.get("metrics") if isinstance(load.get("metrics"), Mapping) else {}
        score_val = lm.get("estimated_load_score")
        score_text = f"{score_val} / 100" if score_val is not None else "N/A"
        lines.extend(
            [
                f"- **Status:** `{_md_escape(load.get('status', 'unknown'))}`",
                f"- **Estimated Load Indicator:** {_md_escape(lm.get('estimated_load_level', 'N/A'))} ({score_text})",
                f"- **Context-Switching Frequency:** {lm.get('context_switches_per_hour', 0.0)} / hr (total: {lm.get('total_context_switches', 0)})",
                f"- **Interruptions:** {lm.get('total_interruptions', 0)} total ({lm.get('interruptions_per_hour', 0.0)} / hr)",
                f"- **Workload Fragmentation:** {_md_escape(lm.get('fragmentation_level', 'N/A'))} (index: {lm.get('fragmentation_index', 0.0)})",
                f"- **High-Switching Hourly Periods:** {len(lm.get('high_switching_periods') or [])}",
            ]
        )
        if lm.get("indicator_explanation"):
            lines.append(f"- **Summary:** {_md_escape(lm['indicator_explanation'])}")
    lines.append("")

    # Productivity Trends Section
    lines.extend(["## Productivity Trends", ""])
    prod = _find_analyzer(effective, "productivity_trends")
    if prod is None:
        lines.append("_No productivity trend results available._")
    else:
        pm = prod.get("metrics") if isinstance(prod.get("metrics"), Mapping) else {}
        most_active = pm.get("most_active_day")
        most_active_text = (
            f"{_md_escape(most_active.get('date'))} ({most_active.get('total_minutes')} min)"
            if isinstance(most_active, Mapping)
            else "N/A"
        )
        lines.extend(
            [
                f"- **Status:** `{_md_escape(prod.get('status', 'unknown'))}`",
                f"- **Total Working Duration:** {pm.get('total_minutes', 0.0)} min ({pm.get('total_hours', 0.0)} hr)",
                f"- **Active Days:** {pm.get('active_days', 0)} (gap days: {pm.get('missing_days_count', 0)})",
                f"- **Average Daily Duration:** {pm.get('average_daily_minutes', 0.0)} min",
                f"- **Most Active Day:** {most_active_text}",
                f"- **Duration Trend Direction:** {_md_escape(pm.get('trend_direction', 'N/A'))}",
            ]
        )
        daily = pm.get("daily_summaries")
        if isinstance(daily, Sequence) and not isinstance(daily, (str, bytes)) and daily:
            lines.extend(
                [
                    "",
                    "| Date | Total Minutes | Sessions |",
                    "| --- | ---: | ---: |",
                ]
            )
            for day in daily:
                if not isinstance(day, Mapping):
                    continue
                lines.append(
                    f"| {_md_escape(day.get('date'))} | "
                    f"{day.get('total_minutes', 0.0)} | "
                    f"{day.get('session_count', 0)} |"
                )
    lines.append("")

    # Optional Data Quality Section (when included in payload)
    quality = _find_analyzer(effective, "data_quality")
    if quality is not None:
        qm = quality.get("metrics") if isinstance(quality.get("metrics"), Mapping) else {}
        lines.extend(
            [
                "## Data Quality Profiling",
                "",
                f"- **Status:** `{_md_escape(quality.get('status', 'unknown'))}`",
                f"- **Quality Summary:** {_md_escape(qm.get('quality_status', 'N/A'))}",
                f"- **Records Profiled:** {qm.get('total_records_profiled', 0)} (clean: {qm.get('clean_record_count', 0)})",
                f"- **Total Warnings:** {qm.get('total_warnings', 0)} (overlaps: {qm.get('overlapping_interval_count', 0)}, zero-duration: {qm.get('zero_duration_count', 0)}, unusually long: {qm.get('unusually_long_session_count', 0)})",
                "",
            ]
        )

    # Optional Data Quality Recommendations Section (when included in payload)
    quality_recs = _find_analyzer(effective, "data_quality_recommendations")
    if quality_recs is not None:
        qrm = quality_recs.get("metrics") if isinstance(quality_recs.get("metrics"), Mapping) else {}
        prio_counts = qrm.get("priority_counts") if isinstance(qrm.get("priority_counts"), Mapping) else {}
        lines.extend(
            [
                "## Data Quality Recommendations",
                "",
                f"- **Status:** `{_md_escape(quality_recs.get('status', 'unknown'))}`",
                f"- **Summary:** {_md_escape(qrm.get('summary', 'N/A'))}",
                f"- **Priority Breakdown:** High={prio_counts.get('High', 0)}, Medium={prio_counts.get('Medium', 0)}, Low={prio_counts.get('Low', 0)}",
                "",
            ]
        )
        rec_items = qrm.get("recommendations")
        if isinstance(rec_items, Sequence) and not isinstance(rec_items, (str, bytes)) and rec_items:
            for item in rec_items:
                if not isinstance(item, Mapping):
                    continue
                affected_sids = item.get("affected_session_ids")
                sid_preview = (
                    ", ".join(str(sid) for sid in affected_sids[:5])
                    if isinstance(affected_sids, Sequence) and not isinstance(affected_sids, (str, bytes)) and affected_sids
                    else "None"
                )
                lines.append(
                    f"- **[{_md_escape(item.get('priority', 'Low')).upper()}] {_md_escape(item.get('title'))}** "
                    f"(affected: {item.get('affected_count', 0)}; sessions: `{_md_escape(sid_preview)}`): "
                    f"{_md_escape(item.get('explanation'))} _Action:_ {_md_escape(item.get('recommended_action'))}"
                )
            lines.append("")

    # Optional Developer Comparison Section (when included in payload)
    comparison = _find_analyzer(effective, "developer_comparison")
    if comparison is not None:
        cm = comparison.get("metrics") if isinstance(comparison.get("metrics"), Mapping) else {}
        lines.extend(
            [
                "## Developer Comparison",
                "",
                f"- **Status:** `{_md_escape(comparison.get('status', 'unknown'))}`",
                f"- **Comparison Status:** {_md_escape(cm.get('comparison_status', 'N/A'))} ({cm.get('developer_count', 0)} developer(s))",
                f"- **Unequal Observation Periods:** {bool(cm.get('unequal_observation_periods', False))}",
            ]
        )
        profiles = cm.get("developer_profiles")
        if isinstance(profiles, Sequence) and not isinstance(profiles, (str, bytes)) and profiles:
            lines.extend(
                [
                    "",
                    "| Developer | Active Days | Min / Active Day | Uninterrupted Min / Day | Avg Focus Score | Switches / Hr |",
                    "| --- | ---: | ---: | ---: | ---: | ---: |",
                ]
            )
            for prof in profiles:
                if not isinstance(prof, Mapping):
                    continue
                lines.append(
                    f"| {_md_escape(prof.get('developer_id'))} | "
                    f"{prof.get('active_days', 0)} | "
                    f"{prof.get('minutes_per_active_day', 0.0)} | "
                    f"{prof.get('uninterrupted_minutes_per_active_day', 0.0)} | "
                    f"{prof.get('average_focus_score', 0.0)} | "
                    f"{prof.get('context_switches_per_hour', 0.0)} |"
                )
        lines.append("")

    # Optional Work Rhythm Section (when included in payload)
    rhythm = _find_analyzer(effective, "work_rhythm")
    if rhythm is not None:
        rm = rhythm.get("metrics") if isinstance(rhythm.get("metrics"), Mapping) else {}
        lines.extend(
            [
                "## Work Rhythm Analytics",
                "",
                f"- **Status:** `{_md_escape(rhythm.get('status', 'unknown'))}`",
                f"- **Timezone Standard:** {_md_escape(rm.get('timezone_standard', 'UTC'))}",
                f"- **Peak Activity Hour(s):** {_md_escape(rm.get('peak_hour_label') or 'N/A')}",
                f"- **Most Active Weekday(s):** {_md_escape(rm.get('most_active_weekday') or 'N/A')}",
                f"- **Active UTC Days:** {rm.get('active_days', 0)} (gap days: {rm.get('missing_days_count', 0)})",
                "",
            ]
        )

    # Optional Workload Distribution Section (when included in payload)
    workload = _find_analyzer(effective, "workload_distribution")
    if workload is not None:
        wm = workload.get("metrics") if isinstance(workload.get("metrics"), Mapping) else {}
        lines.extend(
            [
                "## Workload Distribution Analytics",
                "",
                f"- **Status:** `{_md_escape(workload.get('status', 'unknown'))}`",
                f"- **Concentration Index (HHI):** {wm.get('concentration_index', 0.0)} ({_md_escape(wm.get('concentration_level', 'N/A'))})",
                f"- **Dominant Activity Type:** {_md_escape(wm.get('dominant_activity_type') or 'N/A')}",
                f"- **Positive-Duration Sessions:** {wm.get('positive_duration_sessions', 0)} (zero-duration: {wm.get('zero_duration_sessions_count', 0)})",
                f"- **Flagged High-Duration Days:** {len(wm.get('high_workload_days') or [])}",
                "",
            ]
        )

    # Optional Period Comparison Section
    period_comp = _find_analyzer(effective, "period_comparison")
    if period_comp is not None:
        pcm = period_comp.get("metrics") if isinstance(period_comp.get("metrics"), Mapping) else {}
        expl = pcm.get("explanations") if isinstance(pcm.get("explanations"), Mapping) else {}
        lines.extend(
            [
                "## Period-over-Period Comparison",
                "",
                f"- **Status:** `{_md_escape(period_comp.get('status', 'unknown'))}`",
                f"- **Comparison Ready:** {bool(pcm.get('comparison_ready', False))}",
                f"- **Summary:** {_md_escape(expl.get('summary') or 'N/A')}",
                "",
            ]
        )

    # Optional Forecasting Section
    forecast = _find_analyzer(effective, "productivity_forecasting")
    if forecast is not None:
        fcm = forecast.get("metrics") if isinstance(forecast.get("metrics"), Mapping) else {}
        lines.extend(
            [
                "## Productivity Forecasting",
                "",
                f"- **Status:** `{_md_escape(forecast.get('status', 'unknown'))}`",
                f"- **Daily Forecast Available:** {bool(fcm.get('daily_forecast_available', False))}",
                f"- **Daily Trend Direction:** {_md_escape(fcm.get('daily_trend_direction', 'N/A'))}",
                f"- **Details:** {_md_escape(fcm.get('daily_forecast_explanation') or 'N/A')}",
                "",
            ]
        )

    # Optional Automated Insights Section
    insights = _find_analyzer(effective, "automated_insights")
    if insights is not None:
        im = insights.get("metrics") if isinstance(insights.get("metrics"), Mapping) else {}
        ins_list = im.get("insights") or []
        lines.extend(
            [
                "## Automated Productivity Insights",
                "",
                f"- **Status:** `{_md_escape(insights.get('status', 'unknown'))}`",
                f"- **Insights Count:** {im.get('insight_count', len(ins_list))}",
            ]
        )
        for item in ins_list:
            if not isinstance(item, Mapping):
                continue
            lines.append(
                f"- **[{_md_escape(item.get('severity', 'info')).upper()}] {_md_escape(item.get('title'))}:** "
                f"{_md_escape(item.get('observation'))} _Suggestion:_ {_md_escape(item.get('suggestion'))}"
            )
        lines.append("")

    # Methodology & Privacy Section
    note = effective.get("methodology_note") or METHODOLOGY_NOTE
    lines.extend(
        [
            "## Methodology & Limitations",
            "",
            _md_escape(note),
            "",
        ]
    )
    privacy = effective.get("privacy")
    if isinstance(privacy, Mapping):
        lines.extend(
            [
                "## Privacy Settings Applied",
                "",
                f"- **Developer IDs Anonymized:** {bool(privacy.get('anonymized_developers', False))}",
                f"- **Session Notes Redacted:** {bool(privacy.get('redacted_notes', False))}",
                f"- **Notice:** {_md_escape(privacy.get('note') or PRIVACY_LIMITATIONS_NOTE)}",
                "",
            ]
        )
    return "\n".join(lines)


def export_report_markdown(
    payload: Mapping[str, Any],
    target_path: Path,
    *,
    anonymize_developers: bool = False,
    redact_notes: bool = False,
) -> Path:
    """Write a formatted Markdown report to disk."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(
        format_report_markdown(
            payload,
            anonymize_developers=anonymize_developers,
            redact_notes=redact_notes,
        ),
        encoding="utf-8",
    )
    return target_path
