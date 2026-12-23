"""Privacy-friendly anonymization and redaction helpers for exported reports."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from typing import Any, Mapping, Sequence

from cognistream.data.models import ActivityRecord

PRIVACY_LIMITATIONS_NOTE = (
    "Privacy Notice: Export privacy options do not guarantee complete anonymity. "
    "When enabled, developer IDs are replaced with sequential labels (e.g., Developer 1, "
    "Developer 2) and/or session notes are redacted, while original in-memory records "
    "remain unchanged. Timestamps, session IDs, durations, activity types, and behavioral "
    "patterns remain in the exported report."
)


def build_developer_alias_map(developer_ids: Sequence[str]) -> dict[str, str]:
    """Create a deterministic mapping from sorted developer IDs to 'Developer N' labels."""
    unique_ids = sorted({(dev_id or "").strip() or "unknown" for dev_id in developer_ids})
    return {dev_id: f"Developer {index}" for index, dev_id in enumerate(unique_ids, start=1)}


def prepare_privacy_filtered_records(
    records: Sequence[ActivityRecord],
    *,
    anonymize_developers: bool = False,
    redact_notes: bool = False,
) -> tuple[list[ActivityRecord], dict[str, Any]]:
    """Return new ActivityRecord copies with optional developer aliases and redacted notes.

    Original records passed in ``records`` are never mutated.
    """
    alias_map = (
        build_developer_alias_map([r.developer_id for r in records])
        if anonymize_developers
        else {}
    )

    transformed: list[ActivityRecord] = []
    redacted_count = 0
    for record in records:
        new_dev_id = record.developer_id
        if anonymize_developers:
            key = (record.developer_id or "").strip() or "unknown"
            new_dev_id = alias_map[key]

        new_notes = record.notes
        if redact_notes and record.notes:
            new_notes = "[REDACTED]"
            redacted_count += 1

        transformed.append(
            replace(record, developer_id=new_dev_id, notes=new_notes)
        )

    metadata = {
        "anonymized_developers": anonymize_developers,
        "redacted_notes": redact_notes,
        "anonymized_developer_count": len(alias_map),
        "redacted_notes_count": redacted_count,
        "note": PRIVACY_LIMITATIONS_NOTE,
    }
    return transformed, metadata


def _collect_payload_developer_ids(payload: Mapping[str, Any]) -> list[str]:
    """Collect distinct developer IDs referenced inside a report payload."""
    found: set[str] = set()
    results = payload.get("analytics_results")
    if not isinstance(results, Sequence) or isinstance(results, (str, bytes)):
        return []

    dev_dict_keys = (
        "developer_summaries",
        "developer_comparisons",
        "developer_rhythms",
        "developer_workloads",
        "developer_forecasts",
        "developer_period_comparisons",
    )

    for entry in results:
        if not isinstance(entry, Mapping):
            continue
        metrics = entry.get("metrics")
        if not isinstance(metrics, Mapping):
            continue

        for list_key in ("developer_ids", "low_volume_developers"):
            vals = metrics.get(list_key)
            if isinstance(vals, Sequence) and not isinstance(vals, (str, bytes)):
                found.update(str(v) for v in vals if v)

        for dict_key in dev_dict_keys:
            mapping = metrics.get(dict_key)
            if isinstance(mapping, Mapping):
                found.update(str(k) for k in mapping.keys() if k)

        profiles = metrics.get("developer_profiles")
        if isinstance(profiles, Sequence) and not isinstance(profiles, (str, bytes)):
            for prof in profiles:
                if isinstance(prof, Mapping) and prof.get("developer_id"):
                    found.add(str(prof["developer_id"]))

        warnings = metrics.get("warnings")
        if isinstance(warnings, Sequence) and not isinstance(warnings, (str, bytes)):
            for warn in warnings:
                if isinstance(warn, Mapping) and warn.get("developer_id"):
                    found.add(str(warn["developer_id"]))

        recommendations = metrics.get("recommendations")
        if isinstance(recommendations, Sequence) and not isinstance(recommendations, (str, bytes)):
            for rec in recommendations:
                if not isinstance(rec, Mapping):
                    continue
                rec_devs = rec.get("developer_ids")
                if isinstance(rec_devs, Sequence) and not isinstance(rec_devs, (str, bytes)):
                    for dev_id in rec_devs:
                        if dev_id:
                            found.add(str(dev_id))

    return sorted(found)


def _rewrite_value(
    value: Any,
    alias_map: Mapping[str, str],
    anonymize_developers: bool,
    redact_notes: bool,
) -> Any:
    """Recursively anonymize developer IDs and redact 'notes' fields in report structures."""
    if isinstance(value, dict):
        is_analyzer_entry = "analyzer" in value and "metrics" in value and "status" in value
        rewritten: dict[Any, Any] = {}
        for k, v in value.items():
            new_key = alias_map.get(k, k) if (anonymize_developers and isinstance(k, str)) else k
            if (
                redact_notes
                and k == "notes"
                and not is_analyzer_entry
                and isinstance(v, str)
                and v
            ):
                rewritten[new_key] = "[REDACTED]"
            elif anonymize_developers and k == "developer_id" and isinstance(v, str):
                rewritten[new_key] = alias_map.get(v, v)
            else:
                rewritten[new_key] = _rewrite_value(v, alias_map, anonymize_developers, redact_notes)
        return rewritten

    if isinstance(value, list):
        return [_rewrite_value(item, alias_map, anonymize_developers, redact_notes) for item in value]

    if isinstance(value, tuple):
        return [_rewrite_value(item, alias_map, anonymize_developers, redact_notes) for item in value]

    if anonymize_developers and isinstance(value, str):
        updated = value
        # Replace longest IDs first to avoid partial substring collisions.
        for orig, alias in sorted(alias_map.items(), key=lambda kv: -len(kv[0])):
            if orig in updated:
                updated = updated.replace(orig, alias)
        return updated

    return value


def sanitize_report_payload(
    payload: Mapping[str, Any],
    *,
    anonymize_developers: bool = False,
    redact_notes: bool = False,
    developer_alias_map: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return a deep-copied report payload with privacy anonymization/redaction applied."""
    copied = deepcopy(dict(payload))
    if not anonymize_developers and not redact_notes:
        return copied

    alias_map = (
        dict(developer_alias_map)
        if developer_alias_map is not None
        else build_developer_alias_map(_collect_payload_developer_ids(copied))
    )

    if "analytics_results" in copied:
        copied["analytics_results"] = _rewrite_value(
            copied["analytics_results"],
            alias_map,
            anonymize_developers,
            redact_notes,
        )

    existing_privacy = copied.get("privacy")
    if not isinstance(existing_privacy, Mapping):
        copied["privacy"] = {
            "anonymized_developers": anonymize_developers,
            "redacted_notes": redact_notes,
            "anonymized_developer_count": len(alias_map) if anonymize_developers else 0,
            "note": PRIVACY_LIMITATIONS_NOTE,
        }
    return copied
