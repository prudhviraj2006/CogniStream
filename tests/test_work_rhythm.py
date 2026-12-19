"""Tests for UTC-normalized work rhythm analytics."""

from datetime import datetime, timedelta, timezone

import pytest

from cognistream.analytics import WorkRhythmAnalyzer
from cognistream.data import ActivityRecord


def _make_record(
    session_id: str,
    developer_id: str,
    timestamp: datetime,
    duration_minutes: float,
    interruption_count: int = 0,
) -> ActivityRecord:
    return ActivityRecord(
        session_id=session_id,
        developer_id=developer_id,
        timestamp=timestamp,
        duration_minutes=duration_minutes,
        activity_type="deep_coding",
        interruption_count=interruption_count,
    )


def test_work_rhythm_hourly_weekday_peaks_and_time_periods() -> None:
    # 2026-12-14 is Monday; 2026-12-16 is Wednesday (leaves Tuesday missing)
    records = [
        _make_record("m1", "dev-1", datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc), 60.0, interruption_count=0),
        _make_record("m2", "dev-1", datetime(2026, 12, 14, 9, 30, tzinfo=timezone.utc), 30.0, interruption_count=1),
        _make_record("w1", "dev-1", datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc), 45.0, interruption_count=0),
        _make_record("w2", "dev-1", datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc), 20.0, interruption_count=0),
    ]

    result = WorkRhythmAnalyzer(min_flow_session_minutes=25).analyze(records)

    assert result.status == "rule_based"
    assert result.record_count == 4
    m = result.metrics

    assert m["timezone_standard"] == "UTC"
    assert m["active_days"] == 2
    assert m["calendar_days"] == 3
    assert m["missing_days_count"] == 1

    # Hour 9 has 60 + 30 = 90 min (avg 45.0), 1 uninterrupted session (m1)
    hour9 = m["hourly_summary"][9]
    assert hour9["session_count"] == 2
    assert hour9["total_minutes"] == 90.0
    assert hour9["average_session_duration_minutes"] == 45.0
    assert hour9["uninterrupted_sessions"] == 1
    assert hour9["uninterrupted_minutes"] == 60.0

    assert m["peak_hour_label"] == "09:00 UTC"
    assert m["most_active_weekday"] == "Monday"
    assert m["minutes_by_weekday"]["Monday"] == 90.0
    assert m["minutes_by_weekday"]["Wednesday"] == 65.0

    periods = {p["period"]: p for p in m["time_period_summary"]}
    assert periods["Morning"]["session_count"] == 2
    assert periods["Morning"]["uninterrupted_sessions"] == 1
    assert periods["Afternoon"]["uninterrupted_sessions"] == 1
    # Evening has 20m (<25m threshold), so 0 uninterrupted flow-eligible sessions
    assert periods["Evening"]["session_count"] == 1
    assert periods["Evening"]["uninterrupted_sessions"] == 0
    assert "do not infer sleep patterns" in result.notes


def test_work_rhythm_timezone_conversion_and_time_boundaries() -> None:
    # 2026-12-14T00:30:00+05:30 == 2026-12-13T19:00:00Z (Sunday, Evening 19:00 UTC)
    ist = timezone(timedelta(hours=5, minutes=30))
    aware_ist = _make_record("tz-1", "dev-1", datetime(2026, 12, 14, 0, 30, tzinfo=ist), 40.0)
    # Naive 23:59 treated as UTC (Monday 23:00 hour, Evening)
    naive_late = _make_record("tz-2", "dev-1", datetime(2026, 12, 14, 23, 59), 30.0)
    # Midnight UTC (Tuesday 00:00, Night)
    midnight = _make_record("tz-3", "dev-1", datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc), 50.0)

    result = WorkRhythmAnalyzer().analyze([aware_ist, naive_late, midnight])
    m = result.metrics

    assert m["minutes_by_hour"]["19:00"] == 40.0
    assert m["minutes_by_hour"]["23:00"] == 30.0
    assert m["minutes_by_hour"]["00:00"] == 50.0
    assert m["minutes_by_weekday"]["Sunday"] == 40.0
    assert m["minutes_by_weekday"]["Monday"] == 30.0
    assert m["minutes_by_weekday"]["Tuesday"] == 50.0

    periods = {p["period"]: p for p in m["time_period_summary"]}
    assert periods["Night"]["total_minutes"] == 50.0
    assert periods["Evening"]["total_minutes"] == 70.0


def test_work_rhythm_isolates_multiple_developers() -> None:
    records = [
        _make_record("a1", "alice", datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc), 60.0),
        _make_record("b1", "bob", datetime(2026, 12, 15, 16, 0, tzinfo=timezone.utc), 45.0),
    ]

    result = WorkRhythmAnalyzer().analyze(records)
    m = result.metrics

    assert m["developer_count"] == 2
    assert m["developer_ids"] == ["alice", "bob"]

    alice = m["developer_rhythms"]["alice"]
    bob = m["developer_rhythms"]["bob"]

    assert alice["peak_hour_label"] == "09:00 UTC"
    assert alice["most_active_weekday"] == "Monday"
    assert alice["minutes_by_hour"]["16:00"] == 0.0

    assert bob["peak_hour_label"] == "16:00 UTC"
    assert bob["most_active_weekday"] == "Tuesday"
    assert bob["minutes_by_hour"]["09:00"] == 0.0


def test_work_rhythm_empty_and_invalid_handling() -> None:
    empty_res = WorkRhythmAnalyzer().analyze([])
    assert empty_res.status == "insufficient_data"
    assert empty_res.record_count == 0
    assert len(empty_res.metrics["hourly_summary"]) == 24
    assert len(empty_res.metrics["weekday_summary"]) == 7
    assert empty_res.metrics["peak_activity_hours"] == []
    assert empty_res.metrics["most_active_weekday"] is None

    bad_ts = ActivityRecord(
        session_id="bad",
        developer_id="dev-1",
        timestamp=None,  # type: ignore[arg-type]
        duration_minutes=30.0,
        activity_type="coding",
    )
    bad_res = WorkRhythmAnalyzer().analyze([bad_ts])
    assert bad_res.status == "insufficient_data"
    assert bad_res.metrics["skipped_invalid_records"] == 1

    with pytest.raises(ValueError):
        WorkRhythmAnalyzer(min_flow_session_minutes=0)
