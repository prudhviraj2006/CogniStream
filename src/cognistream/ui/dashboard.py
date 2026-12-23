"""Interactive Streamlit analytics dashboard for CogniStream."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

from cognistream.analytics import (
    AnalyticsResult,
    CognitiveLoadAnalyzer,
    DataQualityProfiler,
    DataQualityRecommendationAnalyzer,
    DeveloperComparisonAnalyzer,
    FlowStateAnalyzer,
    PeriodComparisonAnalyzer,
    ProductivityAnalyzer,
    ProductivityForecastAnalyzer,
    ProductivityInsightsAnalyzer,
    WorkRhythmAnalyzer,
    WorkloadDistributionAnalyzer,
)
from cognistream.config import load_config
from cognistream.data import (
    ActivityRecord,
    load_activity_records,
    load_activity_records_from_text,
    normalize_activity_records,
    sortable_timestamp,
    summarize_records,
)
from cognistream.reporting import (
    PRIVACY_LIMITATIONS_NOTE,
    build_calendar_heatmap_data,
    build_report_payload,
    format_report_csv,
    format_report_json,
    format_report_markdown,
    format_report_pdf,
    get_calendar_day_summary,
    prepare_privacy_filtered_records,
)
from cognistream.ui.session_explorer import (
    VALID_SESSION_SORT_FIELDS,
    build_session_explorer_rows,
    build_session_table_rows,
    get_session_detail,
)

FOCUS_LEVEL_COLORS = {
    "Deep Flow": "#1b9e77",
    "Moderate Focus": "#2b8cbe",
    "Light Focus": "#fdae61",
    "Fragmented": "#d73027",
}


def _get_plotly_go() -> Any:
    """Import plotly.graph_objects lazily with a clear setup message."""
    try:
        import plotly.graph_objects as go
    except ImportError as exc:
        raise RuntimeError(
            "Plotly is not installed. Run `pip install -r requirements.txt` to enable charts."
        ) from exc
    return go


def parse_uploaded_activity_file(filename: str, raw_bytes: bytes) -> list[ActivityRecord]:
    """Validate and parse an uploaded JSON or CSV activity file into normalized records."""
    if not filename or not filename.strip():
        raise ValueError("Uploaded file must have a valid filename.")

    suffix = Path(filename).suffix.lower()
    if suffix not in {".json", ".csv"}:
        raise ValueError(
            f"Unsupported file type '{suffix or 'unknown'}'. Please upload a .json or .csv file."
        )

    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")

    try:
        decoded = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("Uploaded file must be UTF-8 encoded text.") from exc

    records = load_activity_records_from_text(decoded, suffix)
    normalized = normalize_activity_records(records)
    if not normalized:
        raise ValueError("Uploaded file contains zero valid activity records.")
    return normalized


def filter_activity_records(
    records: Sequence[ActivityRecord],
    start_date: date | None = None,
    end_date: date | None = None,
    activity_types: Sequence[str] | None = None,
    developer_ids: Sequence[str] | None = None,
) -> list[ActivityRecord]:
    """Filter activity records by UTC date range, activity types, and developer IDs."""
    allowed_types = set(activity_types) if activity_types is not None else None
    allowed_devs = set(developer_ids) if developer_ids is not None else None

    filtered: list[ActivityRecord] = []
    for record in records:
        record_date = sortable_timestamp(record.timestamp).date()
        if start_date is not None and record_date < start_date:
            continue
        if end_date is not None and record_date > end_date:
            continue
        if allowed_types is not None and record.activity_type not in allowed_types:
            continue
        dev_id = (record.developer_id or "").strip() or "unknown"
        if allowed_devs is not None and dev_id not in allowed_devs:
            continue
        filtered.append(record)
    return filtered


def run_dashboard_analytics(
    records: Sequence[ActivityRecord],
    min_flow_session_minutes: int = 25,
    context_switch_threshold_per_hour: int = 6,
    period_a: tuple[date, date] | None = None,
    period_b: tuple[date, date] | None = None,
) -> dict[str, AnalyticsResult]:
    """Execute the core analytics suite on the active dataset without duplicating logic."""
    quality_res = DataQualityProfiler().analyze(records)
    return {
        "flow_state": FlowStateAnalyzer(
            min_flow_session_minutes=min_flow_session_minutes
        ).analyze(records),
        "cognitive_load": CognitiveLoadAnalyzer(
            context_switch_threshold_per_hour=context_switch_threshold_per_hour
        ).analyze(records),
        "productivity_trends": ProductivityAnalyzer().analyze(records),
        "data_quality": quality_res,
        "data_quality_recommendations": DataQualityRecommendationAnalyzer().analyze(
            records, quality_result=quality_res
        ),
        "developer_comparison": DeveloperComparisonAnalyzer(
            min_flow_session_minutes=min_flow_session_minutes,
            context_switch_threshold_per_hour=context_switch_threshold_per_hour,
        ).analyze(records),
        "work_rhythm": WorkRhythmAnalyzer(
            min_flow_session_minutes=min_flow_session_minutes
        ).analyze(records),
        "workload_distribution": WorkloadDistributionAnalyzer().analyze(records),
        "productivity_forecasting": ProductivityForecastAnalyzer().analyze(records),
        "automated_insights": ProductivityInsightsAnalyzer(
            min_flow_session_minutes=min_flow_session_minutes,
            context_switch_threshold_per_hour=context_switch_threshold_per_hour,
        ).analyze(records),
        "period_comparison": PeriodComparisonAnalyzer(
            min_flow_session_minutes=min_flow_session_minutes,
            context_switch_threshold_per_hour=context_switch_threshold_per_hour,
        ).analyze(records, period_a=period_a, period_b=period_b),
    }


def extract_overview_metrics(
    records: Sequence[ActivityRecord],
    flow_result: AnalyticsResult,
) -> dict[str, Any]:
    """Compute top-level overview metrics from DatasetSummary and FlowStateAnalyzer."""
    summary = summarize_records(records)
    record_count = summary.record_count
    avg_duration = (
        round(summary.total_duration_minutes / record_count, 2) if record_count > 0 else 0.0
    )
    return {
        "total_records": record_count,
        "total_working_minutes": summary.total_duration_minutes,
        "average_session_duration": avg_duration,
        "uninterrupted_focus_sessions": int(
            flow_result.metrics.get("eligible_uninterrupted_sessions", 0)
        ),
    }


def build_dashboard_report_downloads(
    records: Sequence[ActivityRecord],
    results: Mapping[str, AnalyticsResult],
    *,
    anonymize_developers: bool = False,
    redact_notes: bool = False,
    min_flow_session_minutes: int = 25,
    context_switch_threshold_per_hour: int = 6,
    period_a: tuple[date, date] | None = None,
    period_b: tuple[date, date] | None = None,
) -> dict[str, str | bytes]:
    """Build in-memory JSON, CSV, Markdown, and PDF reports using the reporting module."""
    export_records = records
    export_results = results
    privacy_meta: dict[str, Any] | None = None

    if anonymize_developers or redact_notes:
        export_records, privacy_meta = prepare_privacy_filtered_records(
            records,
            anonymize_developers=anonymize_developers,
            redact_notes=redact_notes,
        )
        export_results = run_dashboard_analytics(
            export_records,
            min_flow_session_minutes=min_flow_session_minutes,
            context_switch_threshold_per_hour=context_switch_threshold_per_hour,
            period_a=period_a,
            period_b=period_b,
        )

    ordered_results = [
        export_results[key]
        for key in (
            "flow_state",
            "cognitive_load",
            "productivity_trends",
            "data_quality",
            "data_quality_recommendations",
            "developer_comparison",
            "work_rhythm",
            "workload_distribution",
            "productivity_forecasting",
            "automated_insights",
            "period_comparison",
        )
        if key in export_results
    ]
    payload = build_report_payload(
        summarize_records(export_records),
        ordered_results,
        privacy_metadata=privacy_meta,
    )
    return {
        "json": format_report_json(
            payload,
            anonymize_developers=anonymize_developers,
            redact_notes=redact_notes,
        ),
        "csv": format_report_csv(
            payload,
            anonymize_developers=anonymize_developers,
            redact_notes=redact_notes,
        ),
        "markdown": format_report_markdown(
            payload,
            anonymize_developers=anonymize_developers,
            redact_notes=redact_notes,
        ),
        "pdf": format_report_pdf(
            payload,
            anonymize_developers=anonymize_developers,
            redact_notes=redact_notes,
        ),
    }


def build_flow_category_chart(flow_metrics: dict[str, Any]) -> Any:
    """Create an interactive Plotly bar chart of session counts per focus level."""
    go = _get_plotly_go()
    distribution = flow_metrics.get("focus_level_distribution", {})
    levels = list(distribution.keys())
    counts = [distribution[level] for level in levels]
    colors = [FOCUS_LEVEL_COLORS.get(level, "#636efa") for level in levels]

    fig = go.Figure(
        data=[
            go.Bar(
                x=levels,
                y=counts,
                marker_color=colors,
                text=counts,
                textposition="auto",
                hovertemplate="Focus Level: %{x}<br>Sessions: %{y}<extra></extra>",
            )
        ]
    )
    fig.update_layout(
        title="Sessions by Focus-Level Category",
        xaxis_title="Focus Category",
        yaxis_title="Session Count",
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_flow_session_scores_chart(flow_metrics: dict[str, Any]) -> Any | None:
    """Create an interactive Plotly chart of focus scores across individual sessions."""
    breakdown = flow_metrics.get("session_breakdown", [])
    if not breakdown:
        return None

    go = _get_plotly_go()
    session_ids = [item["session_id"] for item in breakdown]
    scores = [item["focus_score"] for item in breakdown]
    colors = [FOCUS_LEVEL_COLORS.get(item["focus_level"], "#636efa") for item in breakdown]
    custom_data = [
        [
            item["focus_level"],
            item["activity_type"],
            item["duration_minutes"],
            item["interruption_count"],
            item["context_switches"],
        ]
        for item in breakdown
    ]

    fig = go.Figure(
        data=[
            go.Bar(
                x=session_ids,
                y=scores,
                marker_color=colors,
                customdata=custom_data,
                hovertemplate=(
                    "Session: %{x}<br>"
                    "Score: %{y:.1f}/100 (%{customdata[0]})<br>"
                    "Activity: %{customdata[1]}<br>"
                    "Duration: %{customdata[2]:.1f} min<br>"
                    "Interruptions: %{customdata[3]} | Switches: %{customdata[4]}"
                    "<extra></extra>"
                ),
            )
        ]
    )
    fig.update_layout(
        title="Focus-Session Scores (Rule-Based 0–100)",
        xaxis_title="Session ID",
        yaxis_title="Focus Score",
        yaxis=dict(range=[0, 105]),
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_cognitive_interruptions_chart(load_metrics: dict[str, Any]) -> Any | None:
    """Create a Plotly bar chart showing interruptions grouped by activity type."""
    by_type = load_metrics.get("interruptions_by_activity_type", {})
    if not by_type:
        return None

    go = _get_plotly_go()
    activities = list(by_type.keys())
    counts = [by_type[act] for act in activities]

    fig = go.Figure(
        data=[
            go.Bar(
                x=activities,
                y=counts,
                marker_color="#e6550d",
                text=counts,
                textposition="auto",
                hovertemplate="Activity: %{x}<br>Interruptions: %{y}<extra></extra>",
            )
        ]
    )
    fig.update_layout(
        title="Interruptions by Activity Type",
        xaxis_title="Activity Type",
        yaxis_title="Total Interruptions",
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_cognitive_switching_periods_chart(load_metrics: dict[str, Any]) -> Any | None:
    """Create a Plotly bar chart for hourly windows with frequent context switching."""
    periods = load_metrics.get("high_switching_periods", [])
    if not periods:
        return None

    go = _get_plotly_go()
    windows = [item["window_start"] for item in periods]
    rates = [item["switches_per_hour"] for item in periods]
    threshold = load_metrics.get("threshold_per_hour", 6)

    fig = go.Figure(
        data=[
            go.Bar(
                x=windows,
                y=rates,
                name="Switches / Hour",
                marker_color="#756bb1",
                hovertemplate="UTC Hour: %{x}<br>Rate: %{y:.2f} switches/hr<extra></extra>",
            )
        ]
    )
    fig.add_hline(
        y=threshold,
        line_dash="dash",
        line_color="#d73027",
        annotation_text=f"Threshold ({threshold}/hr)",
    )
    fig.update_layout(
        title="High Context-Switching Hourly Periods",
        xaxis_title="UTC Hour Window",
        yaxis_title="Context Switches / Hour",
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_productivity_daily_trend_chart(prod_metrics: dict[str, Any]) -> Any | None:
    """Create an interactive Plotly trend chart of daily working minutes over time."""
    daily_summaries = prod_metrics.get("daily_summaries", [])
    if not daily_summaries:
        return None

    go = _get_plotly_go()
    dates = [entry["date"] for entry in daily_summaries]
    minutes = [entry["total_minutes"] for entry in daily_summaries]
    sessions = [entry["session_count"] for entry in daily_summaries]
    avg_minutes = prod_metrics.get("average_daily_minutes", 0.0)

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=minutes,
            mode="lines+markers",
            name="Daily Minutes",
            line=dict(color="#1f77b4", width=3),
            marker=dict(size=8),
            customdata=sessions,
            hovertemplate=(
                "Date: %{x}<br>Duration: %{y:.1f} min<br>Sessions: %{customdata}<extra></extra>"
            ),
        )
    )
    fig.add_hline(
        y=avg_minutes,
        line_dash="dot",
        line_color="#2ca02c",
        annotation_text=f"Daily Avg ({avg_minutes:.1f} min)",
    )
    fig.update_layout(
        title="Daily Activity Duration Trend",
        xaxis_title="Date (UTC)",
        yaxis_title="Working Minutes",
        margin=dict(l=20, r=20, t=45, b=20),
        height=350,
    )
    return fig


def build_productivity_activity_breakdown_chart(prod_metrics: dict[str, Any]) -> Any | None:
    """Create a stacked daily Plotly bar chart grouped by activity type."""
    by_date_and_type = prod_metrics.get("minutes_by_date_and_type", {})
    by_type = prod_metrics.get("minutes_by_activity_type", {})
    if not by_date_and_type or not by_type:
        return None

    go = _get_plotly_go()
    dates = sorted(by_date_and_type.keys())
    activities = sorted(by_type.keys())

    fig = go.Figure()
    for activity in activities:
        values = [by_date_and_type[d].get(activity, 0.0) for d in dates]
        fig.add_trace(
            go.Bar(
                x=dates,
                y=values,
                name=activity,
                hovertemplate=f"Date: %{{x}}<br>{activity}: %{{y:.1f}} min<extra></extra>",
            )
        )

    fig.update_layout(
        barmode="stack",
        title="Activity Breakdown by Date and Type",
        xaxis_title="Date (UTC)",
        yaxis_title="Minutes",
        margin=dict(l=20, r=20, t=45, b=20),
        height=350,
    )
    return fig


def build_data_quality_warnings_chart(quality_metrics: dict[str, Any]) -> Any | None:
    """Create a Plotly bar chart summarizing data quality warnings by warning type."""
    counts_map = quality_metrics.get("warning_counts_by_type", {})
    if not counts_map or quality_metrics.get("total_records_profiled", 0) == 0:
        return None

    go = _get_plotly_go()
    labels = [key.replace("_", " ").title() for key in counts_map.keys()]
    values = list(counts_map.values())

    fig = go.Figure(
        data=[
            go.Bar(
                x=labels,
                y=values,
                marker_color="#fdae61",
                text=values,
                textposition="auto",
                hovertemplate="Warning Type: %{x}<br>Count: %{y}<extra></extra>",
            )
        ]
    )
    fig.update_layout(
        title="Data Quality Warnings by Category",
        xaxis_title="Warning Category",
        yaxis_title="Warning Count",
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_developer_comparison_chart(comparison_metrics: dict[str, Any]) -> Any | None:
    """Create a grouped Plotly bar chart comparing per-active-day activity and uninterrupted time."""
    profiles = comparison_metrics.get("developer_profiles", [])
    if not profiles:
        return None

    go = _get_plotly_go()
    dev_ids = [p["developer_id"] for p in profiles]
    total_per_day = [p["minutes_per_active_day"] for p in profiles]
    uninterrupted_per_day = [p["uninterrupted_minutes_per_active_day"] for p in profiles]

    fig = go.Figure(
        data=[
            go.Bar(
                name="Total Min / Active Day",
                x=dev_ids,
                y=total_per_day,
                marker_color="#2b8cbe",
                hovertemplate="Developer: %{x}<br>Total/Active Day: %{y:.1f} min<extra></extra>",
            ),
            go.Bar(
                name="Uninterrupted Min / Active Day",
                x=dev_ids,
                y=uninterrupted_per_day,
                marker_color="#1b9e77",
                hovertemplate="Developer: %{x}<br>Uninterrupted/Active Day: %{y:.1f} min<extra></extra>",
            ),
        ]
    )
    fig.update_layout(
        barmode="group",
        title="Per-Active-Day Duration Comparison",
        xaxis_title="Developer",
        yaxis_title="Minutes per Active Day",
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_developer_activity_share_chart(comparison_metrics: dict[str, Any]) -> Any | None:
    """Create a stacked 100% bar chart of activity-type share per developer."""
    profiles = comparison_metrics.get("developer_profiles", [])
    if not profiles:
        return None

    all_types = sorted(
        {
            activity
            for profile in profiles
            for activity in profile.get("activity_type_share", {}).keys()
        }
    )
    if not all_types:
        return None

    go = _get_plotly_go()
    dev_ids = [p["developer_id"] for p in profiles]
    fig = go.Figure()
    for activity in all_types:
        shares = [round(p.get("activity_type_share", {}).get(activity, 0.0) * 100, 1) for p in profiles]
        fig.add_trace(
            go.Bar(
                name=activity,
                x=dev_ids,
                y=shares,
                hovertemplate=f"Developer: %{{x}}<br>{activity}: %{{y:.1f}}%<extra></extra>",
            )
        )

    fig.update_layout(
        barmode="stack",
        title="Activity-Type Mix per Developer (%)",
        xaxis_title="Developer",
        yaxis_title="Share of Recorded Time (%)",
        yaxis=dict(range=[0, 105]),
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_work_rhythm_hourly_chart(rhythm_metrics: dict[str, Any]) -> Any | None:
    """Create a Plotly bar chart of recorded minutes across UTC hours (00:00–23:00)."""
    if rhythm_metrics.get("session_count", 0) == 0:
        return None
    hourly = rhythm_metrics.get("hourly_summary", [])
    if not hourly:
        return None

    go = _get_plotly_go()
    labels = [item["label"] for item in hourly]
    minutes = [item["total_minutes"] for item in hourly]
    custom = [
        [item["session_count"], item["average_session_duration_minutes"], item["uninterrupted_sessions"]]
        for item in hourly
    ]

    fig = go.Figure(
        data=[
            go.Bar(
                x=labels,
                y=minutes,
                marker_color="#3182bd",
                customdata=custom,
                hovertemplate=(
                    "Hour (UTC): %{x}<br>"
                    "Total Minutes: %{y:.1f}<br>"
                    "Sessions: %{customdata[0]} (Avg: %{customdata[1]:.1f} min)<br>"
                    "Uninterrupted: %{customdata[2]}<extra></extra>"
                ),
            )
        ]
    )
    fig.update_layout(
        title="Hourly Activity Distribution (UTC)",
        xaxis_title="Hour of Day (UTC)",
        yaxis_title="Total Minutes",
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_work_rhythm_weekday_chart(rhythm_metrics: dict[str, Any]) -> Any | None:
    """Create a Plotly bar chart comparing total vs. uninterrupted minutes across weekdays."""
    if rhythm_metrics.get("session_count", 0) == 0:
        return None
    weekdays = rhythm_metrics.get("weekday_summary", [])
    if not weekdays:
        return None

    go = _get_plotly_go()
    names = [item["weekday"] for item in weekdays]
    total_mins = [item["total_minutes"] for item in weekdays]
    unint_mins = [item["uninterrupted_minutes"] for item in weekdays]

    fig = go.Figure(
        data=[
            go.Bar(
                name="Total Minutes",
                x=names,
                y=total_mins,
                marker_color="#6baed6",
                hovertemplate="Weekday: %{x}<br>Total: %{y:.1f} min<extra></extra>",
            ),
            go.Bar(
                name="Uninterrupted Minutes",
                x=names,
                y=unint_mins,
                marker_color="#1b9e77",
                hovertemplate="Weekday: %{x}<br>Uninterrupted: %{y:.1f} min<extra></extra>",
            ),
        ]
    )
    fig.update_layout(
        barmode="group",
        title="Weekday Activity Pattern (UTC)",
        xaxis_title="Weekday (UTC)",
        yaxis_title="Minutes",
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_workload_activity_distribution_chart(workload_metrics: dict[str, Any]) -> Any | None:
    """Create a Plotly bar chart of activity duration distribution by activity type."""
    dist = workload_metrics.get("activity_type_distribution", [])
    if not dist or workload_metrics.get("positive_duration_sessions", 0) == 0:
        return None

    go = _get_plotly_go()
    types = [item["activity_type"] for item in dist]
    minutes = [item["total_minutes"] for item in dist]
    shares = [round(item["share_of_total_minutes"] * 100, 1) for item in dist]

    fig = go.Figure(
        data=[
            go.Bar(
                x=types,
                y=minutes,
                marker_color="#756bb1",
                customdata=shares,
                text=[f"{s:.1f}%" for s in shares],
                textposition="auto",
                hovertemplate=(
                    "Activity: %{x}<br>Total Minutes: %{y:.1f}<br>Share: %{customdata:.1f}%<extra></extra>"
                ),
            )
        ]
    )
    fig.update_layout(
        title="Activity-Type Workload Distribution",
        xaxis_title="Activity Type",
        yaxis_title="Total Minutes",
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_workload_session_length_chart(workload_metrics: dict[str, Any]) -> Any | None:
    """Create a Plotly bar chart of session counts by duration category."""
    if workload_metrics.get("positive_duration_sessions", 0) == 0:
        return None
    dist = workload_metrics.get("session_length_distribution", [])
    if not dist:
        return None

    go = _get_plotly_go()
    categories = [item["category"] for item in dist]
    counts = [item["session_count"] for item in dist]
    mins = [item["total_minutes"] for item in dist]

    fig = go.Figure(
        data=[
            go.Bar(
                x=categories,
                y=counts,
                marker_color="#31a354",
                customdata=mins,
                text=counts,
                textposition="auto",
                hovertemplate=(
                    "Category: %{x}<br>Sessions: %{y}<br>Total Minutes: %{customdata:.1f}<extra></extra>"
                ),
            )
        ]
    )
    fig.update_layout(
        title="Session-Duration Category Distribution",
        xaxis_title="Session Length Category",
        yaxis_title="Session Count",
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_period_comparison_chart(period_metrics: dict[str, Any]) -> Any | None:
    """Create a grouped Plotly bar chart comparing Period A vs. Period B duration metrics."""
    if not period_metrics.get("comparison_ready"):
        return None
    pa = period_metrics.get("period_a") or {}
    pb = period_metrics.get("period_b") or {}

    go = _get_plotly_go()
    categories = ["Total Duration (min)", "Uninterrupted (min)", "Avg Session (min)"]
    vals_a = [
        pa.get("total_duration_minutes", 0.0),
        pa.get("uninterrupted_duration_minutes", 0.0),
        pa.get("average_session_duration_minutes", 0.0),
    ]
    vals_b = [
        pb.get("total_duration_minutes", 0.0),
        pb.get("uninterrupted_duration_minutes", 0.0),
        pb.get("average_session_duration_minutes", 0.0),
    ]

    fig = go.Figure(
        data=[
            go.Bar(name="Period A", x=categories, y=vals_a, marker_color="#6baed6"),
            go.Bar(name="Period B", x=categories, y=vals_b, marker_color="#1b9e77"),
        ]
    )
    fig.update_layout(
        barmode="group",
        title="Period A vs. Period B Duration Comparison",
        xaxis_title="Metric",
        yaxis_title="Minutes",
        margin=dict(l=20, r=20, t=45, b=20),
        height=340,
    )
    return fig


def build_activity_calendar_heatmap_figure(calendar_data: Mapping[str, Any]) -> Any | None:
    """Create a Plotly calendar-style heatmap (ISO week columns x weekday rows)."""
    if calendar_data.get("status") != "ready" or not calendar_data.get("week_labels"):
        return None

    go = _get_plotly_go()
    colorscale = [
        [0.0, "#ebedf0"],
        [0.24, "#ebedf0"],
        [0.25, "#9be9a8"],
        [0.49, "#9be9a8"],
        [0.50, "#40c463"],
        [0.74, "#40c463"],
        [0.75, "#216e39"],
        [1.0, "#216e39"],
    ]

    fig = go.Figure(
        data=[
            go.Heatmap(
                z=calendar_data["z_matrix"],
                x=calendar_data["week_labels"],
                y=calendar_data["weekday_labels"],
                text=calendar_data["hover_matrix"],
                hoverinfo="text",
                colorscale=colorscale,
                zmin=0,
                zmax=3,
                xgap=3,
                ygap=3,
                colorbar=dict(
                    title="Intensity",
                    tickvals=[0, 1, 2, 3],
                    ticktext=["None", "Low", "Medium", "High"],
                ),
            )
        ]
    )
    fig.update_layout(
        title=f"Daily Activity Calendar Heatmap ({calendar_data.get('developer_filter', 'All Developers')})",
        xaxis_title="Week Starting (Monday, UTC)",
        yaxis_title="Day of Week",
        yaxis=dict(autorange="reversed"),
        margin=dict(l=20, r=20, t=45, b=20),
        height=320,
    )
    return fig


def _render_sidebar_inputs(
    config: Any,
    st: Any,
) -> tuple[list[ActivityRecord] | None, str | None, str, int, int]:
    """Render sidebar controls for data input and threshold configuration."""
    st.sidebar.header("Data Input & Settings")
    source_mode = st.sidebar.radio(
        "Data Source",
        options=("Sample Dataset", "Upload JSON / CSV"),
        index=0,
    )

    records: list[ActivityRecord] | None = None
    error_message: str | None = None
    source_label = "Sample Dataset"

    if source_mode == "Sample Dataset":
        if not config.sample_data_file.exists():
            error_message = f"Sample dataset not found at {config.sample_data_file}."
        else:
            try:
                records = normalize_activity_records(load_activity_records(config.sample_data_file))
                source_label = f"Sample Dataset ({config.sample_data_file.name})"
            except (OSError, ValueError) as exc:
                error_message = f"Failed to load sample dataset: {exc}"
    else:
        uploaded_file = st.sidebar.file_uploader(
            "Upload Activity File (.json or .csv)",
            type=["json", "csv"],
            help=(
                "Required fields: session_id, developer_id, timestamp (ISO-8601), "
                "duration_minutes, activity_type."
            ),
        )
        if uploaded_file is None:
            source_label = "Upload JSON / CSV (awaiting file)"
        else:
            source_label = f"Uploaded File ({uploaded_file.name})"
            try:
                records = parse_uploaded_activity_file(
                    uploaded_file.name, uploaded_file.getvalue()
                )
            except ValueError as exc:
                error_message = str(exc)

    st.sidebar.subheader("Analyzer Thresholds")
    min_flow_minutes = int(
        st.sidebar.slider(
            "Min Flow Session (minutes)",
            min_value=10,
            max_value=90,
            value=int(config.analytics.min_flow_session_minutes),
            step=5,
        )
    )
    switch_threshold = int(
        st.sidebar.slider(
            "Context-Switch Threshold (/hour)",
            min_value=1,
            max_value=20,
            value=int(config.analytics.context_switch_threshold_per_hour),
            step=1,
        )
    )
    return records, error_message, source_label, min_flow_minutes, switch_threshold


def _apply_sidebar_filters(
    records: Sequence[ActivityRecord],
    st: Any,
) -> list[ActivityRecord]:
    """Render sidebar date, activity-type, and developer filters and return filtered records."""
    st.sidebar.subheader("Filters")
    if not records:
        return []

    dates = sorted({sortable_timestamp(r.timestamp).date() for r in records})
    min_date, max_date = dates[0], dates[-1]
    selected_dates = st.sidebar.date_input(
        "Date Range (UTC)",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date,
    )
    if isinstance(selected_dates, tuple) and len(selected_dates) == 2:
        start_date, end_date = selected_dates[0], selected_dates[1]
    else:
        start_date = end_date = selected_dates

    available_types = sorted({r.activity_type for r in records})
    selected_types = st.sidebar.multiselect(
        "Activity Types",
        options=available_types,
        default=available_types,
    )

    available_devs = sorted({(r.developer_id or "").strip() or "unknown" for r in records})
    selected_devs = st.sidebar.multiselect(
        "Developers",
        options=available_devs,
        default=available_devs,
    )

    return filter_activity_records(
        records,
        start_date=start_date,
        end_date=end_date,
        activity_types=selected_types,
        developer_ids=selected_devs,
    )


def render_dashboard() -> None:
    """Render the interactive CogniStream analytics dashboard in Streamlit."""
    try:
        import streamlit as st
    except ImportError as exc:
        raise RuntimeError(
            "Streamlit is not installed. Install analytics dependencies "
            "(`pip install -r requirements.txt`) to launch the web dashboard."
        ) from exc

    config = load_config()
    st.set_page_config(
        page_title=f"{config.app_name} — Analytics Dashboard",
        layout="wide",
    )

    st.title(f"{config.app_name} — Developer Analytics Dashboard")
    st.caption(
        f"v{config.version} | Rule-based Flow-State, Cognitive-Load & Productivity Trend Analytics"
    )

    records, load_error, source_label, min_flow_minutes, switch_threshold = _render_sidebar_inputs(
        config, st
    )

    # Data Input Status Section
    with st.expander(f"Data Input & Validation ({source_label})", expanded=bool(load_error)):
        st.markdown(
            "Upload `.json` (array of objects) or `.csv` activity logs with required columns: "
            "`session_id`, `developer_id`, `timestamp` (ISO-8601), `duration_minutes`, and "
            "`activity_type` (optional: `context_switches`, `interruption_count`, `notes`)."
        )
        if load_error:
            st.error(f"Validation Error: {load_error}")
            st.stop()
        if records is None:
            st.info("Select a JSON or CSV activity file in the sidebar to begin analysis.")
            st.stop()
        st.success(f"Loaded {len(records)} valid normalized record(s) from {source_label}.")

    filtered_records = _apply_sidebar_filters(records, st)
    if not filtered_records:
        st.warning(
            "No activity records match the current filters (or the dataset is empty). "
            "Adjust the date range, activity-type, or developer filters in the sidebar."
        )
        st.divider()
        st.header("13. Report & Export")
        st.info(
            "No valid filtered activity records are available for report export. "
            "Adjust the active filters or load valid records to download reports."
        )
        st.stop()

    unique_dates = sorted({sortable_timestamp(r.timestamp).date() for r in filtered_records})
    period_a_range: tuple[date, date] | None = None
    period_b_range: tuple[date, date] | None = None
    if len(unique_dates) >= 2:
        midpoint = len(unique_dates) // 2
        default_a = (unique_dates[0], unique_dates[midpoint - 1])
        default_b = (unique_dates[midpoint], unique_dates[-1])
        with st.sidebar.expander("Period Comparison Ranges", expanded=False):
            sel_a = st.date_input(
                "Period A (Baseline UTC)",
                value=default_a,
                min_value=unique_dates[0],
                max_value=unique_dates[-1],
                key="period_a_range",
            )
            sel_b = st.date_input(
                "Period B (Comparison UTC)",
                value=default_b,
                min_value=unique_dates[0],
                max_value=unique_dates[-1],
                key="period_b_range",
            )
            period_a_range = (
                sel_a if isinstance(sel_a, tuple) and len(sel_a) == 2 else (sel_a, sel_a)
            )
            period_b_range = (
                sel_b if isinstance(sel_b, tuple) and len(sel_b) == 2 else (sel_b, sel_b)
            )

    results = run_dashboard_analytics(
        filtered_records,
        min_flow_session_minutes=min_flow_minutes,
        context_switch_threshold_per_hour=switch_threshold,
        period_a=period_a_range,
        period_b=period_b_range,
    )
    flow_res = results["flow_state"]
    load_res = results["cognitive_load"]
    prod_res = results["productivity_trends"]
    quality_res = results["data_quality"]
    quality_rec_res = results["data_quality_recommendations"]
    comp_res = results["developer_comparison"]
    rhythm_res = results["work_rhythm"]
    workload_res = results["workload_distribution"]
    forecast_res = results["productivity_forecasting"]
    insights_res = results["automated_insights"]
    period_res = results["period_comparison"]

    # 1. Overview
    st.header("1. Overview")
    overview = extract_overview_metrics(filtered_records, flow_res)
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Activity Records", overview["total_records"])
    col2.metric("Total Working Minutes", f"{overview['total_working_minutes']:.1f} min")
    col3.metric("Average Session Duration", f"{overview['average_session_duration']:.1f} min")
    col4.metric("Uninterrupted Focus Sessions", overview["uninterrupted_focus_sessions"])

    st.divider()

    # 2. Flow-State Analytics
    st.header("2. Flow-State Analytics")
    flow_m = flow_res.metrics
    st.caption(
        "Identifies uninterrupted sessions meeting the minimum duration threshold and assigns "
        "transparent rule-based focus scores."
    )
    fcol1, fcol2, fcol3, fcol4 = st.columns(4)
    fcol1.metric(
        "Uninterrupted Work Duration",
        f"{flow_m['uninterrupted_duration_minutes']:.1f} min",
        f"{flow_m['uninterrupted_time_ratio'] * 100:.0f}% of total time",
    )
    fcol2.metric("Average Focus Score", f"{flow_m['average_focus_score']:.1f} / 100")
    fcol3.metric("Overall Focus Level", str(flow_m["overall_focus_level"]))
    fcol4.metric("Longest Uninterrupted", f"{flow_m['longest_uninterrupted_minutes']:.1f} min")

    chart_left, chart_right = st.columns(2)
    with chart_left:
        st.plotly_chart(build_flow_category_chart(flow_m), width="stretch")
    with chart_right:
        scores_fig = build_flow_session_scores_chart(flow_m)
        if scores_fig is not None:
            st.plotly_chart(scores_fig, width="stretch")

    with st.expander("Session Focus Breakdown & Explanations"):
        st.dataframe(flow_m["session_breakdown"], width="stretch", hide_index=True)

    st.divider()

    # 3. Cognitive Load Analytics
    st.header("3. Cognitive Load Analytics")
    load_m = load_res.metrics
    st.info(
        "Note: Cognitive load indicators below are rule-based heuristic estimates derived from "
        "activity metadata (context switches, interruptions, and session durations). They are "
        "**not** medical or scientifically validated cognitive measurements."
    )
    ccol1, ccol2, ccol3, ccol4 = st.columns(4)
    score_display = (
        f"{load_m['estimated_load_score']:.1f} / 100"
        if load_m["estimated_load_score"] is not None
        else "N/A"
    )
    ccol1.metric("Estimated Load Indicator", str(load_m["estimated_load_level"]), score_display)
    ccol2.metric("Context-Switch Frequency", f"{load_m['context_switches_per_hour']:.2f} / hr")
    ccol3.metric(
        "Interruptions",
        f"{load_m['total_interruptions']} total",
        f"{load_m['interruptions_per_hour']:.2f} / hr",
    )
    ccol4.metric(
        "Workload Fragmentation",
        str(load_m["fragmentation_level"]),
        f"Index: {load_m['fragmentation_index']:.2f}",
    )

    st.write(load_m["indicator_explanation"])

    lcol1, lcol2 = st.columns(2)
    with lcol1:
        int_fig = build_cognitive_interruptions_chart(load_m)
        if int_fig is not None:
            st.plotly_chart(int_fig, width="stretch")
    with lcol2:
        sw_fig = build_cognitive_switching_periods_chart(load_m)
        if sw_fig is not None:
            st.plotly_chart(sw_fig, width="stretch")
        else:
            st.success(
                f"No hourly windows exceeded the {load_m['threshold_per_hour']} switches/hr threshold."
            )

    if load_m["peak_interruption_session"] is not None:
        peak = load_m["peak_interruption_session"]
        st.caption(
            f"Peak interruption session: `{peak['session_id']}` ({peak['activity_type']}) "
            f"with {peak['interruption_count']} interruption(s)."
        )

    st.divider()

    # 4. Productivity Trends
    st.header("4. Productivity Trends")
    prod_m = prod_res.metrics
    pcol1, pcol2, pcol3, pcol4 = st.columns(4)
    pcol1.metric("Active Days", prod_m["active_days"], f"{prod_m['missing_days_count']} gap day(s)")
    pcol2.metric("Average Daily Duration", f"{prod_m['average_daily_minutes']:.1f} min")
    most_active = prod_m["most_active_day"]
    pcol3.metric(
        "Most Active Day",
        most_active["date"] if most_active else "N/A",
        f"{most_active['total_minutes']:.1f} min" if most_active else None,
    )
    pcol4.metric("Duration Trend", str(prod_m["trend_direction"]).replace("_", " ").title())

    tcol1, tcol2 = st.columns(2)
    with tcol1:
        daily_fig = build_productivity_daily_trend_chart(prod_m)
        if daily_fig is not None:
            st.plotly_chart(daily_fig, width="stretch")
    with tcol2:
        breakdown_fig = build_productivity_activity_breakdown_chart(prod_m)
        if breakdown_fig is not None:
            st.plotly_chart(breakdown_fig, width="stretch")

    if prod_m["developer_count"] > 1:
        st.subheader("Per-Developer Summary (Isolated)")
        dev_rows = [
            {
                "developer_id": dev_id,
                "records": summary["record_count"],
                "total_minutes": summary["total_minutes"],
                "active_days": summary["active_days"],
                "average_daily_minutes": summary["average_daily_minutes"],
                "most_active_day": summary["most_active_day"]["date"],
                "trend_direction": summary["trend_direction"],
            }
            for dev_id, summary in prod_m["developer_summaries"].items()
        ]
        st.dataframe(dev_rows, width="stretch", hide_index=True)

    if prod_m["missing_dates"]:
        st.caption(f"Days with no recorded activity in span: {', '.join(prod_m['missing_dates'])}")

    st.divider()

    # 5. Data Quality Profiling
    st.header("5. Data Quality Profiling")
    quality_m = quality_res.metrics
    st.caption(
        "Profiles timestamps, durations, overlaps, and unusual event counts as informational "
        "warnings without modifying or deleting original records."
    )
    qcol1, qcol2, qcol3, qcol4 = st.columns(4)
    qcol1.metric("Quality Status", str(quality_m["quality_status"]))
    qcol2.metric("Records Profiled", quality_m["total_records_profiled"])
    qcol3.metric(
        "Clean Records",
        quality_m["clean_record_count"],
        f"{quality_m['clean_record_ratio'] * 100:.0f}% without warnings",
    )
    qcol4.metric(
        "Total Warnings",
        quality_m["total_warnings"],
        f"{quality_m['overlapping_interval_count']} overlap(s)",
    )

    quality_fig = build_data_quality_warnings_chart(quality_m)
    if quality_fig is not None:
        st.plotly_chart(quality_fig, width="stretch")

    if quality_m["warnings"]:
        with st.expander(f"View Data Quality Warnings ({quality_m['total_warnings']})"):
            st.dataframe(quality_m["warnings"], width="stretch", hide_index=True)
    else:
        st.success("No data quality warnings were detected in the active filtered dataset.")

    st.subheader("Data Quality Recommendations")
    qrec_m = quality_rec_res.metrics
    qrec_items = qrec_m.get("recommendations") or []
    st.caption(
        f"{qrec_m.get('summary', '')} Original activity records remain unchanged in memory."
    )
    if not qrec_items:
        st.success("No corrective data-quality actions are currently recommended.")
    else:
        for rec in qrec_items:
            sessions_preview = ", ".join(rec.get("affected_session_ids", [])[:5]) or "None"
            st.markdown(
                f"- **[{rec['priority'].upper()} PRIORITY] {rec['title']}** "
                f"(Affected: {rec['affected_count']} | Sessions: `{sessions_preview}`) — "
                f"{rec['explanation']} *Recommended Action:* {rec['recommended_action']}"
            )

    st.divider()

    # 6. Developer Comparison
    st.header("6. Developer Comparison")
    comp_m = comp_res.metrics
    st.info(
        "Note: Developer comparison metrics describe recorded activity patterns normalized per "
        "active day and **do not** measure employee quality, skill, or actual human productivity. "
        "Private session notes are never exposed."
    )
    comp_col1, comp_col2, comp_col3 = st.columns(3)
    comp_col1.metric("Comparison Status", str(comp_m["comparison_status"]))
    comp_col2.metric("Developers in View", comp_m["developer_count"])
    comp_col3.metric(
        "Observation Periods",
        "Unequal Spans" if comp_m["unequal_observation_periods"] else "Uniform / Single",
    )

    if not comp_m["comparison_ready"]:
        st.warning(
            "Cross-developer comparison requires at least two developers in the active dataset. "
            "Upload a multi-developer dataset or broaden the sidebar developer filter."
        )
    else:
        if comp_m["unequal_observation_periods"]:
            st.caption(
                "Developers have different active-day counts or date ranges; per-active-day "
                "metrics are shown to avoid misleading raw-total comparisons."
            )
        if comp_m["low_volume_developers"]:
            st.caption(
                f"Low sample volume notice (<2 sessions or <30 min): "
                f"{', '.join(comp_m['low_volume_developers'])}."
            )

        cleft, cright = st.columns(2)
        with cleft:
            comp_fig = build_developer_comparison_chart(comp_m)
            if comp_fig is not None:
                st.plotly_chart(comp_fig, width="stretch")
        with cright:
            share_fig = build_developer_activity_share_chart(comp_m)
            if share_fig is not None:
                st.plotly_chart(share_fig, width="stretch")

        comparison_rows = [
            {
                "developer_id": p["developer_id"],
                "sessions": p["session_count"],
                "active_days": p["active_days"],
                "min_per_active_day": p["minutes_per_active_day"],
                "uninterrupted_min_per_day": p["uninterrupted_minutes_per_active_day"],
                "avg_session_min": p["average_session_duration_minutes"],
                "avg_focus_score": p["average_focus_score"],
                "switches_per_hr": p["context_switches_per_hour"],
                "low_data_volume": p["low_data_volume"],
            }
            for p in comp_m["developer_profiles"]
        ]
        st.dataframe(comparison_rows, width="stretch", hide_index=True)

    st.divider()

    # 7. Work Rhythm Analytics
    st.header("7. Work Rhythm Analytics")
    rhythm_m = rhythm_res.metrics
    st.info(
        "Note: All work rhythm timestamps are normalized to UTC. These metrics describe recorded "
        "activity timing patterns only and **do not** infer sleep schedules, health conditions, or "
        "personal wellbeing."
    )
    if rhythm_res.status == "insufficient_data":
        st.warning("Insufficient valid records for work rhythm analysis.")
    else:
        rcol1, rcol2, rcol3, rcol4 = st.columns(4)
        rcol1.metric("Peak Activity Hour", str(rhythm_m["peak_hour_label"] or "N/A"))
        rcol2.metric("Most Active Weekday", str(rhythm_m["most_active_weekday"] or "N/A"))
        rcol3.metric(
            "Active UTC Days",
            rhythm_m["active_days"],
            f"{rhythm_m['missing_days_count']} gap day(s)",
        )
        rcol4.metric("Timezone Standard", str(rhythm_m["timezone_standard"]))

        rh_left, rh_right = st.columns(2)
        with rh_left:
            hr_fig = build_work_rhythm_hourly_chart(rhythm_m)
            if hr_fig is not None:
                st.plotly_chart(hr_fig, width="stretch")
        with rh_right:
            wd_fig = build_work_rhythm_weekday_chart(rhythm_m)
            if wd_fig is not None:
                st.plotly_chart(wd_fig, width="stretch")

        with st.expander("Uninterrupted Sessions by Time Period (UTC)"):
            st.dataframe(rhythm_m["time_period_summary"], width="stretch", hide_index=True)

    st.divider()

    # 8. Workload Distribution Analytics
    st.header("8. Workload Distribution Analytics")
    workload_m = workload_res.metrics
    st.info(
        "Note: Workload distribution metrics summarize logged activity durations and statistical "
        "dispersion only. They **do not** diagnose burnout, health risks, or scientifically "
        "validated productivity."
    )
    if workload_res.status == "insufficient_data":
        st.warning("Insufficient positive-duration records for workload distribution analysis.")
    else:
        wcol1, wcol2, wcol3, wcol4 = st.columns(4)
        wcol1.metric(
            "Activity Concentration",
            str(workload_m["concentration_level"]),
            f"HHI: {workload_m['concentration_index']:.3f}",
        )
        wcol2.metric(
            "Dominant Activity",
            str(workload_m["dominant_activity_type"] or "N/A"),
            f"{workload_m['dominant_activity_share'] * 100:.1f}% of time",
        )
        wcol3.metric(
            "Positive Sessions",
            workload_m["positive_duration_sessions"],
            f"{workload_m['zero_duration_sessions_count']} zero-min",
        )
        high_days = workload_m["high_workload_days"]
        wcol4.metric(
            "High-Duration Days",
            len(high_days) if workload_m["statistical_baseline_available"] else "N/A",
            "Baseline >= 3 days" if not workload_m["statistical_baseline_available"] else None,
        )

        st.caption(
            f"{workload_m['explanations']['concentration']} "
            f"{workload_m['explanations']['high_workload_days']}"
        )

        wl_left, wl_right = st.columns(2)
        with wl_left:
            act_fig = build_workload_activity_distribution_chart(workload_m)
            if act_fig is not None:
                st.plotly_chart(act_fig, width="stretch")
        with wl_right:
            len_fig = build_workload_session_length_chart(workload_m)
            if len_fig is not None:
                st.plotly_chart(len_fig, width="stretch")

        with st.expander("Weekly Workload & High-Duration Days Summary"):
            st.dataframe(workload_m["weekly_workload"], width="stretch", hide_index=True)
            if high_days:
                st.subheader("Statistically High Activity-Duration Days")
                st.dataframe(high_days, width="stretch", hide_index=True)

    st.divider()

    # 9. Period-over-Period Comparison
    st.header("9. Period-over-Period Comparison")
    period_m = period_res.metrics
    st.caption(
        "Compares recorded activity, session duration, and focus metrics between Period A "
        "(baseline) and Period B (comparison) using sidebar Period Comparison Ranges."
    )
    if not period_m.get("comparison_ready"):
        st.info(
            str(
                (period_m.get("explanations") or {}).get(
                    "summary",
                    "Need at least two distinct UTC dates (or two populated date ranges) for period comparison.",
                )
            )
        )
    else:
        comps = period_m["comparisons"]
        tot_d = comps["total_duration_minutes"]
        unint_d = comps["uninterrupted_duration_minutes"]
        focus_d = comps["average_focus_score"]
        sw_d = comps["context_switches_per_hour"]

        p_col1, p_col2, p_col3, p_col4 = st.columns(4)
        p_col1.metric(
            "Total Duration (B vs A)",
            f"{tot_d['period_b']:.1f} min",
            f"{tot_d['absolute_change']:+.1f} min",
        )
        p_col2.metric(
            "Uninterrupted (B vs A)",
            f"{unint_d['period_b']:.1f} min",
            f"{unint_d['absolute_change']:+.1f} min",
        )
        p_col3.metric(
            "Avg Focus Score",
            f"{focus_d['period_b']:.1f}",
            f"{focus_d['absolute_change']:+.1f} pts",
        )
        p_col4.metric(
            "Context Switches / Hr",
            f"{sw_d['period_b']:.2f}",
            f"{sw_d['absolute_change']:+.2f}/hr",
        )
        st.write(period_m["explanations"]["summary"])
        period_fig = build_period_comparison_chart(period_m)
        if period_fig is not None:
            st.plotly_chart(period_fig, width="stretch")

    st.divider()

    # 10. Forecasting & Automated Insights
    st.header("10. Forecasting & Automated Insights")
    forecast_m = forecast_res.metrics
    insights_m = insights_res.metrics
    f_col, i_col = st.columns(2)
    with f_col:
        st.subheader("Short-Term Forecast (Estimated)")
        if not forecast_m.get("daily_forecast_available"):
            st.info(
                str(
                    forecast_m.get(
                        "daily_forecast_explanation",
                        "Need at least 3 active UTC days for short-term daily forecasting.",
                    )
                )
            )
        else:
            st.caption(
                f"{forecast_m['daily_forecast_explanation']} "
                "Estimates are statistical extrapolations, not guaranteed outcomes."
            )
            st.dataframe(
                forecast_m["estimated_daily_forecast"],
                width="stretch",
                hide_index=True,
            )
    with i_col:
        st.subheader("Automated Rule-Based Insights")
        ins_items = insights_m.get("insights") or []
        if not ins_items:
            st.info("No automated insights available for the current filtered dataset.")
        else:
            for item in ins_items[:5]:
                st.markdown(
                    f"- **[{item['severity'].upper()}] {item['title']}** — "
                    f"{item['observation']} *Suggestion:* {item['suggestion']}"
                )

    st.divider()

    # 11. Activity Calendar Heatmap
    st.header("11. Activity Calendar Heatmap")
    st.caption(
        "Calendar-grid view of daily working duration intensity (Low < 60m, Medium 60–179m, "
        "High >= 180m), including zero-activity days in the observed date span."
    )
    cal_devs = sorted({(r.developer_id or "").strip() or "unknown" for r in filtered_records})
    cal_dev_choice = st.selectbox(
        "Calendar Developer Scope",
        options=["All Developers", *cal_devs],
        index=0,
        key="calendar_developer_scope",
    )
    calendar_data = build_calendar_heatmap_data(
        filtered_records,
        developer_id=cal_dev_choice,
    )
    if calendar_data["status"] != "ready":
        st.info("No activity records available for the selected developer calendar view.")
    else:
        cal_c1, cal_c2, cal_c3, cal_c4 = st.columns(4)
        cal_c1.metric("Calendar Days", calendar_data["total_calendar_days"])
        cal_c2.metric("Active Days", calendar_data["active_days"])
        cal_c3.metric("Zero-Activity Days", calendar_data["zero_activity_days"])
        cal_c4.metric("High-Intensity Days", calendar_data["intensity_counts"]["High"])

        cal_fig = build_activity_calendar_heatmap_figure(calendar_data)
        if cal_fig is not None:
            st.plotly_chart(cal_fig, width="stretch")

        cal_dates = sorted(calendar_data["daily_entries"].keys())
        if cal_dates:
            selected_cal_date = st.selectbox(
                "Inspect Date Activity Summary (UTC)",
                options=cal_dates,
                index=len(cal_dates) - 1,
                key="calendar_inspect_date",
            )
            day_summary = get_calendar_day_summary(calendar_data, selected_cal_date)
            st.write(
                f"**{day_summary['date']} ({day_summary['weekday']})** — "
                f"Intensity: **{day_summary['intensity_level']}** | "
                f"Duration: **{day_summary['total_minutes']:.1f} min** | "
                f"Sessions: **{day_summary['session_count']}**"
            )
            if day_summary["sessions"]:
                st.dataframe(day_summary["sessions"], width="stretch", hide_index=True)
            else:
                st.info("No recorded activity on this calendar date.")

    st.divider()

    # 12. Session Explorer
    st.header("12. Session Explorer")
    st.caption(
        "Inspect individual recorded sessions within the active dataset, filter by developer, "
        "activity type, or UTC date range, sort by duration, interruptions, or context switches, "
        "and view session-level focus metrics."
    )
    exp_devs = sorted({(r.developer_id or "").strip() or "unknown" for r in filtered_records})
    exp_types = sorted({(r.activity_type or "").strip() or "unknown" for r in filtered_records})
    exp_col1, exp_col2, exp_col3, exp_col4 = st.columns(4)
    with exp_col1:
        exp_dev = st.selectbox(
            "Explorer Developer",
            options=["All Developers", *exp_devs],
            index=0,
            key="session_explorer_developer",
        )
    with exp_col2:
        exp_type = st.selectbox(
            "Explorer Activity Type",
            options=["All Types", *exp_types],
            index=0,
            key="session_explorer_activity_type",
        )
    with exp_col3:
        exp_sort_by = st.selectbox(
            "Sort Sessions By",
            options=list(VALID_SESSION_SORT_FIELDS),
            index=1,
            format_func=lambda field: {
                "timestamp": "Timestamp (UTC)",
                "duration_minutes": "Duration (min)",
                "interruption_count": "Interruptions",
                "context_switches": "Context Switches",
            }.get(field, field),
            key="session_explorer_sort_by",
        )
    with exp_col4:
        exp_sort_order = st.selectbox(
            "Sort Order",
            options=["Descending", "Ascending"],
            index=0,
            key="session_explorer_sort_order",
        )

    exp_start_date: date | None = None
    exp_end_date: date | None = None
    if unique_dates:
        exp_date_selection = st.date_input(
            "Explorer Date Range (UTC)",
            value=(unique_dates[0], unique_dates[-1]),
            min_value=unique_dates[0],
            max_value=unique_dates[-1],
            key="session_explorer_date_range",
        )
        if isinstance(exp_date_selection, tuple) and len(exp_date_selection) == 2:
            exp_start_date, exp_end_date = exp_date_selection
        elif isinstance(exp_date_selection, date):
            exp_start_date = exp_date_selection
            exp_end_date = exp_date_selection

    explorer_rows = build_session_explorer_rows(
        filtered_records,
        flow_res,
        developer_id=exp_dev,
        activity_type=exp_type,
        start_date=exp_start_date,
        end_date=exp_end_date,
        sort_by=exp_sort_by,
        ascending=(exp_sort_order == "Ascending"),
    )
    if not explorer_rows:
        st.info("No activity sessions match the selected Session Explorer filters.")
    else:
        st.dataframe(
            build_session_table_rows(explorer_rows),
            width="stretch",
            hide_index=True,
        )
        selected_session_id = st.selectbox(
            "Select Session for Detailed Inspection",
            options=[row["session_id"] for row in explorer_rows],
            index=0,
            key="session_explorer_selected_session",
        )
        detail = get_session_detail(explorer_rows, selected_session_id)
        if detail is not None:
            st.subheader(f"Session Detail: {detail['session_id']}")
            det_c1, det_c2, det_c3, det_c4 = st.columns(4)
            det_c1.metric(
                "Duration (min)",
                f"{detail['duration_minutes']:.1f}"
                if detail["duration_minutes"] is not None
                else "N/A",
            )
            det_c2.metric(
                "Interruptions",
                str(detail["interruption_count"])
                if detail["interruption_count"] is not None
                else "N/A",
            )
            det_c3.metric(
                "Context Switches",
                str(detail["context_switches"])
                if detail["context_switches"] is not None
                else "N/A",
            )
            det_c4.metric(
                "Focus Score",
                f"{detail['focus_score']:.1f} / 100"
                if detail["focus_score"] is not None
                else "Unavailable",
            )
            st.write(
                f"**Developer:** {detail['developer_id']} | "
                f"**Activity Type:** {detail['activity_type']} | "
                f"**Timestamp (UTC):** {detail['timestamp_utc']} | "
                f"**Focus Level:** {detail['focus_level']} | "
                f"**Uninterrupted:** "
                f"{'Yes' if detail['is_uninterrupted'] is True else ('No' if detail['is_uninterrupted'] is False else 'Unknown')}"
            )
            st.write(f"**Focus Metric Explanation:** {detail['focus_explanation']}")
            st.write(f"**Session Notes:** {detail['notes_display']}")

    st.divider()

    # 13. Report & Export
    st.header("13. Report & Export")
    st.caption(
        f"Download structured reports for the active dataset ({len(filtered_records)} filtered "
        f"record(s) from {source_label})."
    )
    pcol1, pcol2 = st.columns(2)
    with pcol1:
        anonymize_developers = st.checkbox(
            "Anonymize Developer IDs (e.g., Developer 1, Developer 2)",
            value=False,
            key="export_anonymize_developers",
        )
    with pcol2:
        redact_notes = st.checkbox(
            "Redact Private Session Notes",
            value=False,
            key="export_redact_notes",
        )
    if anonymize_developers or redact_notes:
        st.info(PRIVACY_LIMITATIONS_NOTE)

    report_downloads = build_dashboard_report_downloads(
        filtered_records,
        results,
        anonymize_developers=anonymize_developers,
        redact_notes=redact_notes,
        min_flow_session_minutes=min_flow_minutes,
        context_switch_threshold_per_hour=switch_threshold,
        period_a=period_a_range,
        period_b=period_b_range,
    )
    dcol1, dcol2, dcol3, dcol4 = st.columns(4)
    with dcol1:
        st.download_button(
            label="Download JSON Report",
            data=report_downloads["json"],
            file_name="cognistream_report.json",
            mime="application/json",
            width="stretch",
        )
    with dcol2:
        st.download_button(
            label="Download CSV Report",
            data=report_downloads["csv"],
            file_name="cognistream_report.csv",
            mime="text/csv",
            width="stretch",
        )
    with dcol3:
        st.download_button(
            label="Download Markdown Report",
            data=report_downloads["markdown"],
            file_name="cognistream_report.md",
            mime="text/markdown",
            width="stretch",
        )
    with dcol4:
        st.download_button(
            label="Download PDF Report",
            data=report_downloads["pdf"],
            file_name="cognistream_report.pdf",
            mime="application/pdf",
            width="stretch",
        )


if __name__ == "__main__":
    render_dashboard()
