"""Tests for developer activity models, loading, and preprocessing."""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from cognistream.data import (
    ActivityRecord,
    detect_duplicate_session_ids,
    ingest_activity_records,
    ingest_activity_records_from_text,
    load_activity_records,
    load_activity_records_from_text,
    normalize_activity_records,
    partition_valid_records,
    save_processed_records,
    summarize_records,
)


def test_load_sample_activity_json() -> None:
    sample_path = Path(__file__).resolve().parents[1] / "data" / "sample" / "sample_activity.json"
    records = load_activity_records(sample_path)
    assert len(records) == 2
    assert records[0].session_id == "sample-001"
    assert records[0].activity_type == "deep_coding"


def test_load_activity_csv_and_normalize(tmp_path: Path) -> None:
    csv_file = tmp_path / "activity.csv"
    csv_file.write_text(
        "\n".join(
            [
                "session_id,developer_id,timestamp,duration_minutes,activity_type,context_switches,interruption_count",
                "s2,dev-1,2026-12-14T11:00:00Z,30,Debugging,2,1",
                "s1,dev-1,2026-12-14T09:00:00Z,50,Deep_Coding,0,0",
                "s2,dev-1,2026-12-14T11:00:00Z,35,Debugging,2,1",
            ]
        ),
        encoding="utf-8",
    )

    loaded = load_activity_records(csv_file)
    normalized = normalize_activity_records(loaded)
    assert [r.session_id for r in normalized] == ["s1", "s2"]
    assert normalized[1].duration_minutes == 35.0

    summary = summarize_records(normalized)
    assert summary.record_count == 2
    assert summary.total_duration_minutes == 85.0
    assert summary.activity_types == ("debugging", "deep_coding")

    out_path = save_processed_records(normalized, tmp_path / "processed" / "out.json")
    assert out_path.exists()


def test_negative_duration_raises_value_error() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        ActivityRecord.from_dict(
            {
                "session_id": "bad-1",
                "developer_id": "dev-1",
                "timestamp": "2026-12-14T09:00:00Z",
                "duration_minutes": -5,
                "activity_type": "coding",
            }
        )


def test_missing_timestamp_and_mixed_timezone_handling() -> None:
    with pytest.raises(ValueError, match="timestamp"):
        ActivityRecord.from_dict(
            {
                "session_id": "bad-ts",
                "developer_id": "dev-1",
                "timestamp": "",
                "duration_minutes": 20,
                "activity_type": "coding",
            }
        )

    naive = ActivityRecord(
        session_id="naive-1",
        developer_id="dev-1",
        timestamp=datetime(2026, 12, 15, 11, 0),
        duration_minutes=30.0,
        activity_type="coding",
    )
    aware = ActivityRecord(
        session_id="aware-1",
        developer_id="dev-1",
        timestamp=datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc),
        duration_minutes=40.0,
        activity_type="coding",
    )
    missing_ts = ActivityRecord(
        session_id="missing-ts",
        developer_id="dev-1",
        timestamp=None,  # type: ignore[arg-type]
        duration_minutes=20.0,
        activity_type="coding",
    )

    normalized = normalize_activity_records([naive, missing_ts, aware])
    assert [r.session_id for r in normalized] == ["aware-1", "naive-1"]

    valid, reasons = partition_valid_records([naive, missing_ts, aware])
    assert [r.session_id for r in valid] == ["aware-1", "naive-1"]
    assert len(reasons) == 1


def test_utf8_bom_whitespace_and_empty_csv_rows(tmp_path: Path) -> None:
    csv_file = tmp_path / "bom_whitespace.csv"
    csv_content = (
        "\ufeff session_id , developer_id , timestamp , duration_minutes , activity_type , context_switches , interruption_count \n"
        "  s1 , alice , 2026-12-16T09:00:00Z , 45 ,  Deep_Coding , , \n"
        " , , , , , , \n"
        "\n"
        " s2 , alice , 2026-12-16T10:30:00Z , 25 , Code_Review , 3 , 1 \n"
    )
    csv_file.write_text(csv_content, encoding="utf-8")

    report = ingest_activity_records(csv_file)
    assert not report.has_errors
    assert report.empty_rows_skipped == 1
    assert report.total_rows_seen == 2
    assert len(report.valid_records) == 2
    assert report.valid_records[0].session_id == "s1"
    assert report.valid_records[0].activity_type == "deep_coding"
    assert report.valid_records[0].context_switches == 0
    assert report.valid_records[0].interruption_count == 0
    assert any("empty CSV row" in msg for msg in report.warnings)


