"""Tests for JSON, CSV, and Markdown report generation and file exports."""

import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path

from cognistream.analytics import (
    AnalyticsResult,
    CognitiveLoadAnalyzer,
    DataQualityProfiler,
    DeveloperComparisonAnalyzer,
    FlowStateAnalyzer,
    ProductivityAnalyzer,
    WorkRhythmAnalyzer,
    WorkloadDistributionAnalyzer,
)
from cognistream.data import ActivityRecord, DatasetSummary, summarize_records
from cognistream.reporting import (
    METHODOLOGY_NOTE,
    build_report_payload,
    export_report_csv,
    export_report_json,
    export_report_markdown,
    format_report_csv,
    format_report_json,
    format_report_markdown,
)


def _sample_records() -> list[ActivityRecord]:
    return [
        ActivityRecord(
            session_id="sess|1",
            developer_id="dev-1",
            timestamp=datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc),
            duration_minutes=50.0,
            activity_type="deep_coding, core",
            context_switches=1,
            interruption_count=0,
            notes='Handled "edge case"\nwith pipe | char',
        ),
        ActivityRecord(
            session_id="sess-2",
            developer_id="dev-1",
            timestamp=datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc),
            duration_minutes=20.0,
            activity_type="code_review",
            context_switches=4,
            interruption_count=2,
        ),
    ]


def test_json_csv_and_markdown_exports_with_full_analytics(tmp_path: Path) -> None:
    records = _sample_records()
    results = [
        FlowStateAnalyzer().analyze(records),
        CognitiveLoadAnalyzer().analyze(records),
        ProductivityAnalyzer().analyze(records),
        DataQualityProfiler().analyze(records),
        DeveloperComparisonAnalyzer().analyze(records),
        WorkRhythmAnalyzer().analyze(records),
        WorkloadDistributionAnalyzer().analyze(records),
    ]
    payload = build_report_payload(summarize_records(records), results)

    # JSON compatibility & file export
    json_path = export_report_json(payload, tmp_path / "out" / "report.json")
    assert json_path.exists()
    loaded_json = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded_json["stage"] == "initial_foundation"
    assert loaded_json["dataset_summary"]["record_count"] == 2
    assert loaded_json["methodology_note"] == METHODOLOGY_NOTE
    assert json_path.read_text(encoding="utf-8") == format_report_json(payload)

    # CSV export & structure correctness (including commas/quotes/newlines safety)
    csv_path = export_report_csv(payload, tmp_path / "out" / "report.csv")
    assert csv_path.exists()
    csv_text = csv_path.read_text(encoding="utf-8")
    assert csv_text == format_report_csv(payload)

    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert rows[0]["section"] == "metadata"
    assert any(r["section"] == "dataset_summary" and r["metric"] == "record_count" and r["value"] == "2" for r in rows)
    assert any(r["section"] == "flow_state" and r["metric"] == "flow_state.eligible_uninterrupted_sessions" and r["value"] == "1" for r in rows)
    assert any(r["section"] == "cognitive_load" and r["metric"] == "cognitive_load.total_interruptions" and r["value"] == "2" for r in rows)
    assert any(r["section"] == "productivity_trends" and r["metric"] == "productivity_trends.total_minutes" and r["value"] == "70.0" for r in rows)
    assert any(r["section"] == "methodology" and "rule-based estimates" in r["value"] for r in rows)

    # Markdown export & content correctness (with escaped pipe/newlines in tables)
    md_path = export_report_markdown(payload, tmp_path / "out" / "report.md")
    assert md_path.exists()
    md_text = md_path.read_text(encoding="utf-8")
    assert md_text == format_report_markdown(payload)
    assert "# CogniStream Analytics Report" in md_text
    assert "## Dataset Summary" in md_text
    assert "## Flow-State Analytics" in md_text
    assert "## Cognitive Load Analytics" in md_text
    assert "## Productivity Trends" in md_text
    assert "## Data Quality Profiling" in md_text
    assert "## Developer Comparison" in md_text
    assert "## Work Rhythm Analytics" in md_text
    assert "## Workload Distribution Analytics" in md_text
    assert "## Methodology & Limitations" in md_text
    assert "rule-based estimates" in md_text
    assert "sess\\|1" in md_text
    assert "2026-12-16" in md_text


def test_exports_handle_empty_and_incomplete_results_safely(tmp_path: Path) -> None:
    empty_summary = DatasetSummary(record_count=0, total_duration_minutes=0.0, activity_types=())
    empty_results = [
        FlowStateAnalyzer().analyze([]),
        CognitiveLoadAnalyzer().analyze([]),
        ProductivityAnalyzer().analyze([]),
    ]
    empty_payload = build_report_payload(empty_summary, empty_results)

    csv_text = format_report_csv(empty_payload)
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert any(r["section"] == "flow_state" and r["metric"] == "status" and r["value"] == "insufficient_data" for r in rows)
    assert any(r["section"] == "cognitive_load" and r["metric"] == "cognitive_load.estimated_load_score" and r["value"] == "" for r in rows)

    md_text = format_report_markdown(empty_payload)
    assert "- **Record Count:** 0" in md_text
    assert "Insufficient Data" in md_text

    # Completely minimal/incomplete custom payload with missing optional fields and None values
    minimal_payload = {
        "generated_at": None,
        "dataset_summary": None,
        "analytics_results": [
            AnalyticsResult(analyzer="custom", status="incomplete", record_count=0, metrics={"empty_dict": {}}).__dict__
        ],
    }
    minimal_csv = export_report_csv(minimal_payload, tmp_path / "minimal.csv").read_text(encoding="utf-8")
    minimal_md = export_report_markdown(minimal_payload, tmp_path / "minimal.md").read_text(encoding="utf-8")
    assert "Dataset summary unavailable" in minimal_csv
    assert "No flow-state analytics results available." in minimal_md
    assert "No cognitive-load analytics results available." in minimal_md
    assert "No productivity trend results available." in minimal_md
