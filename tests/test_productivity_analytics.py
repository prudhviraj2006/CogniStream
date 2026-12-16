"""Tests for rule-based productivity trend analysis."""

from datetime import datetime, timedelta, timezone
import math

from cognistream.analytics import ProductivityAnalyzer
from cognistream.data import ActivityRecord


def _make_record(
    session_id: str,
    developer_id: str,
    day_offset: int,
    duration_minutes: float,
    activity_type: str = "deep_coding",
    hour: int = 9,
) -> ActivityRecord:
    ts = datetime(2026, 12, 10, hour, 0, tzinfo=timezone.utc) + timedelta(days=day_offset)
    return ActivityRecord(
        session_id=session_id,
        developer_id=developer_id,
        timestamp=ts,
        duration_minutes=duration_minutes,
        activity_type=activity_type,
    )


def test_productivity_daily_aggregation_activity_types_and_most_active_day() -> None:
    records = [
        _make_record("s1", "dev-1", day_offset=0, duration_minutes=60.0, activity_type="deep_coding", hour=9),
        _make_record("s2", "dev-1", day_offset=0, duration_minutes=30.0, activity_type="code_review", hour=11),
        _make_record("s3", "dev-1", day_offset=1, duration_minutes=120.0, activity_type="deep_coding", hour=10),
        _make_record("s4", "dev-1", day_offset=3, duration_minutes=90.0, activity_type="debugging", hour=14),
    ]

    result = ProductivityAnalyzer().analyze(records)

    assert result.status == "rule_based"
    assert result.record_count == 4
    m = result.metrics

    assert m["total_minutes"] == 300.0
    assert m["total_hours"] == 5.0
    assert m["active_days"] == 3
    assert m["calendar_days"] == 4
    assert m["missing_days_count"] == 1
    assert m["missing_dates"] == ["2026-12-12"]
    assert m["average_daily_minutes"] == 100.0
    assert m["most_active_day"] == {
        "date": "2026-12-11",
        "total_minutes": 120.0,
        "session_count": 1,
    }
    assert m["minutes_by_activity_type"] == {
        "code_review": 30.0,
        "debugging": 90.0,
        "deep_coding": 180.0,
    }
    assert m["minutes_by_date_and_type"] == {
        "2026-12-10": {"code_review": 30.0, "deep_coding": 60.0},
        "2026-12-11": {"deep_coding": 120.0},
        "2026-12-13": {"debugging": 90.0},
    }
    assert [d["date"] for d in m["daily_summaries"]] == [
        "2026-12-10",
        "2026-12-11",
        "2026-12-13",
    ]


def test_productivity_isolates_multiple_developers() -> None:
    records = [
        _make_record("a1", "alice", day_offset=0, duration_minutes=50.0, activity_type="deep_coding"),
        _make_record("a2", "alice", day_offset=2, duration_minutes=100.0, activity_type="debugging"),
        _make_record("b1", "bob", day_offset=0, duration_minutes=40.0, activity_type="code_review"),
        _make_record("b2", "bob", day_offset=1, duration_minutes=20.0, activity_type="meetings"),
    ]

    result = ProductivityAnalyzer().analyze(records)
    m = result.metrics

    assert m["developer_count"] == 2
    assert m["developer_ids"] == ["alice", "bob"]
    assert m["total_minutes"] == 210.0

    alice = m["developer_summaries"]["alice"]
    bob = m["developer_summaries"]["bob"]

    assert alice["record_count"] == 2
    assert alice["total_minutes"] == 150.0
    assert alice["active_days"] == 2
    assert alice["missing_dates"] == ["2026-12-11"]
    assert alice["average_daily_minutes"] == 75.0
    assert alice["most_active_day"]["date"] == "2026-12-12"
    assert alice["minutes_by_activity_type"] == {"debugging": 100.0, "deep_coding": 50.0}

    assert bob["record_count"] == 2
    assert bob["total_minutes"] == 60.0
    assert bob["active_days"] == 2
    assert bob["missing_dates"] == []
    assert bob["average_daily_minutes"] == 30.0
    assert bob["most_active_day"]["date"] == "2026-12-10"
    assert bob["minutes_by_activity_type"] == {"code_review": 40.0, "meetings": 20.0}


def test_productivity_trend_direction_and_timezone_utc_bucketing() -> None:
    # Increasing duration from day 0-1 (30m avg) to day 2-3 (90m avg)
    records = [
        _make_record("d0", "dev-1", day_offset=0, duration_minutes=20.0),
        _make_record("d1", "dev-1", day_offset=1, duration_minutes=40.0),
        _make_record("d2", "dev-1", day_offset=2, duration_minutes=80.0),
        _make_record("d3", "dev-1", day_offset=3, duration_minutes=100.0),
    ]
    res = ProductivityAnalyzer().analyze(records)
    assert res.metrics["trend_direction"] == "increasing"

    # Single active day -> trend_direction is insufficient_data
    single_day = ProductivityAnalyzer().analyze([records[0]])
    assert single_day.metrics["trend_direction"] == "insufficient_data"
    assert single_day.metrics["missing_days_count"] == 0


def test_productivity_empty_and_invalid_records_handling() -> None:
    empty_res = ProductivityAnalyzer().analyze([])
    assert empty_res.status == "insufficient_data"
    assert empty_res.record_count == 0
    assert empty_res.metrics["total_minutes"] == 0.0
    assert empty_res.metrics["daily_summaries"] == []
    assert empty_res.metrics["developer_summaries"] == {}
    assert empty_res.metrics["most_active_day"] is None

    bad_ts = ActivityRecord(
        session_id="bad-ts",
        developer_id="dev-1",
        timestamp=None,  # type: ignore[arg-type]
        duration_minutes=45.0,
        activity_type="deep_coding",
    )
    nan_dur = _make_record("bad-nan", "dev-1", day_offset=0, duration_minutes=math.nan)
    valid = _make_record("ok", "dev-1", day_offset=0, duration_minutes=45.0)

    mixed_res = ProductivityAnalyzer().analyze([bad_ts, nan_dur, valid])
    assert mixed_res.status == "rule_based"
    assert mixed_res.record_count == 1
    assert mixed_res.metrics["skipped_invalid_records"] == 2
    assert mixed_res.metrics["total_minutes"] == 45.0
