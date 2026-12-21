"""Tests for period-over-period productivity comparison analytics."""

from datetime import date, datetime, timezone

import pytest

from cognistream.analytics import PeriodComparisonAnalyzer
from cognistream.data import ActivityRecord


def _make_record(
    session_id: str,
    developer_id: str,
    day: int,
    duration_minutes: float,
    context_switches: int = 0,
    interruption_count: int = 0,
) -> ActivityRecord:
    return ActivityRecord(
        session_id=session_id,
        developer_id=developer_id,
        timestamp=datetime(2026, 12, day, 9, 0, tzinfo=timezone.utc),
        duration_minutes=duration_minutes,
        activity_type="deep_coding",
        context_switches=context_switches,
        interruption_count=interruption_count,
    )


def test_period_comparison_explicit_ranges_absolute_percentage_and_developers() -> None:
    # Period A (Dec 1-3): Alice 100m (2 sessions, 100m uninterrupted), Bob 40m (1 session, 0 uninterrupted due to interruption)
    # Period B (Dec 8-10): Alice 150m (2 sessions, 150m uninterrupted), Bob 80m (2 sessions, 80m uninterrupted)
    records = [
        _make_record("a1", "alice", 1, 50.0, context_switches=0, interruption_count=0),
        _make_record("a2", "alice", 3, 50.0, context_switches=1, interruption_count=0),
        _make_record("b1", "bob", 2, 40.0, context_switches=2, interruption_count=1),
        _make_record("a3", "alice", 8, 75.0, context_switches=0, interruption_count=0),
        _make_record("a4", "alice", 10, 75.0, context_switches=0, interruption_count=0),
        _make_record("b2", "bob", 9, 40.0, context_switches=1, interruption_count=0),
        _make_record("b3", "bob", 10, 40.0, context_switches=1, interruption_count=0),
    ]

    analyzer = PeriodComparisonAnalyzer(
        period_a_start=date(2026, 12, 1),
        period_a_end=date(2026, 12, 3),
        period_b_start=date(2026, 12, 8),
        period_b_end=date(2026, 12, 10),
    )
    result = analyzer.analyze(records)

    assert result.status == "rule_based"
    assert result.record_count == 7
    m = result.metrics

    assert m["selection_mode"] == "explicit"
    assert m["comparison_ready"] is True
    assert m["period_a"]["total_duration_minutes"] == 140.0
    assert m["period_b"]["total_duration_minutes"] == 230.0
    assert m["period_a"]["missing_days_count"] == 0
    assert m["period_b"]["missing_days_count"] == 0

    tot = m["comparisons"]["total_duration_minutes"]
    assert tot["absolute_change"] == 90.0
    assert tot["percentage_change"] == round((90.0 / 140.0) * 100.0, 2)
    assert tot["direction"] == "increased"

    unint = m["comparisons"]["uninterrupted_duration_minutes"]
    assert unint["period_a"] == 100.0
    assert unint["period_b"] == 230.0
    assert unint["absolute_change"] == 130.0
    assert unint["percentage_change"] == 130.0

    # Developer-level isolated comparison
    alice = m["developer_period_comparisons"]["alice"]
    assert alice["comparison_ready"] is True
    assert alice["period_b"]["missing_days_count"] == 1  # Alice missed Dec 9
    assert alice["comparisons"]["total_duration_minutes"]["absolute_change"] == 50.0
    assert alice["comparisons"]["total_duration_minutes"]["percentage_change"] == 50.0

    # Bob had 0 uninterrupted duration in Period A and 80.0 in Period B -> percentage_change is None (safe zero baseline)
    bob = m["developer_period_comparisons"]["bob"]
    assert bob["comparison_ready"] is True
    assert bob["comparisons"]["uninterrupted_duration_minutes"]["period_a"] == 0.0
    assert bob["comparisons"]["uninterrupted_duration_minutes"]["period_b"] == 80.0
    assert bob["comparisons"]["uninterrupted_duration_minutes"]["absolute_change"] == 80.0
    assert bob["comparisons"]["uninterrupted_duration_minutes"]["percentage_change"] is None
    assert "Comparing Period B" in m["explanations"]["summary"]


def test_period_comparison_auto_midpoint_split_and_missing_dates() -> None:
    records = [
        _make_record("d1", "dev-1", 1, 60.0),
        _make_record("d2", "dev-1", 5, 90.0),
        _make_record("d3", "dev-1", 10, 30.0),
        _make_record("d4", "dev-1", 14, 60.0),
    ]
    result = PeriodComparisonAnalyzer().analyze(records)
    m = result.metrics

    assert result.status == "rule_based"
    assert m["selection_mode"] == "auto_midpoint_split"
    assert m["period_a"]["date_range"] == {"start": "2026-12-01", "end": "2026-12-05"}
    assert m["period_a"]["missing_days_count"] == 3  # Dec 2, 3, 4
    assert m["period_b"]["date_range"] == {"start": "2026-12-10", "end": "2026-12-14"}
    assert m["comparisons"]["total_duration_minutes"]["absolute_change"] == -60.0
    assert m["comparisons"]["total_duration_minutes"]["direction"] == "decreased"


def test_period_comparison_handles_empty_single_date_and_one_empty_period() -> None:
    empty_res = PeriodComparisonAnalyzer().analyze([])
    assert empty_res.status == "insufficient_data"
    assert empty_res.metrics["comparison_ready"] is False

    # Only 1 unique date without explicit two-range setup -> insufficient
    single_day = PeriodComparisonAnalyzer().analyze([_make_record("s1", "dev-1", 5, 45.0)])
    assert single_day.status == "insufficient_data"
    assert single_day.metrics["comparison_ready"] is False

    # Explicit ranges where Period B has 0 records
    partial = PeriodComparisonAnalyzer(
        period_a_start=date(2026, 12, 1),
        period_a_end=date(2026, 12, 5),
        period_b_start=date(2026, 12, 10),
        period_b_end=date(2026, 12, 15),
    ).analyze([_make_record("s1", "dev-1", 3, 60.0)])
    assert partial.status == "insufficient_data"
    assert partial.metrics["comparison_ready"] is False
    assert partial.metrics["period_a"]["total_duration_minutes"] == 60.0
    assert partial.metrics["period_b"]["total_duration_minutes"] == 0.0
    assert "no valid activity records in Period B" in partial.metrics["explanations"]["summary"]


def test_period_comparison_rejects_invalid_date_ranges_and_thresholds() -> None:
    with pytest.raises(ValueError):
        PeriodComparisonAnalyzer(period_a_start=date(2026, 12, 10), period_a_end=date(2026, 12, 5))
    with pytest.raises(ValueError):
        PeriodComparisonAnalyzer(period_a_start=date(2026, 12, 1))
    with pytest.raises(ValueError):
        PeriodComparisonAnalyzer(min_flow_session_minutes=0)
    with pytest.raises(ValueError):
        PeriodComparisonAnalyzer(context_switch_threshold_per_hour=0)
