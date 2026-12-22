"""Tests for daily activity calendar heatmap aggregation and visualization."""

from datetime import date, datetime, timezone

import pytest

from cognistream.data import ActivityRecord
from cognistream.reporting import (
    build_calendar_heatmap_data,
    classify_activity_intensity,
    get_calendar_day_summary,
)
from cognistream.ui.dashboard import build_activity_calendar_heatmap_figure


def _make_record(
    session_id: str,
    developer_id: str,
    day: int,
    duration_minutes: float,
    activity_type: str = "deep_coding",
) -> ActivityRecord:
    return ActivityRecord(
        session_id=session_id,
        developer_id=developer_id,
        timestamp=datetime(2026, 12, day, 9, 0, tzinfo=timezone.utc),
        duration_minutes=duration_minutes,
        activity_type=activity_type,
    )


def test_classify_activity_intensity_levels_and_boundaries() -> None:
    assert classify_activity_intensity(0.0) == (0, "No Activity")
    assert classify_activity_intensity(30.0) == (1, "Low")
    assert classify_activity_intensity(59.9) == (1, "Low")
    assert classify_activity_intensity(60.0) == (2, "Medium")
    assert classify_activity_intensity(179.9) == (2, "Medium")
    assert classify_activity_intensity(180.0) == (3, "High")

    with pytest.raises(ValueError):
        classify_activity_intensity(30.0, low_max_minutes=0)
    with pytest.raises(ValueError):
        classify_activity_intensity(30.0, low_max_minutes=60, high_min_minutes=60)


def test_calendar_heatmap_daily_aggregation_missing_days_and_inspection() -> None:
    # Dec 14 (Mon): 45m -> Low; Dec 15 (Tue): missing -> No Activity;
    # Dec 16 (Wed): 120m -> Medium; Dec 17 (Thu): 200m -> High
    records = [
        _make_record("s1", "alice", 14, 45.0, "code_review"),
        _make_record("s2", "alice", 16, 120.0, "deep_coding"),
        _make_record("s3", "bob", 17, 100.0, "deep_coding"),
        _make_record("s4", "bob", 17, 100.0, "debugging"),
    ]

    cal = build_calendar_heatmap_data(records)
    assert cal["status"] == "ready"
    assert cal["date_range"] == {"start": "2026-12-14", "end": "2026-12-17"}
    assert cal["total_calendar_days"] == 4
    assert cal["active_days"] == 3
    assert cal["zero_activity_days"] == 1
    assert cal["intensity_counts"] == {
        "No Activity": 1,
        "Low": 1,
        "Medium": 1,
        "High": 1,
    }

    # Check missing day inspection
    missing_day = get_calendar_day_summary(cal, date(2026, 12, 15))
    assert missing_day["total_minutes"] == 0.0
    assert missing_day["session_count"] == 0
    assert missing_day["intensity_level"] == "No Activity"
    assert missing_day["sessions"] == []

    # Check active multi-session day inspection
    high_day = get_calendar_day_summary(cal, "2026-12-17")
    assert high_day["total_minutes"] == 200.0
    assert high_day["session_count"] == 2
    assert high_day["intensity_level"] == "High"
    assert high_day["minutes_by_activity_type"] == {"debugging": 100.0, "deep_coding": 100.0}

    # Plotly Heatmap figure generation
    fig = build_activity_calendar_heatmap_figure(cal)
    assert fig is not None
    assert len(fig.data) == 1
    assert len(fig.data[0].z) == 7  # 7 weekday rows


def test_calendar_heatmap_developer_filtering_and_empty_cases() -> None:
    records = [
        _make_record("a1", "alice", 14, 45.0),
        _make_record("b1", "bob", 16, 200.0),
    ]

    alice_cal = build_calendar_heatmap_data(records, developer_id="alice")
    assert alice_cal["developer_filter"] == "alice"
    assert alice_cal["active_days"] == 1
    assert alice_cal["total_calendar_days"] == 1
    assert alice_cal["intensity_counts"]["Low"] == 1

    # Non-existent developer -> empty status safely
    none_cal = build_calendar_heatmap_data(records, developer_id="charlie")
    assert none_cal["status"] == "empty"
    assert build_activity_calendar_heatmap_figure(none_cal) is None

    # Completely empty records
    empty_cal = build_calendar_heatmap_data([])
    assert empty_cal["status"] == "empty"
    assert empty_cal["total_calendar_days"] == 0
    assert build_activity_calendar_heatmap_figure(empty_cal) is None

    # Out-of-span date lookup still returns a clean zero summary
    out_of_span = get_calendar_day_summary(alice_cal, "2026-12-20")
    assert out_of_span["intensity_level"] == "No Activity"
    assert out_of_span["total_minutes"] == 0.0
