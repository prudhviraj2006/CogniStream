"""Tests for workload distribution analytics."""

from datetime import datetime, timedelta, timezone
import math

import pytest

from cognistream.analytics import WorkloadDistributionAnalyzer
from cognistream.data import ActivityRecord


def _make_record(
    session_id: str,
    developer_id: str,
    day_offset: int,
    duration_minutes: float,
    activity_type: str = "deep_coding",
) -> ActivityRecord:
    ts = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc) + timedelta(days=day_offset)
    return ActivityRecord(
        session_id=session_id,
        developer_id=developer_id,
        timestamp=ts,
        duration_minutes=duration_minutes,
        activity_type=activity_type,
    )


def test_workload_distribution_categories_concentration_and_weekly_summary() -> None:
    records = [
        _make_record("s1", "dev-1", 0, 15.0, "meetings"),       # Short (<20)
        _make_record("s2", "dev-1", 0, 45.0, "code_review"),    # Medium (20-59.9)
        _make_record("s3", "dev-1", 1, 90.0, "deep_coding"),    # Long (60-119.9)
        _make_record("s4", "dev-1", 7, 150.0, "deep_coding"),   # Extended (>=120), next ISO week
    ]

    result = WorkloadDistributionAnalyzer().analyze(records)

    assert result.status == "rule_based"
    assert result.record_count == 4
    m = result.metrics

    assert m["total_minutes"] == 300.0
    assert m["positive_duration_sessions"] == 4
    assert m["zero_duration_sessions_count"] == 0

    # Activity distribution: deep_coding=240 (0.8), code_review=45 (0.15), meetings=15 (0.05)
    assert m["minutes_by_activity_type"] == {
        "code_review": 45.0,
        "deep_coding": 240.0,
        "meetings": 15.0,
    }
    assert m["dominant_activity_type"] == "deep_coding"
    assert m["dominant_activity_share"] == 0.8
    # HHI = 0.8^2 + 0.15^2 + 0.05^2 = 0.64 + 0.0225 + 0.0025 = 0.665 -> High Concentration
    assert m["concentration_index"] == 0.665
    assert m["concentration_level"] == "High Concentration"
    assert m["diversity_index"] == 0.335

    buckets = {b["category"]: b for b in m["session_length_distribution"]}
    assert buckets["Short"]["session_count"] == 1
    assert buckets["Medium"]["session_count"] == 1
    assert buckets["Long"]["session_count"] == 1
    assert buckets["Extended"]["session_count"] == 1

    assert m["week_count"] == 2
    assert m["weekly_workload"][0]["week"] == "2026-W51"
    assert m["weekly_workload"][1]["week"] == "2026-W52"
    assert "concentration" in m["explanations"]
    assert "do not diagnose burnout" in result.notes


def test_workload_distribution_identifies_high_duration_days_statistically() -> None:
    # 4 baseline days ~60 min, plus 1 outlier day = 240 min -> clearly > mean + 1.5*std
    records = [
        _make_record("d0", "dev-1", 0, 60.0, "deep_coding"),
        _make_record("d1", "dev-1", 1, 60.0, "deep_coding"),
        _make_record("d2", "dev-1", 2, 60.0, "deep_coding"),
        _make_record("d3", "dev-1", 3, 60.0, "deep_coding"),
        _make_record("d4", "dev-1", 4, 240.0, "deep_coding"),
    ]

    result = WorkloadDistributionAnalyzer(
        high_day_std_multiplier=1.5,
        min_days_for_statistical_baseline=3,
    ).analyze(records)
    m = result.metrics

    assert m["statistical_baseline_available"] is True
    assert len(m["high_workload_days"]) == 1
    assert m["high_workload_days"][0]["date"] == "2026-12-18"
    assert m["high_workload_days"][0]["total_minutes"] == 240.0
    assert m["high_workload_days"][0]["z_score"] > 1.5


def test_workload_distribution_handles_zero_duration_small_empty_and_multi_developer() -> None:
    # Empty dataset
    empty_res = WorkloadDistributionAnalyzer().analyze([])
    assert empty_res.status == "insufficient_data"
    assert empty_res.record_count == 0
    assert empty_res.metrics["concentration_level"] == "Insufficient Data"

    # Multi-developer + zero-duration + invalid record + small baseline (<3 days)
    records = [
        _make_record("a-zero", "alice", 0, 0.0, "deep_coding"),
        _make_record("a1", "alice", 0, 30.0, "deep_coding"),
        _make_record("a2", "alice", 1, 30.0, "code_review"),
        _make_record("b1", "bob", 0, 90.0, "meetings"),
        _make_record("bad-nan", "bob", 0, math.nan, "meetings"),
    ]

    result = WorkloadDistributionAnalyzer().analyze(records)
    m = result.metrics

    assert result.status == "rule_based"
    assert result.record_count == 4
    assert m["skipped_invalid_records"] == 1
    assert m["zero_duration_sessions_count"] == 1
    assert m["positive_duration_sessions"] == 3
    assert m["statistical_baseline_available"] is False
    assert m["high_workload_days"] == []
    assert "excluded from duration buckets" in m["explanations"]["session_lengths"]

    # Isolated per-developer workloads
    assert m["developer_count"] == 2
    assert m["developer_workloads"]["alice"]["total_minutes"] == 60.0
    assert m["developer_workloads"]["alice"]["concentration_index"] == 0.5
    assert m["developer_workloads"]["bob"]["total_minutes"] == 90.0
    assert m["developer_workloads"]["bob"]["concentration_index"] == 1.0


def test_workload_distribution_rejects_invalid_thresholds() -> None:
    with pytest.raises(ValueError):
        WorkloadDistributionAnalyzer(short_session_max_minutes=0)
    with pytest.raises(ValueError):
        WorkloadDistributionAnalyzer(short_session_max_minutes=30, long_session_min_minutes=30)
    with pytest.raises(ValueError):
        WorkloadDistributionAnalyzer(long_session_min_minutes=60, extended_session_min_minutes=50)
    with pytest.raises(ValueError):
        WorkloadDistributionAnalyzer(high_day_std_multiplier=0)
    with pytest.raises(ValueError):
        WorkloadDistributionAnalyzer(min_days_for_statistical_baseline=1)
