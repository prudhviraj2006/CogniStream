"""Tests for developer comparison analytics."""

from datetime import datetime, timedelta, timezone
import json

import pytest

from cognistream.analytics import DeveloperComparisonAnalyzer
from cognistream.data import ActivityRecord


def _make_record(
    session_id: str,
    developer_id: str,
    day_offset: int,
    duration_minutes: float,
    activity_type: str = "deep_coding",
    context_switches: int = 1,
    interruption_count: int = 0,
    notes: str = "",
) -> ActivityRecord:
    ts = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc) + timedelta(days=day_offset)
    return ActivityRecord(
        session_id=session_id,
        developer_id=developer_id,
        timestamp=ts,
        duration_minutes=duration_minutes,
        activity_type=activity_type,
        context_switches=context_switches,
        interruption_count=interruption_count,
        notes=notes,
    )


def test_developer_comparison_multiple_developers_with_unequal_date_ranges() -> None:
    # Alice logged 4 days (120m/day avg); Bob logged 2 days (90m/day avg)
    records = [
        _make_record("a1", "alice", 0, 120.0, "deep_coding", context_switches=0, interruption_count=0, notes="SECRET_ALICE_NOTE"),
        _make_record("a2", "alice", 1, 120.0, "deep_coding", context_switches=1, interruption_count=0),
        _make_record("a3", "alice", 2, 120.0, "code_review", context_switches=2, interruption_count=1),
        _make_record("a4", "alice", 3, 120.0, "debugging", context_switches=0, interruption_count=0),
        _make_record("b1", "bob", 0, 60.0, "deep_coding", context_switches=3, interruption_count=0, notes="SECRET_BOB_NOTE"),
        _make_record("b2", "bob", 1, 120.0, "meetings", context_switches=6, interruption_count=2),
    ]

    result = DeveloperComparisonAnalyzer(
        min_flow_session_minutes=25,
        context_switch_threshold_per_hour=6,
    ).analyze(records)

    assert result.status == "rule_based"
    assert result.record_count == 6
    m = result.metrics

    assert m["comparison_ready"] is True
    assert m["comparison_status"] == "Comparable"
    assert m["developer_count"] == 2
    assert m["developer_ids"] == ["alice", "bob"]
    assert m["unequal_observation_periods"] is True

    alice = m["developer_comparisons"]["alice"]
    bob = m["developer_comparisons"]["bob"]

    assert alice["session_count"] == 4
    assert alice["total_duration_minutes"] == 480.0
    assert alice["average_session_duration_minutes"] == 120.0
    assert alice["active_days"] == 4
    assert alice["minutes_per_active_day"] == 120.0
    assert alice["sessions_per_active_day"] == 1.0
    assert alice["uninterrupted_duration_minutes"] == 360.0
    assert alice["uninterrupted_minutes_per_active_day"] == 90.0
    assert alice["minutes_by_activity_type"] == {
        "code_review": 120.0,
        "debugging": 120.0,
        "deep_coding": 240.0,
    }
    assert alice["activity_type_share"]["deep_coding"] == 0.5

    assert bob["session_count"] == 2
    assert bob["total_duration_minutes"] == 180.0
    assert bob["active_days"] == 2
    assert bob["minutes_per_active_day"] == 90.0
    assert bob["uninterrupted_duration_minutes"] == 60.0
    assert bob["uninterrupted_minutes_per_active_day"] == 30.0
    # Bob had 9 switches over 180 min (3.0 hr) -> 3.0 switches/hr
    assert bob["context_switches_per_hour"] == 3.0
    assert bob["average_focus_score"] < alice["average_focus_score"]

    # Private notes must never leak into comparison output
    serialized = json.dumps(m)
    assert "SECRET_ALICE_NOTE" not in serialized
    assert "SECRET_BOB_NOTE" not in serialized
    assert "do not measure employee quality" in result.notes.lower()


def test_developer_comparison_single_developer_and_low_volume_flag() -> None:
    records = [_make_record("only-1", "solo-dev", 0, 20.0, "coding")]

    result = DeveloperComparisonAnalyzer().analyze(records)
    m = result.metrics

    assert result.status == "rule_based"
    assert m["developer_count"] == 1
    assert m["comparison_ready"] is False
    assert m["comparison_status"] == "Single Developer Only"
    assert m["unequal_observation_periods"] is False
    assert m["low_volume_developers"] == ["solo-dev"]
    assert m["developer_comparisons"]["solo-dev"]["minutes_per_active_day"] == 20.0


def test_developer_comparison_handles_empty_and_invalid_datasets() -> None:
    empty_res = DeveloperComparisonAnalyzer().analyze([])
    assert empty_res.status == "insufficient_data"
    assert empty_res.record_count == 0
    assert empty_res.metrics["comparison_ready"] is False
    assert empty_res.metrics["comparison_status"] == "Insufficient Data"
    assert empty_res.metrics["developer_profiles"] == []

    bad_record = ActivityRecord(
        session_id="bad-1",
        developer_id="dev-1",
        timestamp=None,  # type: ignore[arg-type]
        duration_minutes=30.0,
        activity_type="coding",
    )
    bad_res = DeveloperComparisonAnalyzer().analyze([bad_record])
    assert bad_res.status == "insufficient_data"
    assert bad_res.metrics["skipped_invalid_records"] == 1


def test_developer_comparison_rejects_invalid_thresholds() -> None:
    with pytest.raises(ValueError):
        DeveloperComparisonAnalyzer(min_flow_session_minutes=0)
    with pytest.raises(ValueError):
        DeveloperComparisonAnalyzer(context_switch_threshold_per_hour=0)
    with pytest.raises(ValueError):
        DeveloperComparisonAnalyzer(min_sessions_for_volume_confidence=0)
