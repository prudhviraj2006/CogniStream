"""Tests for developer activity models, loading, and preprocessing."""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from cognistream.data import (
    ActivityRecord,
    load_activity_records,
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
