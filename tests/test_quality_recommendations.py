"""Unit tests for actionable data-quality recommendations."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from cognistream.analytics import DataQualityProfiler, DataQualityRecommendationAnalyzer
from cognistream.analytics.quality_recommendations import generate_quality_recommendations
from cognistream.data.models import ActivityRecord


def _clean_records() -> list[ActivityRecord]:
    return [
        ActivityRecord(
            session_id="clean-1",
            developer_id="alice",
            timestamp=datetime(2026, 3, 1, 9, 0, tzinfo=timezone.utc),
            duration_minutes=60.0,
            activity_type="coding",
            context_switches=1,
            interruption_count=0,
            notes="Deep work",
        ),
        ActivityRecord(
            session_id="clean-2",
            developer_id="alice",
            timestamp=datetime(2026, 3, 1, 11, 0, tzinfo=timezone.utc),
            duration_minutes=45.0,
            activity_type="testing",
            context_switches=1,
            interruption_count=0,
            notes="Regression suite",
        ),
    ]


def test_recommendations_clean_and_empty_datasets() -> None:
    analyzer = DataQualityRecommendationAnalyzer()

    empty_res = analyzer.analyze([])
    assert empty_res.analyzer == "data_quality_recommendations"
    assert empty_res.status == "insufficient_data"
    assert empty_res.metrics["total_recommendations"] == 0
    assert empty_res.metrics["highest_priority"] == "None"
    assert empty_res.metrics["records_modified"] is False

    clean = _clean_records()
    clean_res = analyzer.analyze(clean)
    assert clean_res.status == "ok"
    assert clean_res.metrics["total_recommendations"] == 0
    assert clean_res.metrics["recommendations"] == []
    assert clean_res.metrics["records_modified"] is False


def test_recommendations_cover_overlaps_durations_missing_info_and_priority_order() -> None:
    records = [
        # Overlapping pair -> High priority
        ActivityRecord(
            session_id="ov-1",
            developer_id="alice",
            timestamp=datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc),
            duration_minutes=60.0,
            activity_type="coding",
            context_switches=1,
            interruption_count=0,
        ),
        ActivityRecord(
            session_id="ov-2",
            developer_id="alice",
            timestamp=datetime(2026, 3, 2, 9, 30, tzinfo=timezone.utc),
            duration_minutes=45.0,
            activity_type="debugging",
            context_switches=2,
            interruption_count=1,
        ),
        # Zero duration + blank developer_id -> Medium priorities
        ActivityRecord(
            session_id="zero-1",
            developer_id="",
            timestamp=datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc),
            duration_minutes=0.0,
            activity_type="meeting",
            context_switches=0,
            interruption_count=0,
        ),
        # Unusually long + high context switches + high interruptions -> Medium + Low
        ActivityRecord(
            session_id="long-1",
            developer_id="bob",
            timestamp=datetime(2026, 3, 2, 13, 0, tzinfo=timezone.utc),
            duration_minutes=320.0,
            activity_type="coding",
            context_switches=22,
            interruption_count=14,
        ),
        # Invalid/missing activity information -> High priority
        ActivityRecord(
            session_id="bad-1",
            developer_id="bob",
            timestamp=None,  # type: ignore[arg-type]
            duration_minutes=-5.0,
            activity_type="",
            context_switches=0,
            interruption_count=0,
        ),
    ]
    snapshot_ids = [r.session_id for r in records]

    quality_res = DataQualityProfiler().analyze(records)
    rec_res = DataQualityRecommendationAnalyzer().analyze(records, quality_result=quality_res)

    assert rec_res.status == "ok"
    assert rec_res.metrics["records_modified"] is False
    # Verify original records list and objects were not modified or deleted
    assert [r.session_id for r in records] == snapshot_ids
    assert len(records) == 5

    recs = rec_res.metrics["recommendations"]
    categories = {item["category"]: item for item in recs}
    assert "overlapping_sessions" in categories
    assert categories["overlapping_sessions"]["priority"] == "High"
    assert categories["overlapping_sessions"]["affected_session_ids"] == ["ov-1", "ov-2"]

    assert "invalid_or_missing_information" in categories
    assert categories["invalid_or_missing_information"]["priority"] == "High"
    assert "bad-1" in categories["invalid_or_missing_information"]["affected_session_ids"]

    assert "zero_duration_sessions" in categories
    assert categories["zero_duration_sessions"]["priority"] == "Medium"
    assert "unusually_long_sessions" in categories
    assert categories["unusually_long_sessions"]["priority"] == "Medium"
    assert "missing_developer_identifier" in categories
    assert categories["missing_developer_identifier"]["priority"] == "Medium"

    assert "high_context_switches" in categories
    assert categories["high_context_switches"]["priority"] == "Low"
    assert "high_interruptions" in categories
    assert categories["high_interruptions"]["priority"] == "Low"

    # Priorities must be ordered High -> Medium -> Low
    priorities = [item["priority"] for item in recs]
    order_values = [{"High": 0, "Medium": 1, "Low": 2}[p] for p in priorities]
    assert order_values == sorted(order_values)
    assert rec_res.metrics["highest_priority"] == "High"

    for item in recs:
        assert item["explanation"]
        assert item["recommended_action"]


def test_generate_quality_recommendations_validates_input_type() -> None:
    with pytest.raises(TypeError, match="AnalyticsResult"):
        generate_quality_recommendations(SimpleNamespace(metrics={}))  # type: ignore[arg-type]


def test_recommendations_export_across_formats_and_privacy_anonymization() -> None:
    from cognistream.data import summarize_records
    from cognistream.reporting import (
        build_report_payload,
        format_report_csv,
        format_report_json,
        format_report_markdown,
        format_report_pdf,
    )

    records = [
        ActivityRecord(
            session_id="exp-ov-1",
            developer_id="secret.dev@example.com",
            timestamp=datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc),
            duration_minutes=60.0,
            activity_type="coding",
        ),
        ActivityRecord(
            session_id="exp-ov-2",
            developer_id="secret.dev@example.com",
            timestamp=datetime(2026, 3, 2, 9, 20, tzinfo=timezone.utc),
            duration_minutes=45.0,
            activity_type="debugging",
        ),
    ]
    rec_res = DataQualityRecommendationAnalyzer().analyze(records)
    payload = build_report_payload(summarize_records(records), [rec_res])

    md = format_report_markdown(payload)
    assert "## Data Quality Recommendations" in md
    assert "Review overlapping activity intervals" in md
    assert "exp-ov-1" in md

    csv_text = format_report_csv(payload)
    assert "data_quality_recommendations," in csv_text

    pdf_bytes = format_report_pdf(payload)
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert b"Data Quality Recommendations" in pdf_bytes

    anon_json = format_report_json(payload, anonymize_developers=True)
    assert "secret.dev@example.com" not in anon_json
    assert "Developer 1" in anon_json
