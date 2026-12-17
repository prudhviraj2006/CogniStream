"""Data ingestion and persistence helpers for developer activity records."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Iterable

from cognistream.data.models import ActivityRecord, IngestionValidationReport
from cognistream.data.preprocessor import (
    VALID_DUPLICATE_STRATEGIES,
    detect_duplicate_session_ids,
    normalize_activity_records,
)

REQUIRED_ACTIVITY_FIELDS = (
    "session_id",
    "developer_id",
    "timestamp",
    "duration_minutes",
    "activity_type",
)


def _strip_bom_and_whitespace(content: str) -> str:
    """Remove a leading UTF-8 BOM if present without altering valid inner text."""
    return content.lstrip("\ufeff")


def _parse_json_rows(
    cleaned_content: str,
) -> tuple[list[ActivityRecord], list[str], int]:
    """Parse JSON activity payload into valid records, record-level errors, and row count."""
    try:
        payload = json.loads(cleaned_content)
    except json.JSONDecodeError as exc:
        return [], [f"Invalid JSON syntax: {exc.msg} (line {exc.lineno})"], 0

    if not isinstance(payload, list):
        return [], ["JSON activity file must contain a list of records"], 0

    valid_records: list[ActivityRecord] = []
    errors: list[str] = []
    for idx, item in enumerate(payload, start=1):
        if not isinstance(item, dict):
            errors.append(f"Record #{idx}: must be a JSON object")
            continue
        try:
            valid_records.append(ActivityRecord.from_dict(item))
        except ValueError as exc:
            errors.append(f"Record #{idx}: {exc}")
    return valid_records, errors, len(payload)


def _parse_csv_rows(
    cleaned_content: str,
) -> tuple[list[ActivityRecord], list[str], int, int]:
    """Parse CSV activity payload into valid records, errors, rows seen, and empty rows."""
    handle = io.StringIO(cleaned_content)
    reader = csv.DictReader(handle)
    if not reader.fieldnames:
        return [], ["CSV activity file is missing a header row"], 0, 0

    cleaned_headers = [name.strip() if name is not None else "" for name in reader.fieldnames]
    reader.fieldnames = cleaned_headers

    if any(header == "" for header in cleaned_headers):
        return [], ["CSV header contains an empty column name"], 0, 0

    missing_headers = [field for field in REQUIRED_ACTIVITY_FIELDS if field not in cleaned_headers]
    if missing_headers:
        return (
            [],
            [f"Missing required activity fields: {', '.join(missing_headers)}"],
            0,
            0,
        )

    valid_records: list[ActivityRecord] = []
    errors: list[str] = []
    total_rows = 0
    empty_rows = 0

    for row_num, raw_row in enumerate(reader, start=2):
        # Skip completely blank rows (all values None or whitespace-only)
        non_extra_values = [
            val for key, val in raw_row.items() if key is not None
        ]
        extra_values = raw_row.get(None)
        if all(val is None or str(val).strip() == "" for val in non_extra_values) and not extra_values:
            empty_rows += 1
            continue

        total_rows += 1
        if extra_values:
            errors.append(
                f"CSV row {row_num}: malformed row has extra column value(s) beyond header"
            )
            continue

        cleaned_row = {
            key: (val.strip() if isinstance(val, str) else val)
            for key, val in raw_row.items()
            if key is not None
        }
        try:
            valid_records.append(ActivityRecord.from_dict(cleaned_row))
        except ValueError as exc:
            errors.append(f"CSV row {row_num}: {exc}")

    return valid_records, errors, total_rows, empty_rows


def ingest_activity_records_from_text(
    content: str,
    file_format: str,
    *,
    duplicate_strategy: str = "keep_last",
) -> IngestionValidationReport:
    """Validate and ingest raw JSON or CSV text, preserving valid records and diagnostics."""
    if duplicate_strategy not in VALID_DUPLICATE_STRATEGIES:
        raise ValueError(
            f"Unsupported duplicate_strategy '{duplicate_strategy}'. "
            f"Expected one of: {', '.join(VALID_DUPLICATE_STRATEGIES)}."
        )

    normalized_format = file_format.lower().lstrip(".")
    if normalized_format not in {"json", "csv"}:
        return IngestionValidationReport(
            errors=[f"Unsupported activity file format: .{normalized_format}"],
            duplicate_strategy=duplicate_strategy,
        )

    cleaned = _strip_bom_and_whitespace(content)
    if not cleaned.strip():
        return IngestionValidationReport(
            errors=["Activity input is empty"],
            duplicate_strategy=duplicate_strategy,
        )

    empty_rows = 0
    if normalized_format == "json":
        valid_records, errors, total_rows = _parse_json_rows(cleaned)
    else:
        valid_records, errors, total_rows, empty_rows = _parse_csv_rows(cleaned)

    warnings: list[str] = []
    if empty_rows > 0:
        warnings.append(f"Skipped {empty_rows} empty CSV row(s).")

    duplicates = detect_duplicate_session_ids(valid_records)
    duplicate_ids = tuple(sorted(duplicates.keys()))
    duplicate_occurrences = {sid: len(idxs) for sid, idxs in duplicates.items()}

    if duplicates:
        dup_desc = ", ".join(f"{sid} ({count}x)" for sid, count in sorted(duplicate_occurrences.items()))
        if duplicate_strategy == "error":
            errors.append(f"Duplicate session_id(s) detected: {dup_desc}")
            normalized_records: list[ActivityRecord] = []
        else:
            warnings.append(
                f"Duplicate session_id(s) detected ({dup_desc}); applied strategy '{duplicate_strategy}'."
            )
            normalized_records = normalize_activity_records(
                valid_records, duplicate_strategy=duplicate_strategy
            )
    else:
        normalized_records = normalize_activity_records(
            valid_records, duplicate_strategy=duplicate_strategy
        )

    return IngestionValidationReport(
        valid_records=valid_records,
        normalized_records=normalized_records,
        errors=errors,
        warnings=warnings,
        duplicate_session_ids=duplicate_ids,
        duplicate_occurrences=duplicate_occurrences,
        duplicate_strategy=duplicate_strategy,
        total_rows_seen=total_rows,
        empty_rows_skipped=empty_rows,
    )


def ingest_activity_records(
    source_path: Path,
    *,
    duplicate_strategy: str = "keep_last",
) -> IngestionValidationReport:
    """Validate and ingest a JSON or CSV file, returning an IngestionValidationReport."""
    if not source_path.exists():
        raise FileNotFoundError(f"Activity data file not found: {source_path}")

    content = source_path.read_text(encoding="utf-8-sig")
    return ingest_activity_records_from_text(
        content, source_path.suffix, duplicate_strategy=duplicate_strategy
    )


def load_activity_records_from_text(
    content: str,
    file_format: str,
    *,
    duplicate_strategy: str = "keep_last",
) -> list[ActivityRecord]:
    """Strictly parse developer activity records from raw JSON or CSV text."""
    report = ingest_activity_records_from_text(
        content, file_format, duplicate_strategy=duplicate_strategy
    )
    if report.errors:
        raise ValueError(report.errors[0])
    return report.valid_records


def load_activity_records(
    source_path: Path,
    *,
    duplicate_strategy: str = "keep_last",
) -> list[ActivityRecord]:
    """Load developer activity records from a JSON or CSV file."""
    if not source_path.exists():
        raise FileNotFoundError(f"Activity data file not found: {source_path}")

    content = source_path.read_text(encoding="utf-8-sig")
    return load_activity_records_from_text(
        content, source_path.suffix, duplicate_strategy=duplicate_strategy
    )


def save_processed_records(records: Iterable[ActivityRecord], target_path: Path) -> Path:
    """Persist normalized activity records to a JSON file."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [record.to_dict() for record in records]
    target_path.write_text(json.dumps(serialized, indent=2), encoding="utf-8")
    return target_path
