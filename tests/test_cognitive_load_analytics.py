"""Tests for rule-based cognitive load estimation analytics."""

from datetime import datetime, timezone

import pytest

from cognistream.analytics import CognitiveLoadAnalyzer
from cognistream.data import ActivityRecord


def _make_record(
    session_id: str,
    hour: int,
    minute: int = 0,
    duration_minutes: float = 30.0,
    activity_type: str = "deep_coding",
    context_switches: int = 0,
    interruption_count: int = 0,
) -> ActivityRecord:
    return ActivityRecord(
        session_id=session_id,
        developer_id="dev-1",
        timestamp=datetime(2026, 12, 15, hour, minute, tzinfo=timezone.utc),
        duration_minutes=duration_minutes,
        activity_type=activity_type,
        context_switches=context_switches,
        interruption_count=interruption_count,
    )


def test_cognitive_load_switching_frequency_interruptions_and_fragmentation() -> None:
    records = [
        _make_record("s1", 9, 0, duration_minutes=60.0, activity_type="deep_coding", context_switches=2, interruption_count=1),
        _make_record("s2", 10, 0, duration_minutes=20.0, activity_type="code_review", context_switches=4, interruption_count=2),
        _make_record("s3", 10, 30, duration_minutes=20.0, activity_type="debugging", context_switches=4, interruption_count=1),
        _make_record("s4", 11, 0, duration_minutes=20.0, activity_type="debugging", context_switches=2, interruption_count=0),
    ]

    result = CognitiveLoadAnalyzer(
        context_switch_threshold_per_hour=6,
        interruption_threshold_per_hour=3.0,
        short_session_cutoff_minutes=25,
    ).analyze(records)

    assert result.status == "rule_based"
    assert result.record_count == 4
    m = result.metrics

    # Total duration = 120 min (2.0 hr); switches = 12 -> 6.0/hr; interruptions = 4 -> 2.0/hr
    assert m["total_duration_minutes"] == 120.0
    assert m["total_context_switches"] == 12
    assert m["context_switches_per_hour"] == 6.0
    assert m["total_interruptions"] == 4
    assert m["interruptions_per_hour"] == 2.0

    # Activity transitions: deep_coding->code_review (1), code_review->debugging (2), debugging->debugging (0)
    assert m["activity_transitions"] == 2
    assert m["activity_transition_rate"] == round(2 / 3, 2)

    # Interruption patterns
    assert m["interrupted_session_count"] == 3
    assert m["interrupted_session_ratio"] == 0.75
    assert m["interruptions_by_activity_type"] == {
        "code_review": 2,
        "debugging": 1,
        "deep_coding": 1,
    }
    assert m["peak_interruption_session"]["session_id"] == "s2"

    # Fragmentation: 3 of 4 sessions < 25 min -> 0.75
    assert m["short_session_count"] == 3
    assert m["short_session_ratio"] == 0.75
    assert m["fragmentation_level"] in {"Moderate", "High"}

    # High-switching periods: 10:00Z hour had 40 min and 8 switches -> 12.0 switches/hr >= 6
    # 11:00Z hour had 20 min and 2 switches -> 6.0 switches/hr >= 6
    window_starts = [period["window_start"] for period in m["high_switching_periods"]]
    assert "2026-12-15T10:00Z" in window_starts
    assert "2026-12-15T11:00Z" in window_starts
    assert "2026-12-15T09:00Z" not in window_starts

    assert m["is_estimated_indicator"] is True
    assert m["low_sample_confidence"] is False
    assert isinstance(m["estimated_load_score"], float)
    assert m["estimated_load_level"] in {"Low", "Moderate", "High"}
    assert "Estimated" in m["indicator_explanation"]
    assert "not a direct or scientifically validated" in result.notes


def test_cognitive_load_low_vs_high_load_boundary() -> None:
    low_records = [
        _make_record("l1", 9, duration_minutes=60.0, context_switches=0, interruption_count=0),
        _make_record("l2", 11, duration_minutes=60.0, context_switches=1, interruption_count=0),
    ]
    high_records = [
        _make_record("h1", 9, 0, duration_minutes=15.0, activity_type="triage", context_switches=6, interruption_count=3),
        _make_record("h2", 9, 20, duration_minutes=15.0, activity_type="meeting", context_switches=6, interruption_count=3),
    ]

    analyzer = CognitiveLoadAnalyzer(context_switch_threshold_per_hour=6)
    low_res = analyzer.analyze(low_records)
    high_res = analyzer.analyze(high_records)

    assert low_res.metrics["estimated_load_level"] == "Low"
    assert high_res.metrics["estimated_load_level"] == "High"
    assert high_res.metrics["estimated_load_score"] > low_res.metrics["estimated_load_score"]


def test_cognitive_load_handles_empty_insufficient_and_invalid_data() -> None:
    analyzer = CognitiveLoadAnalyzer()

    empty_res = analyzer.analyze([])
    assert empty_res.status == "insufficient_data"
    assert empty_res.record_count == 0
    assert empty_res.metrics["estimated_load_score"] is None
    assert empty_res.metrics["estimated_load_level"] == "Insufficient Data"
    assert empty_res.metrics["low_sample_confidence"] is True

    # Single 10-minute record -> valid calculation, but flagged as low_sample_confidence
    sparse_res = analyzer.analyze([_make_record("tiny", 9, duration_minutes=10.0, context_switches=1)])
    assert sparse_res.status == "rule_based"
    assert sparse_res.metrics["low_sample_confidence"] is True
    assert "Limited sample size" in sparse_res.metrics["indicator_explanation"]

    # Invalid records skipped without failing
    bad_ts = ActivityRecord(
        session_id="missing-ts",
        developer_id="dev-1",
        timestamp=None,  # type: ignore[arg-type]
        duration_minutes=30.0,
        activity_type="coding",
    )
    negative_switches = ActivityRecord(
        session_id="neg-sw",
        developer_id="dev-1",
        timestamp=datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc),
        duration_minutes=30.0,
        activity_type="coding",
        context_switches=-2,
    )
    all_bad = analyzer.analyze([bad_ts, negative_switches])
    assert all_bad.status == "insufficient_data"
    assert all_bad.metrics["skipped_invalid_records"] == 2


def test_cognitive_load_rejects_invalid_thresholds() -> None:
    with pytest.raises(ValueError):
        CognitiveLoadAnalyzer(context_switch_threshold_per_hour=0)
    with pytest.raises(ValueError):
        CognitiveLoadAnalyzer(interruption_threshold_per_hour=0)
    with pytest.raises(ValueError):
        CognitiveLoadAnalyzer(short_session_cutoff_minutes=-5)
