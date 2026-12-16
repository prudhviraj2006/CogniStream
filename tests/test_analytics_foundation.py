"""Tests for baseline analytics interfaces and reporting scaffolds."""

from datetime import datetime, timezone
from pathlib import Path

from cognistream.analytics import (
    CognitiveLoadAnalyzer,
    FlowStateAnalyzer,
    ProductivityAnalyzer,
)
from cognistream.data import ActivityRecord, summarize_records
from cognistream.reporting import build_chart_spec, build_report_payload, export_report_json


def _sample_records() -> list[ActivityRecord]:
    return [
        ActivityRecord(
            session_id="a1",
            developer_id="dev-1",
            timestamp=datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc),
            duration_minutes=45,
            activity_type="deep_coding",
            context_switches=1,
            interruption_count=0,
        ),
        ActivityRecord(
            session_id="a2",
            developer_id="dev-1",
            timestamp=datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc),
            duration_minutes=20,
            activity_type="code_review",
            context_switches=4,
            interruption_count=2,
        ),
    ]


def test_baseline_analyzers_and_reporting(tmp_path: Path) -> None:
    records = _sample_records()
    flow_res = FlowStateAnalyzer(min_flow_session_minutes=25).analyze(records)
    load_res = CognitiveLoadAnalyzer(context_switch_threshold_per_hour=6).analyze(records)
    prod_res = ProductivityAnalyzer().analyze(records)

    assert flow_res.status == "rule_based"
    assert flow_res.metrics["eligible_uninterrupted_sessions"] == 1

    assert load_res.status == "rule_based"
    assert load_res.metrics["total_context_switches"] == 5
    assert load_res.metrics["total_interruptions"] == 2

    assert prod_res.status == "rule_based"
    assert prod_res.metrics["total_minutes"] == 65.0
    assert prod_res.metrics["minutes_by_activity_type"] == {
        "code_review": 20.0,
        "deep_coding": 45.0,
    }

    chart_spec = build_chart_spec(flow_res)
    assert "flow_state" in str(chart_spec["title"])

    payload = build_report_payload(summarize_records(records), [flow_res, load_res, prod_res])
    out_file = export_report_json(payload, tmp_path / "report.json")
    assert out_file.exists()
