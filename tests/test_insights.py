"""Tests for automated rule-based productivity insights."""

from datetime import datetime, timedelta, timezone
import json

import pytest

from cognistream.analytics import ProductivityInsightsAnalyzer
from cognistream.data import ActivityRecord


def _make_record(
    session_id: str,
    day_offset: int,
    hour: int,
    duration_minutes: float,
    activity_type: str = "deep_coding",
    context_switches: int = 0,
    interruption_count: int = 0,
) -> ActivityRecord:
    ts = datetime(2026, 12, 14, hour, 0, tzinfo=timezone.utc) + timedelta(days=day_offset)
    return ActivityRecord(
        session_id=session_id,
        developer_id="dev-1",
        timestamp=ts,
        duration_minutes=duration_minutes,
        activity_type=activity_type,
        context_switches=context_switches,
        interruption_count=interruption_count,
    )


def test_insights_detects_switching_interruptions_trends_rhythm_and_workload() -> None:
    # Multi-day dataset: increasing daily duration, high-switching short sessions, concentrated deep_coding,
    # and 1 statistically high-duration day (240m vs 45m/60m/60m)
    records = [
        _make_record("s1", 0, 9, 45.0, "deep_coding", context_switches=1, interruption_count=0),
        _make_record("s2", 1, 10, 15.0, "code_review", context_switches=5, interruption_count=3),
        _make_record("s3", 1, 11, 15.0, "code_review", context_switches=4, interruption_count=2),
        _make_record("s4", 2, 9, 60.0, "deep_coding", context_switches=0, interruption_count=0),
        _make_record("s5", 3, 9, 240.0, "deep_coding", context_switches=1, interruption_count=0),
    ]

    result = ProductivityInsightsAnalyzer(
        min_flow_session_minutes=25,
        context_switch_threshold_per_hour=6,
        interruption_threshold_per_hour=3.0,
    ).analyze(records)

    assert result.status == "rule_based"
    assert result.record_count == 5
    m = result.metrics

    assert m["low_sample_confidence"] is False
    assert m["insight_count"] >= 5

    ids = {item["insight_id"] for item in m["insights"]}
    assert "cognitive_frequent_context_switching" in ids
    assert "cognitive_interruption_pattern" in ids
    assert "productivity_duration_increasing" in ids
    assert "work_rhythm_peak_timing" in ids
    assert "workload_high_concentration" in ids
    assert "workload_statistically_high_days" in ids

    # Every insight must include actionable suggestion and non-empty evidence
    for item in m["insights"]:
        assert item["observation"]
        assert item["suggestion"]
        assert isinstance(item["evidence"], dict) and len(item["evidence"]) > 0

    insights_text = json.dumps(m["insights"]).lower()
    assert "burnout" not in insights_text
    assert "depression" not in insights_text
    assert "no medical, mental-health, or burnout claims" in m["methodology_disclaimer"].lower()
    assert "no external ai apis" in result.notes.lower()


def test_insights_positive_high_flow_low_fragmentation_dataset() -> None:
    records = [
        _make_record("f1", 0, 9, 60.0, "deep_coding", context_switches=0, interruption_count=0),
        _make_record("f2", 1, 9, 60.0, "code_review", context_switches=1, interruption_count=0),
    ]

    result = ProductivityInsightsAnalyzer().analyze(records)
    ids = {item["insight_id"] for item in result.metrics["insights"]}

    assert "flow_strong_uninterrupted_share" in ids
    assert "cognitive_low_fragmentation" in ids
    assert "productivity_duration_stable" in ids
    assert result.metrics["severity_counts"]["positive"] >= 2


def test_insights_handles_empty_sparse_and_invalid_data_gracefully() -> None:
    empty_res = ProductivityInsightsAnalyzer().analyze([])
    assert empty_res.status == "insufficient_data"
    assert empty_res.record_count == 0
    assert empty_res.metrics["insight_count"] == 0
    assert empty_res.metrics["insights"] == []
    assert empty_res.metrics["low_sample_confidence"] is True

    # Single short 10-minute interrupted record -> low_sample_confidence + skipped multi-day checks
    sparse_res = ProductivityInsightsAnalyzer().analyze(
        [_make_record("tiny", 0, 9, 10.0, "triage", context_switches=2, interruption_count=1)]
    )
    assert sparse_res.status == "rule_based"
    assert sparse_res.metrics["low_sample_confidence"] is True
    assert len(sparse_res.metrics["skipped_checks"]) == 2
    assert any(
        item["insight_id"] == "flow_no_uninterrupted_sessions"
        for item in sparse_res.metrics["insights"]
    )

    bad_ts = ActivityRecord(
        session_id="bad",
        developer_id="dev-1",
        timestamp=None,  # type: ignore[arg-type]
        duration_minutes=30.0,
        activity_type="coding",
    )
    bad_res = ProductivityInsightsAnalyzer().analyze([bad_ts])
    assert bad_res.status == "insufficient_data"
    assert bad_res.metrics["skipped_invalid_records"] == 1


def test_insights_rejects_invalid_thresholds() -> None:
    with pytest.raises(ValueError):
        ProductivityInsightsAnalyzer(min_flow_session_minutes=0)
    with pytest.raises(ValueError):
        ProductivityInsightsAnalyzer(context_switch_threshold_per_hour=0)
    with pytest.raises(ValueError):
        ProductivityInsightsAnalyzer(interruption_threshold_per_hour=0)
