"""Unit tests for the interactive Developer Session Explorer helpers."""

from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from cognistream.analytics import FlowStateAnalyzer
from cognistream.data.models import ActivityRecord
from cognistream.ui.session_explorer import (
    SESSION_TABLE_COLUMNS,
    build_session_explorer_rows,
    build_session_table_rows,
    get_session_detail,
)


def _sample_records() -> list[ActivityRecord]:
    return [
        ActivityRecord(
            session_id="s1",
            developer_id="alice",
            timestamp=datetime(2026, 3, 1, 9, 0, tzinfo=timezone.utc),
            duration_minutes=60.0,
            activity_type="coding",
            context_switches=1,
            interruption_count=0,
            notes="Implemented core parser",
        ),
        ActivityRecord(
            session_id="s2",
            developer_id="alice",
            timestamp=datetime(2026, 3, 2, 14, 0, tzinfo=timezone.utc),
            duration_minutes=20.0,
            activity_type="code_review",
            context_switches=5,
            interruption_count=3,
            notes="",
        ),
        ActivityRecord(
            session_id="s3",
            developer_id="bob",
            timestamp=datetime(2026, 3, 3, 10, 0, tzinfo=timezone.utc),
            duration_minutes=90.0,
            activity_type="debugging",
            context_switches=2,
            interruption_count=1,
            notes="Investigated async lock contention",
        ),
    ]


def test_session_explorer_filtering_by_developer_type_and_date() -> None:
    records = _sample_records()
    flow_res = FlowStateAnalyzer().analyze(records)

    by_dev = build_session_explorer_rows(records, flow_res, developer_id="alice")
    assert [row["session_id"] for row in by_dev] == ["s1", "s2"]

    by_type = build_session_explorer_rows(records, flow_res, activity_type="debugging")
    assert [row["session_id"] for row in by_type] == ["s3"]

    by_date = build_session_explorer_rows(
        records,
        flow_res,
        start_date=date(2026, 3, 2),
        end_date=date(2026, 3, 3),
    )
    assert [row["session_id"] for row in by_date] == ["s3", "s2"]


def test_session_explorer_sorting_and_invalid_sort_field() -> None:
    records = _sample_records()
    flow_res = FlowStateAnalyzer().analyze(records)

    by_duration_desc = build_session_explorer_rows(
        records, flow_res, sort_by="duration_minutes", ascending=False
    )
    assert [row["session_id"] for row in by_duration_desc] == ["s3", "s1", "s2"]

    by_duration_asc = build_session_explorer_rows(
        records, flow_res, sort_by="duration_minutes", ascending=True
    )
    assert [row["session_id"] for row in by_duration_asc] == ["s2", "s1", "s3"]

    by_interruptions = build_session_explorer_rows(
        records, flow_res, sort_by="interruption_count", ascending=False
    )
    assert [row["session_id"] for row in by_interruptions] == ["s2", "s3", "s1"]

    by_switches = build_session_explorer_rows(
        records, flow_res, sort_by="context_switches", ascending=False
    )
    assert [row["session_id"] for row in by_switches] == ["s2", "s3", "s1"]

    with pytest.raises(ValueError, match="Unsupported sort_by field"):
        build_session_explorer_rows(records, flow_res, sort_by="invalid_field")


def test_session_explorer_selection_and_focus_metrics() -> None:
    records = _sample_records()
    flow_res = FlowStateAnalyzer().analyze(records)
    rows = build_session_explorer_rows(records, flow_res, sort_by="timestamp", ascending=True)

    table_rows = build_session_table_rows(rows)
    assert len(table_rows) == 3
    assert tuple(table_rows[0].keys()) == SESSION_TABLE_COLUMNS

    detail = get_session_detail(rows, "s1")
    assert detail is not None
    assert detail["developer_id"] == "alice"
    assert detail["focus_score"] is not None
    assert detail["focus_level"] in {"Deep Flow", "Moderate Focus", "Light Focus", "Fragmented"}
    assert detail["is_uninterrupted"] is True
    assert detail["has_focus_metrics"] is True
    assert detail["notes_display"] == "Implemented core parser"

    blank_notes_detail = get_session_detail(rows, "s2")
    assert blank_notes_detail is not None
    assert blank_notes_detail["notes_display"] == "No notes recorded."

    assert get_session_detail(rows, "does-not-exist") is None
    assert get_session_detail([], "s1") is None


def test_session_explorer_handles_empty_and_missing_values() -> None:
    assert build_session_explorer_rows([]) == []
    assert build_session_table_rows([]) == []
    assert get_session_detail([], None) is None

    incomplete_records = [
        SimpleNamespace(
            session_id="partial-1",
            developer_id="",
            timestamp=None,
            duration_minutes=None,
            activity_type="",
            context_switches=None,
            interruption_count=None,
            notes=None,
        ),
        ActivityRecord(
            session_id="valid-1",
            developer_id="alice",
            timestamp=datetime(2026, 3, 5, 11, 0, tzinfo=timezone.utc),
            duration_minutes=45.0,
            activity_type="coding",
            context_switches=1,
            interruption_count=0,
            notes="Solid session",
        ),
    ]
    rows = build_session_explorer_rows(incomplete_records, flow_result=None, sort_by="duration_minutes")
    assert [row["session_id"] for row in rows] == ["valid-1", "partial-1"]

    missing_detail = get_session_detail(rows, "partial-1")
    assert missing_detail is not None
    assert missing_detail["developer_id"] == "unknown"
    assert missing_detail["activity_type"] == "unknown"
    assert missing_detail["timestamp_utc"] == "Unknown"
    assert missing_detail["duration_minutes"] is None
    assert missing_detail["has_focus_metrics"] is False
    assert missing_detail["focus_level"] == "Unavailable"
