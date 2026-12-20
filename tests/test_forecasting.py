"""Tests for short-term productivity forecasting analytics."""

from datetime import datetime, timedelta, timezone

import pytest

from cognistream.analytics import ProductivityForecastAnalyzer
from cognistream.data import ActivityRecord


def _make_record(
    session_id: str,
    developer_id: str,
    day_offset: int,
    duration_minutes: float,
) -> ActivityRecord:
    ts = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc) + timedelta(days=day_offset)
    return ActivityRecord(
        session_id=session_id,
        developer_id=developer_id,
        timestamp=ts,
        duration_minutes=duration_minutes,
        activity_type="deep_coding",
    )


def test_forecasting_daily_and_weekly_upward_trend_separates_history_from_estimates() -> None:
    # 2 ISO weeks (Week 50: days 0,1,2 = 60,80,100; Week 51: days 7,8,9 = 120,140,160)
    records = [
        _make_record("s1", "dev-1", 0, 60.0),
        _make_record("s2", "dev-1", 1, 80.0),
        _make_record("s3", "dev-1", 2, 100.0),
        _make_record("s4", "dev-1", 7, 120.0),
        _make_record("s5", "dev-1", 8, 140.0),
        _make_record("s6", "dev-1", 9, 160.0),
    ]

    result = ProductivityForecastAnalyzer(
        forecast_horizon_days=3,
        forecast_horizon_weeks=1,
        min_active_days_for_forecast=3,
        min_weeks_for_forecast=2,
    ).analyze(records)

    assert result.status == "rule_based"
    assert result.record_count == 6
    m = result.metrics

    assert m["daily_forecast_available"] is True
    assert m["weekly_forecast_available"] is True
    assert m["irregular_activity_detected"] is True  # 6 active out of 10 calendar days
    assert m["daily_forecast_method"] == "calendar_adjusted_linear_trend"

    # Historical vs estimated separation & explicit non-guarantee flags
    assert len(m["historical_daily_observations"]) == 6
    assert all(item["record_kind"] == "historical_observation" for item in m["historical_daily_observations"])

    assert len(m["estimated_daily_forecast"]) == 3
    assert [item["date"] for item in m["estimated_daily_forecast"]] == [
        "2026-12-17",
        "2026-12-18",
        "2026-12-19",
    ]
    for item in m["estimated_daily_forecast"]:
        assert item["record_kind"] == "estimated_forecast"
        assert item["is_guaranteed"] is False
        assert 0.0 <= item["lower_bound_minutes"] <= item["estimated_minutes"] <= item["upper_bound_minutes"]

    # Weekly trend went from 240 min (W50) to 420 min (W51) -> upward
    assert m["weekly_trend_direction"] == "upward"
    assert len(m["historical_weekly_observations"]) == 2
    assert len(m["estimated_weekly_forecast"]) == 1
    assert m["estimated_weekly_forecast"][0]["record_kind"] == "estimated_forecast"
    assert m["estimated_weekly_forecast"][0]["is_guaranteed"] is False
    assert m["estimated_weekly_forecast"][0]["estimated_minutes"] >= 420.0
    assert "not guaranteed" in result.notes


def test_forecasting_contiguous_daily_series_and_per_developer_isolation() -> None:
    # Alice has 4 contiguous days (increasing); Bob has only 1 day (insufficient)
    records = [
        _make_record("a1", "alice", 0, 40.0),
        _make_record("a2", "alice", 1, 60.0),
        _make_record("a3", "alice", 2, 80.0),
        _make_record("a4", "alice", 3, 100.0),
        _make_record("b1", "bob", 0, 50.0),
    ]

    result = ProductivityForecastAnalyzer(forecast_horizon_days=2).analyze(records)
    m = result.metrics

    assert result.status == "rule_based"
    alice = m["developer_forecasts"]["alice"]
    bob = m["developer_forecasts"]["bob"]

    assert alice["daily_forecast_available"] is True
    assert alice["daily_forecast_method"] == "simple_linear_trend"
    assert alice["daily_trend_direction"] == "upward"
    assert alice["trailing_active_day_moving_average_minutes"] == 80.0
    assert [f["estimated_minutes"] for f in alice["estimated_daily_forecast"]] == [120.0, 140.0]

    assert bob["daily_forecast_available"] is False
    assert bob["estimated_daily_forecast"] == []
    assert "Need at least 3 active days" in bob["daily_forecast_explanation"]


def test_forecasting_handles_empty_and_small_insufficient_datasets() -> None:
    empty_res = ProductivityForecastAnalyzer().analyze([])
    assert empty_res.status == "insufficient_data"
    assert empty_res.record_count == 0
    assert empty_res.metrics["daily_forecast_available"] is False
    assert empty_res.metrics["weekly_forecast_available"] is False
    assert empty_res.metrics["estimated_daily_forecast"] == []

    # Small dataset: 2 active days within 1 week -> insufficient for daily or weekly forecast
    small_res = ProductivityForecastAnalyzer(min_active_days_for_forecast=3).analyze(
        [_make_record("s1", "dev-1", 0, 45.0), _make_record("s2", "dev-1", 1, 60.0)]
    )
    assert small_res.status == "insufficient_data"
    assert small_res.record_count == 2
    assert len(small_res.metrics["historical_daily_observations"]) == 2
    assert small_res.metrics["estimated_daily_forecast"] == []
    assert small_res.metrics["estimated_weekly_forecast"] == []


def test_forecasting_rejects_invalid_parameters() -> None:
    with pytest.raises(ValueError):
        ProductivityForecastAnalyzer(forecast_horizon_days=0)
    with pytest.raises(ValueError):
        ProductivityForecastAnalyzer(forecast_horizon_weeks=0)
    with pytest.raises(ValueError):
        ProductivityForecastAnalyzer(min_active_days_for_forecast=1)
    with pytest.raises(ValueError):
        ProductivityForecastAnalyzer(min_weeks_for_forecast=1)
    with pytest.raises(ValueError):
        ProductivityForecastAnalyzer(moving_average_window=0)
