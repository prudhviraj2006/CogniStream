"""Tests for interactive Streamlit dashboard helpers and visualization builders."""

from datetime import date, datetime, timezone
import json
from pathlib import Path

import pytest

from cognistream.data import ActivityRecord
from cognistream.ui.dashboard import (
    build_cognitive_interruptions_chart,
    build_cognitive_switching_periods_chart,
    build_dashboard_report_downloads,
    build_data_quality_warnings_chart,
    build_developer_activity_share_chart,
    build_developer_comparison_chart,
    build_flow_category_chart,
    build_flow_session_scores_chart,
    build_productivity_activity_breakdown_chart,
    build_productivity_daily_trend_chart,
    build_period_comparison_chart,
    build_work_rhythm_hourly_chart,
    build_work_rhythm_weekday_chart,
    build_workload_activity_distribution_chart,
    build_workload_session_length_chart,
    extract_overview_metrics,
    filter_activity_records,
    parse_uploaded_activity_file,
    run_dashboard_analytics,
)


def _sample_records() -> list[ActivityRecord]:
    return [
        ActivityRecord(
            session_id="s1",
            developer_id="alice",
            timestamp=datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc),
            duration_minutes=50.0,
            activity_type="deep_coding",
            context_switches=1,
            interruption_count=0,
        ),
        ActivityRecord(
            session_id="s2",
            developer_id="alice",
            timestamp=datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc),
            duration_minutes=20.0,
            activity_type="code_review",
            context_switches=4,
            interruption_count=2,
        ),
        ActivityRecord(
            session_id="s3",
            developer_id="bob",
            timestamp=datetime(2026, 12, 15, 11, 0, tzinfo=timezone.utc),
            duration_minutes=40.0,
            activity_type="debugging",
            context_switches=2,
            interruption_count=1,
        ),
    ]


def test_parse_uploaded_valid_json_and_csv() -> None:
    json_payload = json.dumps(
        [
            {
                "session_id": "u1",
                "developer_id": "dev-1",
                "timestamp": "2026-12-15T09:00:00Z",
                "duration_minutes": 45,
                "activity_type": "deep_coding",
                "context_switches": 1,
                "interruption_count": 0,
            }
        ]
    ).encode("utf-8")
    parsed_json = parse_uploaded_activity_file("sessions.json", json_payload)
    assert len(parsed_json) == 1
    assert parsed_json[0].session_id == "u1"

    csv_payload = (
        "session_id,developer_id,timestamp,duration_minutes,activity_type,context_switches,interruption_count\n"
        "c1,dev-2,2026-12-15T10:00:00Z,30,code_review,3,1\n"
    ).encode("utf-8")
    parsed_csv = parse_uploaded_activity_file("sessions.csv", csv_payload)
    assert len(parsed_csv) == 1
    assert parsed_csv[0].activity_type == "code_review"


def test_parse_uploaded_invalid_and_empty_inputs() -> None:
    with pytest.raises(ValueError, match="Unsupported file type"):
        parse_uploaded_activity_file("notes.txt", b"hello")

    with pytest.raises(ValueError, match="empty"):
        parse_uploaded_activity_file("empty.json", b"")

    with pytest.raises(ValueError, match="UTF-8"):
        parse_uploaded_activity_file("bad.json", b"\xff\xfe")

    with pytest.raises(ValueError, match="Invalid JSON"):
        parse_uploaded_activity_file("broken.json", b"{not valid json")

    with pytest.raises(ValueError, match="zero valid"):
        parse_uploaded_activity_file("empty_list.json", b"[]")

    with pytest.raises(ValueError, match="Missing required activity fields"):
        parse_uploaded_activity_file(
            "missing_fields.csv",
            b"session_id,developer_id\ns1,dev-1\n",
        )


def test_filter_activity_records_by_date_type_and_developer() -> None:
    records = _sample_records()

    date_filtered = filter_activity_records(
        records,
        start_date=date(2026, 12, 15),
        end_date=date(2026, 12, 15),
    )
    assert [r.session_id for r in date_filtered] == ["s2", "s3"]

    type_filtered = filter_activity_records(records, activity_types=["deep_coding", "debugging"])
    assert [r.session_id for r in type_filtered] == ["s1", "s3"]

    dev_filtered = filter_activity_records(records, developer_ids=["alice"])
    assert [r.session_id for r in dev_filtered] == ["s1", "s2"]

    empty_filtered = filter_activity_records(records, activity_types=[])
    assert empty_filtered == []


