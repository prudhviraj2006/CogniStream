"""Rule-based activity data quality profiling module."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
import math
from typing import Any, Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.data.models import ActivityRecord
from cognistream.data.preprocessor import sortable_timestamp

WARNING_TYPES = (
    "overlapping_interval",
    "zero_duration_session",
    "unusually_long_session",
    "high_context_switches",
    "high_interruptions",
    "invalid_record",
)


def _is_valid_finite_number(value: Any) -> bool:
    """Return True if value is a finite int or float (excluding booleans)."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _make_warning(
    warning_type: str,
    session_id: str,
    developer_id: str,
    explanation: str,
    session_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Create a structured quality warning record."""
    return {
        "warning_type": warning_type,
        "severity": "warning",
        "session_id": session_id,
        "session_ids": session_ids or [session_id],
        "developer_id": developer_id,
        "explanation": explanation,
    }


class DataQualityProfiler(BaseAnalyzer):
    """Profiles ActivityRecord collections for potential logging anomalies without modifying data.

    Detected anomalies are emitted as informational warnings for review rather than
    automatic proof of incorrect data.
    """

    name = "data_quality"

    def __init__(
        self,
        max_session_duration_minutes: float = 240.0,
        max_context_switches: int = 15,
        max_interruptions: int = 10,
    ) -> None:
        if max_session_duration_minutes <= 0:
            raise ValueError("max_session_duration_minutes must be positive")
        if max_context_switches < 0:
            raise ValueError("max_context_switches must be non-negative")
        if max_interruptions < 0:
            raise ValueError("max_interruptions must be non-negative")
        self.max_session_duration_minutes = float(max_session_duration_minutes)
        self.max_context_switches = max_context_switches
        self.max_interruptions = max_interruptions

    def _detect_overlaps(
        self,
        records_by_developer: dict[str, list[ActivityRecord]],
    ) -> list[dict[str, Any]]:
        """Detect overlapping [start, end) intervals within each developer's timeline."""
        overlap_warnings: list[dict[str, Any]] = []

        for dev_id in sorted(records_by_developer.keys()):
            dev_records = sorted(
                records_by_developer[dev_id],
                key=lambda item: (sortable_timestamp(item.timestamp), item.session_id),
            )
            active_end: datetime | None = None
            active_session_id: str | None = None

            for record in dev_records:
                start = sortable_timestamp(record.timestamp)
                end = start + timedelta(minutes=float(record.duration_minutes))

                if active_end is not None and active_session_id is not None and start < active_end:
                    overlap_end = min(end, active_end)
                    overlap_minutes = round((overlap_end - start).total_seconds() / 60.0, 2)
                    overlap_warnings.append(
                        _make_warning(
                            warning_type="overlapping_interval",
                            session_id=record.session_id,
                            session_ids=[active_session_id, record.session_id],
                            developer_id=dev_id,
                            explanation=(
                                f"Developer '{dev_id}' sessions '{active_session_id}' and "
                                f"'{record.session_id}' overlap by {overlap_minutes:.2f} min "
                                "(may reflect concurrent tasks or logging overlap)."
                            ),
                        )
                    )
                if active_end is None or end > active_end:
                    active_end = end
                    active_session_id = record.session_id

        return overlap_warnings

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Profile activity records for overlaps, zero/long durations, and unusual counts."""
        warning_counts = {wtype: 0 for wtype in WARNING_TYPES}

        if not records:
            return AnalyticsResult(
                analyzer=self.name,
                status="insufficient_data",
                record_count=0,
                metrics={
                    "total_records_profiled": 0,
                    "analyzable_records": 0,
                    "invalid_record_count": 0,
                    "zero_duration_count": 0,
                    "unusually_long_session_count": 0,
                    "high_context_switch_count": 0,
                    "high_interruption_count": 0,
                    "overlapping_interval_count": 0,
                    "total_warnings": 0,
                    "warning_counts_by_type": warning_counts,
                    "flagged_session_ids": [],
                    "clean_record_count": 0,
                    "clean_record_ratio": 0.0,
                    "quality_status": "Insufficient Data",
                    "thresholds": {
                        "max_session_duration_minutes": self.max_session_duration_minutes,
                        "max_context_switches": self.max_context_switches,
                        "max_interruptions": self.max_interruptions,
                    },
                    "warnings": [],
                },
                notes="No activity records available for data quality profiling.",
            )

        warnings: list[dict[str, Any]] = []
        records_by_developer: dict[str, list[ActivityRecord]] = defaultdict(list)
        indices_by_session: dict[str, list[int]] = defaultdict(list)
        flagged_indices: set[int] = set()
        analyzable_count = 0
        invalid_count = 0

        for idx, record in enumerate(records):
            if not isinstance(record, ActivityRecord):
                invalid_count += 1
                flagged_indices.add(idx)
                warnings.append(
                    _make_warning(
                        warning_type="invalid_record",
                        session_id=f"record-{idx}",
                        developer_id="unknown",
                        explanation=f"Record #{idx} is not an ActivityRecord instance.",
                    )
                )
                continue

            session_id = (record.session_id or "").strip() or f"record-{idx}"
            dev_id = (record.developer_id or "").strip() or "unknown"
            indices_by_session[session_id].append(idx)

            invalid_reasons: list[str] = []
            if not (record.session_id or "").strip():
                invalid_reasons.append("missing session_id")
            if not (record.activity_type or "").strip():
                invalid_reasons.append("missing activity_type")
            if not isinstance(record.timestamp, datetime):
                invalid_reasons.append("missing or invalid timestamp")
            if not _is_valid_finite_number(record.duration_minutes) or record.duration_minutes < 0:
                invalid_reasons.append("duration_minutes must be finite and >= 0")
            if not isinstance(record.context_switches, int) or isinstance(record.context_switches, bool) or record.context_switches < 0:
                invalid_reasons.append("context_switches must be >= 0")
            if not isinstance(record.interruption_count, int) or isinstance(record.interruption_count, bool) or record.interruption_count < 0:
                invalid_reasons.append("interruption_count must be >= 0")

            if invalid_reasons:
                invalid_count += 1
                flagged_indices.add(idx)
                warnings.append(
                    _make_warning(
                        warning_type="invalid_record",
                        session_id=session_id,
                        developer_id=dev_id,
                        explanation=(
                            f"Session '{session_id}' has incomplete/invalid fields: "
                            f"{', '.join(invalid_reasons)}."
                        ),
                    )
                )
                continue

            analyzable_count += 1
            duration = float(record.duration_minutes)

            if duration == 0.0:
                flagged_indices.add(idx)
                warnings.append(
                    _make_warning(
                        warning_type="zero_duration_session",
                        session_id=session_id,
                        developer_id=dev_id,
                        explanation=(
                            f"Session '{session_id}' recorded 0.0 minutes (may indicate an "
                            "instantaneous event or incomplete timer log)."
                        ),
                    )
                )
            else:
                records_by_developer[dev_id].append(record)
                if duration > self.max_session_duration_minutes:
                    flagged_indices.add(idx)
                    warnings.append(
                        _make_warning(
                            warning_type="unusually_long_session",
                            session_id=session_id,
                            developer_id=dev_id,
                            explanation=(
                                f"Session '{session_id}' lasted {duration:.1f} min, exceeding "
                                f"the {self.max_session_duration_minutes:.1f} min review threshold "
                                "(may reflect an unpaused timer or extended work block)."
                            ),
                        )
                    )

            if record.context_switches > self.max_context_switches:
                flagged_indices.add(idx)
                warnings.append(
                    _make_warning(
                        warning_type="high_context_switches",
                        session_id=session_id,
                        developer_id=dev_id,
                        explanation=(
                            f"Session '{session_id}' recorded {record.context_switches} context "
                            f"switches, exceeding the {self.max_context_switches} switch review threshold."
                        ),
                    )
                )

            if record.interruption_count > self.max_interruptions:
                flagged_indices.add(idx)
                warnings.append(
                    _make_warning(
                        warning_type="high_interruptions",
                        session_id=session_id,
                        developer_id=dev_id,
                        explanation=(
                            f"Session '{session_id}' recorded {record.interruption_count} "
                            f"interruptions, exceeding the {self.max_interruptions} interruption "
                            "review threshold."
                        ),
                    )
                )

        overlap_warnings = self._detect_overlaps(records_by_developer)
        for item in overlap_warnings:
            for sid in item["session_ids"]:
                flagged_indices.update(indices_by_session.get(sid, []))
        warnings.extend(overlap_warnings)

        for item in warnings:
            warning_counts[item["warning_type"]] += 1

        flagged_ids: set[str] = set()
        for item in warnings:
            flagged_ids.update(item["session_ids"])

        clean_count = len(records) - len(flagged_indices)
        clean_ratio = round(clean_count / len(records), 2)
        quality_status = "Warnings Detected" if warnings else "No Warnings"

        return AnalyticsResult(
            analyzer=self.name,
            status="rule_based",
            record_count=len(records),
            metrics={
                "total_records_profiled": len(records),
                "analyzable_records": analyzable_count,
                "invalid_record_count": invalid_count,
                "zero_duration_count": warning_counts["zero_duration_session"],
                "unusually_long_session_count": warning_counts["unusually_long_session"],
                "high_context_switch_count": warning_counts["high_context_switches"],
                "high_interruption_count": warning_counts["high_interruptions"],
                "overlapping_interval_count": warning_counts["overlapping_interval"],
                "total_warnings": len(warnings),
                "warning_counts_by_type": warning_counts,
                "flagged_session_ids": sorted(flagged_ids),
                "clean_record_count": clean_count,
                "clean_record_ratio": clean_ratio,
                "quality_status": quality_status,
                "thresholds": {
                    "max_session_duration_minutes": self.max_session_duration_minutes,
                    "max_context_switches": self.max_context_switches,
                    "max_interruptions": self.max_interruptions,
                },
                "warnings": warnings,
            },
            notes=(
                "Rule-based data quality checks identify potential logging anomalies as "
                "informational warnings for review, not automatic proof of incorrect data. "
                "Original records are never modified or deleted."
            ),
        )