def test_duplicate_session_detection_and_strategies() -> None:
    json_with_dups = (
        "\ufeff"
        "["
        '{"session_id":"dup-1","developer_id":"dev-1","timestamp":"2026-12-16T09:00:00Z","duration_minutes":30,"activity_type":"coding"},'
        '{"session_id":"u-2","developer_id":"dev-1","timestamp":"2026-12-16T10:00:00Z","duration_minutes":20,"activity_type":"review"},'
        '{"session_id":"dup-1","developer_id":"dev-1","timestamp":"2026-12-16T09:00:00Z","duration_minutes":55,"activity_type":"coding"}'
        "]"
    )

    loaded = load_activity_records_from_text(json_with_dups, ".json")
    duplicates = detect_duplicate_session_ids(loaded)
    assert duplicates == {"dup-1": [0, 2]}

    keep_last = normalize_activity_records(loaded, duplicate_strategy="keep_last")
    assert len(keep_last) == 2
    assert keep_last[0].duration_minutes == 55.0

    keep_first = normalize_activity_records(loaded, duplicate_strategy="keep_first")
    assert len(keep_first) == 2
    assert keep_first[0].duration_minutes == 30.0

    with pytest.raises(ValueError, match="Duplicate session_id"):
        normalize_activity_records(loaded, duplicate_strategy="error")

    error_report = ingest_activity_records_from_text(
        json_with_dups, ".json", duplicate_strategy="error"
    )
    assert error_report.has_errors
    assert error_report.duplicate_session_ids == ("dup-1",)
    assert error_report.duplicate_occurrences == {"dup-1": 2}
    assert len(error_report.valid_records) == 3
    assert error_report.normalized_records == []


def test_mixed_valid_and_malformed_csv_preserves_valid_records() -> None:
    mixed_csv = "\n".join(
        [
            "session_id,developer_id,timestamp,duration_minutes,activity_type,context_switches,interruption_count",
            "ok-1,dev-1,2026-12-16T09:00:00Z,40,deep_coding,1,0",
            "bad-ts,dev-1,not-a-timestamp,30,coding,0,0",
            "bad-num,dev-1,2026-12-16T10:00:00Z,abc,coding,0,0",
            "bad-neg-sw,dev-1,2026-12-16T10:30:00Z,25,coding,-2,0",
            "extra-cols,dev-1,2026-12-16T11:00:00Z,20,coding,0,0,unexpected_extra",
            "ok-2,dev-2,2026-12-16T11:30:00Z,50,debugging,2,1",
        ]
    )

    report = ingest_activity_records_from_text(mixed_csv, "csv")
    assert report.has_errors
    assert report.total_rows_seen == 6
    assert [r.session_id for r in report.valid_records] == ["ok-1", "ok-2"]
    assert len(report.errors) == 4
    assert "CSV row 3" in report.errors[0]
    assert "Invalid timestamp" in report.errors[0]
    assert "CSV row 4" in report.errors[1]
    assert "CSV row 5" in report.errors[2]
    assert "non-negative" in report.errors[2]
    assert "CSV row 6" in report.errors[3]
    assert "extra column" in report.errors[3]


def test_empty_and_invalid_files_rejected_clearly(tmp_path: Path) -> None:
    empty_file = tmp_path / "empty.csv"
    empty_file.write_text("   \n", encoding="utf-8")

    with pytest.raises(ValueError, match="empty"):
        load_activity_records(empty_file)

    missing_cols = "session_id,developer_id\ns1,dev-1\n"
    with pytest.raises(ValueError, match="Missing required activity fields"):
        load_activity_records_from_text(missing_cols, "csv")

    bad_json_report = ingest_activity_records_from_text(
        '[{"session_id": "ok", "developer_id": "d1", "timestamp": "2026-12-16T09:00:00Z", "duration_minutes": 20, "activity_type": "coding"}, "not-an-object"]',
        "json",
    )
    assert len(bad_json_report.valid_records) == 1
    assert bad_json_report.errors == ["Record #2: must be a JSON object"]

    # Non-integer / negative optional counts are rejected instead of silently clamped
    with pytest.raises(ValueError, match="context_switches must be non-negative"):
        ActivityRecord.from_dict(
            {
                "session_id": "s1",
                "developer_id": "d1",
                "timestamp": "2026-12-16T09:00:00Z",
                "duration_minutes": 20,
                "activity_type": "coding",
                "context_switches": -1,
            }
        )
    with pytest.raises(ValueError, match="interruption_count must be a non-negative integer"):
        ActivityRecord.from_dict(
            {
                "session_id": "s1",
                "developer_id": "d1",
                "timestamp": "2026-12-16T09:00:00Z",
                "duration_minutes": 20,
                "activity_type": "coding",
                "interruption_count": "not-an-int",
            }
        )
