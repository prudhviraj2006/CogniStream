"""Tests for activity data quality profiling."""

from datetime import datetime, timezone
import math

import pytest

from cognistream.analytics import DataQualityProfiler
from cognistream.data import ActivityRecord


def _make_record(
    session_id: str,
    developer_id: str,
    hour: int,
    minute: int = 0,
    duration_minutes: float = 45.0,
    context_switches: int = 1,
    interruption_count: int = 0,
) -> ActivityRecord:
    return ActivityRecord(
        session_id=session_id,
        developer_id=developer_id,
        timestamp=datetime(2026, 12, 18, hour, minute, tzinfo=timezone.utc),
        duration_minutes=duration_minutes,
        activity_type="deep_coding",
        context_switches=context_switches,
        interruption_count=interruption_count,
        notes="original note",
    )


def test_data_quality_normal_records_have_no_warnings_and_stay_unmodified() -> None:
    records = [
        _make_record("s1", "alice", 9, 0, duration_minutes=60.0),
        _make_record("s2", "alice", 10, 0, duration_minutes=30.0),  # Back-to-back, not overlapping
        _make_record("s3", "bob", 9, 30, duration_minutes=45.0),  # Different developer, concurrent OK
    ]
    snapshot = list(records)

    result = DataQualityProfiler().analyze(records)

    assert records == snapshot
    assert result.status == "rule_based"
    assert result.record_count == 3
    m = result.metrics
    assert m["quality_status"] == "No Warnings"
    assert m["total_warnings"] == 0
    assert m["clean_record_count"] == 3
    assert m["clean_record_ratio"] == 1.0
    assert m["overlapping_interval_count"] == 0
    assert "not automatic proof of incorrect data" in result.notes


def test_data_quality_detects_same_developer_overlaps_only() -> None:
    records = [
        _make_record("a1", "alice", 9, 0, duration_minutes=60.0),   # 09:00 - 10:00
        _make_record("a2", "alice", 9, 45, duration_minutes=30.0),  # 09:45 - 10:15 (15m overlap)
        _make_record("b1", "bob", 9, 15, duration_minutes=45.0),    # Different dev, no overlap
    ]

    result = DataQualityProfiler().analyze(records)
    m = result.metrics

    assert m["quality_status"] == "Warnings Detected"
    assert m["overlapping_interval_count"] == 1
    assert m["total_warnings"] == 1
    warning = m["warnings"][0]
    assert warning["warning_type"] == "overlapping_interval"
    assert warning["severity"] == "warning"
    assert warning["developer_id"] == "alice"
    assert warning["session_ids"] == ["a1", "a2"]
    assert "15.00 min" in warning["explanation"]
    assert m["clean_record_count"] == 1  # b1 only


def test_data_quality_detects_zero_long_switches_interruptions_and_invalid_records() -> None:
    records = [
        _make_record("zero", "alice", 8, 0, duration_minutes=0.0),
        _make_record("long", "alice", 9, 0, duration_minutes=300.0),
        _make_record("noisy", "bob", 10, 0, duration_minutes=45.0, context_switches=20, interruption_count=12),
        ActivityRecord(
            session_id="bad-ts",
            developer_id="bob",
            timestamp=None,  # type: ignore[arg-type]
            duration_minutes=20.0,
            activity_type="coding",
        ),
        _make_record("bad-nan", "bob", 11, 0, duration_minutes=math.nan),
        _make_record("clean", "carol", 12, 0, duration_minutes=40.0),
    ]

    result = DataQualityProfiler(
        max_session_duration_minutes=240.0,
        max_context_switches=15,
        max_interruptions=10,
    ).analyze(records)

    m = result.metrics
    assert m["total_records_profiled"] == 6
    assert m["analyzable_records"] == 4
    assert m["invalid_record_count"] == 2
    assert m["zero_duration_count"] == 1
    assert m["unusually_long_session_count"] == 1
    assert m["high_context_switch_count"] == 1
    assert m["high_interruption_count"] == 1
    assert m["total_warnings"] == 6
    assert m["clean_record_count"] == 1
    assert "clean" not in m["flagged_session_ids"]
    assert set(m["flagged_session_ids"]) == {"zero", "long", "noisy", "bad-ts", "bad-nan"}


def test_data_quality_handles_empty_dataset_and_invalid_thresholds() -> None:
    empty_res = DataQualityProfiler().analyze([])
    assert empty_res.status == "insufficient_data"
    assert empty_res.record_count == 0
    assert empty_res.metrics["quality_status"] == "Insufficient Data"
    assert empty_res.metrics["total_warnings"] == 0
    assert empty_res.metrics["warnings"] == []

    with pytest.raises(ValueError):
        DataQualityProfiler(max_session_duration_minutes=0)
    with pytest.raises(ValueError):
        DataQualityProfiler(max_context_switches=-1)
    with pytest.raises(ValueError):
        DataQualityProfiler(max_interruptions=-1)