def test_dashboard_analytics_overview_and_plotly_charts() -> None:
    records = _sample_records()
    results = run_dashboard_analytics(records, min_flow_session_minutes=25, context_switch_threshold_per_hour=6)

    assert results["flow_state"].status == "rule_based"
    assert results["cognitive_load"].status == "rule_based"
    assert results["productivity_trends"].status == "rule_based"
    assert results["data_quality"].status == "rule_based"
    assert results["developer_comparison"].status == "rule_based"
    assert results["developer_comparison"].metrics["comparison_ready"] is True
    assert results["work_rhythm"].status == "rule_based"
    assert results["workload_distribution"].status == "rule_based"

    overview = extract_overview_metrics(records, results["flow_state"])
    assert overview == {
        "total_records": 3,
        "total_working_minutes": 110.0,
        "average_session_duration": 36.67,
        "uninterrupted_focus_sessions": 1,
    }

    flow_cat_fig = build_flow_category_chart(results["flow_state"].metrics)
    flow_score_fig = build_flow_session_scores_chart(results["flow_state"].metrics)
    int_fig = build_cognitive_interruptions_chart(results["cognitive_load"].metrics)
    switch_fig = build_cognitive_switching_periods_chart(results["cognitive_load"].metrics)
    daily_fig = build_productivity_daily_trend_chart(results["productivity_trends"].metrics)
    breakdown_fig = build_productivity_activity_breakdown_chart(
        results["productivity_trends"].metrics
    )
    quality_fig = build_data_quality_warnings_chart(results["data_quality"].metrics)
    comp_fig = build_developer_comparison_chart(results["developer_comparison"].metrics)
    share_fig = build_developer_activity_share_chart(results["developer_comparison"].metrics)
    rhythm_hr_fig = build_work_rhythm_hourly_chart(results["work_rhythm"].metrics)
    rhythm_wd_fig = build_work_rhythm_weekday_chart(results["work_rhythm"].metrics)
    workload_act_fig = build_workload_activity_distribution_chart(
        results["workload_distribution"].metrics
    )
    workload_len_fig = build_workload_session_length_chart(
        results["workload_distribution"].metrics
    )
    period_fig = build_period_comparison_chart(results["period_comparison"].metrics)

    assert results["productivity_forecasting"].status == "insufficient_data"
    assert results["automated_insights"].status == "rule_based"
    assert results["period_comparison"].status == "rule_based"
    assert len(flow_cat_fig.data) == 1
    assert flow_score_fig is not None and len(flow_score_fig.data) == 1
    assert int_fig is not None and len(int_fig.data) == 1
    assert switch_fig is not None and len(switch_fig.data) == 1
    assert daily_fig is not None and len(daily_fig.data) == 1
    assert breakdown_fig is not None and len(breakdown_fig.data) == 3
    assert quality_fig is not None and len(quality_fig.data) == 1
    assert comp_fig is not None and len(comp_fig.data) == 2
    assert share_fig is not None and len(share_fig.data) == 3
    assert rhythm_hr_fig is not None and len(rhythm_hr_fig.data) == 1
    assert rhythm_wd_fig is not None and len(rhythm_wd_fig.data) == 2
    assert workload_act_fig is not None and len(workload_act_fig.data) == 1
    assert workload_len_fig is not None and len(workload_len_fig.data) == 1
    assert period_fig is not None and len(period_fig.data) == 2


def test_dashboard_handles_empty_dataset_gracefully() -> None:
    results = run_dashboard_analytics([])
    overview = extract_overview_metrics([], results["flow_state"])

    assert results["flow_state"].status == "insufficient_data"
    assert results["cognitive_load"].status == "insufficient_data"
    assert results["productivity_trends"].status == "insufficient_data"
    assert overview == {
        "total_records": 0,
        "total_working_minutes": 0.0,
        "average_session_duration": 0.0,
        "uninterrupted_focus_sessions": 0,
    }

    assert build_flow_session_scores_chart(results["flow_state"].metrics) is None
    assert build_cognitive_interruptions_chart(results["cognitive_load"].metrics) is None
    assert build_cognitive_switching_periods_chart(results["cognitive_load"].metrics) is None
    assert build_productivity_daily_trend_chart(results["productivity_trends"].metrics) is None
    assert build_productivity_activity_breakdown_chart(results["productivity_trends"].metrics) is None
    assert build_data_quality_warnings_chart(results["data_quality"].metrics) is None
    assert build_developer_comparison_chart(results["developer_comparison"].metrics) is None
    assert build_developer_activity_share_chart(results["developer_comparison"].metrics) is None
    assert build_work_rhythm_hourly_chart(results["work_rhythm"].metrics) is None
    assert build_work_rhythm_weekday_chart(results["work_rhythm"].metrics) is None
    assert build_workload_activity_distribution_chart(results["workload_distribution"].metrics) is None
    assert build_workload_session_length_chart(results["workload_distribution"].metrics) is None
    assert build_period_comparison_chart(results["period_comparison"].metrics) is None


