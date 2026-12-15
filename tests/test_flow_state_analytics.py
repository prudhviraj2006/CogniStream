"""Tests for rule-based flow-state analytics."""

from datetime import datetime, timezone
import math

import pytest

from cognistream.analytics import FlowStateAnalyzer
from cognistream.data import ActivityRecord


def _make_record(
    session_id: str,
    hour: int,
    duration_minutes: float,
    activity_type: str = "deep_coding",
    context_switches: int = 0,
    interruption_count: int = 0,
    timestamp: datetime | None = None,
) -> ActivityRecord:
    ts = timestamp if timestamp is not None else datetime(2026, 12, 15, hour, 0, tzinfo=timezone.utc)
    return ActivityRecord(
        session_id=session_id,
        developer_id="dev-1",
        timestamp=ts,
        duration_minutes=duration_minutes,
        activity_type=activity_type,
        context_switches=context_switches,
        interruption_count=interruption_count,
    )


def test_flow_state_identifies_uninterrupted_sessions_and_focus_durations() -> None:
    records = [
        _make_record("s1", 9, 60.0, context_switches=0, interruption_count=0),
        _make_record("s2", 11, 30.0, context_switches=2, interruption_count=1),
        _make_record("s3", 13, 25.0, context_switches=1, interruption_count=0),
    ]

    result = FlowStateAnalyzer(min_flow_session_minutes=25, target_flow_session_minutes=60).analyze(
        records
    )

    assert result.status == "rule_based"
    assert result.record_count == 3
    m = result.metrics
    assert m["eligible_uninterrupted_sessions"] == 2
    assert m["uninterrupted_session_ids"] == ["s1", "s3"]
    assert m["total_duration_minutes"] == 115.0
    assert m["uninterrupted_duration_minutes"] == 85.0
    assert m["uninterrupted_time_ratio"] == round(85.0 / 115.0, 2)
    assert m["average_session_duration_minutes"] == round(115.0 / 3, 2)
    assert m["longest_uninterrupted_minutes"] == 60.0
    assert m["total_interruptions"] == 1
    assert m["total_context_switches"] == 3


def test_flow_state_scores_categories_and_explanations() -> None:
    records = [
        # 60 min, 0 switches, 0 interruptions -> 50 + 50 = 100.0 (Deep Flow)
        _make_record("deep", 9, 60.0, context_switches=0, interruption_count=0),
        # 30 min, 2 switches, 1 interruption -> 25 + (50 - 12 - 8) = 55.0 (Moderate Focus)
        _make_record("moderate", 10, 30.0, context_switches=2, interruption_count=1),
        # 20 min (<25 threshold), 4 switches, 2 interruptions -> 16.67 + 10*(20/25)=24.67 (Fragmented)
        _make_record("frag", 11, 20.0, context_switches=4, interruption_count=2),
    ]

    result = FlowStateAnalyzer().analyze(records)
    breakdown = {item["session_id"]: item for item in result.metrics["session_breakdown"]}

    assert breakdown["deep"]["focus_score"] == 100.0
    assert breakdown["deep"]["focus_level"] == "Deep Flow"
    assert breakdown["deep"]["is_uninterrupted"] is True
    assert "met the 25 min threshold" in breakdown["deep"]["explanation"]

    assert breakdown["moderate"]["focus_score"] == 55.0
    assert breakdown["moderate"]["focus_level"] == "Moderate Focus"
    assert breakdown["moderate"]["is_uninterrupted"] is False

    assert breakdown["frag"]["focus_score"] == 24.67
    assert breakdown["frag"]["focus_level"] == "Fragmented"
    assert "fell below the 25 min threshold" in breakdown["frag"]["explanation"]

    dist = result.metrics["focus_level_distribution"]
    assert dist == {"Deep Flow": 1, "Moderate Focus": 1, "Light Focus": 0, "Fragmented": 1}


def test_flow_state_boundary_exact_threshold_and_short_uninterrupted() -> None:
    # Exactly at min_flow_session_minutes (25) with 0 interruptions qualifies; 24.9 does not.
    records = [
        _make_record("at-threshold", 9, 25.0, context_switches=0, interruption_count=0),
        _make_record("just-below", 10, 24.9, context_switches=0, interruption_count=0),
    ]

    result = FlowStateAnalyzer(min_flow_session_minutes=25).analyze(records)
    assert result.metrics["eligible_uninterrupted_sessions"] == 1
    assert result.metrics["uninterrupted_session_ids"] == ["at-threshold"]


def test_flow_state_handles_empty_and_invalid_records() -> None:
    empty_res = FlowStateAnalyzer().analyze([])
    assert empty_res.status == "insufficient_data"
    assert empty_res.record_count == 0
    assert empty_res.metrics["overall_focus_level"] == "Insufficient Data"
    assert empty_res.metrics["session_breakdown"] == []

    # Mix valid record with invalid/missing-timestamp/zero-duration/NaN records
    valid = _make_record("ok-1", 9, 45.0, interruption_count=0)
    missing_ts = ActivityRecord(
        session_id="bad-ts",
        developer_id="dev-1",
        timestamp=None,  # type: ignore[arg-type]
        duration_minutes=30.0,
        activity_type="coding",
    )
    zero_dur = _make_record("bad-zero", 10, 0.0)
    nan_dur = _make_record("bad-nan", 11, math.nan)

    mixed_res = FlowStateAnalyzer().analyze([missing_ts, zero_dur, nan_dur, valid])
    assert mixed_res.status == "rule_based"
    assert mixed_res.record_count == 1
    assert mixed_res.metrics["input_record_count"] == 4
    assert mixed_res.metrics["skipped_invalid_records"] == 3
    assert len(mixed_res.metrics["invalid_record_reasons"]) == 3


def test_flow_state_rejects_non_positive_thresholds() -> None:
    with pytest.raises(ValueError):
        FlowStateAnalyzer(min_flow_session_minutes=0)
    with pytest.raises(ValueError):
        FlowStateAnalyzer(target_flow_session_minutes=-10)