def test_streamlit_app_renders_sample_and_upload_mode_without_errors() -> None:
    from streamlit.testing.v1 import AppTest

    dashboard_path = (
        Path(__file__).resolve().parents[1] / "src" / "cognistream" / "ui" / "dashboard.py"
    )
    app = AppTest.from_file(dashboard_path, default_timeout=30)
    app.run()

    assert not app.exception
    headers = [header.value for header in app.main.header]
    assert "1. Overview" in headers
    assert "2. Flow-State Analytics" in headers
    assert "3. Cognitive Load Analytics" in headers
    assert "4. Productivity Trends" in headers
    assert "5. Data Quality Profiling" in headers
    assert "6. Developer Comparison" in headers
    assert "7. Work Rhythm Analytics" in headers
    assert "8. Workload Distribution Analytics" in headers
    assert "9. Period-over-Period Comparison" in headers
    assert "10. Forecasting & Automated Insights" in headers
    assert "11. Activity Calendar Heatmap" in headers
    assert "12. Session Explorer" in headers
    assert "13. Report & Export" in headers
    assert any(sub.value == "Data Quality Recommendations" for sub in app.main.subheader)
    assert any(sub.value.startswith("Session Detail:") for sub in app.main.subheader)
    # Verify download buttons exist in the rendered app tree (JSON, CSV, Markdown, PDF)
    dl_buttons = app.get("download_button")
    assert len(dl_buttons) == 4

    # Enable privacy checkboxes in Report & Export -> renders cleanly with privacy notice
    app.checkbox[0].set_value(True).run()
    app.checkbox[1].set_value(True).run()
    assert not app.exception
    assert any("do not guarantee complete anonymity" in info.value for info in app.info)

    # Clear all activity types -> shows empty-filter warning and export guidance without crashing
    app.sidebar.multiselect[0].set_value([]).run()
    assert not app.exception
    assert len(app.get("download_button")) == 0
    assert any("No valid filtered activity records" in info.value for info in app.info)

    # Switch to upload mode with no uploaded file -> should prompt for upload, not silently render sample data
    app.sidebar.radio[0].set_value("Upload JSON / CSV").run()
    assert not app.exception
    assert len(app.main.header) == 0
    assert any("Select a JSON or CSV" in info.value for info in app.info)


def test_dashboard_report_downloads_respect_filters_and_empty_data() -> None:
    records = _sample_records()
    filtered = filter_activity_records(records, developer_ids=["alice"])
    results = run_dashboard_analytics(filtered)

    downloads = build_dashboard_report_downloads(filtered, results)
    parsed_json = json.loads(downloads["json"])
    assert parsed_json["dataset_summary"]["record_count"] == 2
    assert parsed_json["dataset_summary"]["total_duration_minutes"] == 70.0
    analyzers_in_json = [item["analyzer"] for item in parsed_json["analytics_results"]]
    assert analyzers_in_json == [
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
    ]
    assert "s1" in downloads["markdown"]
    assert "s3" not in downloads["markdown"]
    assert "## Data Quality Profiling" in downloads["markdown"]
    assert "## Data Quality Recommendations" in downloads["markdown"]
    assert "## Developer Comparison" in downloads["markdown"]
    assert "## Work Rhythm Analytics" in downloads["markdown"]
    assert "## Workload Distribution Analytics" in downloads["markdown"]
    assert "## Period-over-Period Comparison" in downloads["markdown"]
    assert "## Automated Productivity Insights" in downloads["markdown"]
    assert "dataset_summary,record_count,2" in downloads["csv"]
    assert "data_quality," in downloads["csv"]
    assert "data_quality_recommendations," in downloads["csv"]
    assert "developer_comparison," in downloads["csv"]
    assert "work_rhythm," in downloads["csv"]
    assert "workload_distribution," in downloads["csv"]
    assert "period_comparison," in downloads["csv"]
    assert isinstance(downloads["pdf"], bytes)
    assert downloads["pdf"].startswith(b"%PDF-1.4")
    assert downloads["pdf"].rstrip().endswith(b"%%EOF")

    # Empty downloads still produce valid PDF bytes without errors
    empty_results = run_dashboard_analytics([])
    empty_downloads = build_dashboard_report_downloads([], empty_results)
    empty_json = json.loads(empty_downloads["json"])
    assert empty_json["dataset_summary"]["record_count"] == 0
    assert "Insufficient Data" in empty_downloads["markdown"]
    assert "insufficient_data" in empty_downloads["csv"]
    assert empty_downloads["pdf"].startswith(b"%PDF-1.4")

    # Multi-developer report renders comparison charts cleanly
    multi_results = run_dashboard_analytics(records)
    multi_downloads = build_dashboard_report_downloads(records, multi_results)
    assert "alice" in multi_downloads["markdown"]
    assert "bob" in multi_downloads["markdown"]

    # Privacy-enabled downloads anonymize developer IDs & preserve original records
    anon_downloads = build_dashboard_report_downloads(
        records,
        multi_results,
        anonymize_developers=True,
        redact_notes=True,
    )
    assert "alice" not in anon_downloads["json"]
    assert "bob" not in anon_downloads["json"]
    assert "alice" not in anon_downloads["csv"]
    assert "alice" not in anon_downloads["markdown"]
    assert "alice" not in anon_downloads["pdf"].decode("latin-1", errors="ignore")
    assert "Developer 1" in anon_downloads["markdown"]
    assert "Developer 2" in anon_downloads["markdown"]
    assert records[0].developer_id == "alice"

    empty_results = run_dashboard_analytics([])
    empty_downloads = build_dashboard_report_downloads([], empty_results)
    empty_json = json.loads(empty_downloads["json"])
    assert empty_json["dataset_summary"]["record_count"] == 0
    assert "Insufficient Data" in empty_downloads["markdown"]
    assert "insufficient_data" in empty_downloads["csv"]
