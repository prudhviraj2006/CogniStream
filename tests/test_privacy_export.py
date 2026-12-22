"""Tests for privacy-friendly anonymization and redaction across JSON, CSV, Markdown, and PDF."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from cognistream.analytics import (
    CognitiveLoadAnalyzer,
    DataQualityProfiler,
    DeveloperComparisonAnalyzer,
    FlowStateAnalyzer,
    PeriodComparisonAnalyzer,
    ProductivityAnalyzer,
    ProductivityForecastAnalyzer,
    ProductivityInsightsAnalyzer,
    WorkRhythmAnalyzer,
    WorkloadDistributionAnalyzer,
)
from cognistream.data import ActivityRecord, summarize_records
from cognistream.reporting import (
    PRIVACY_LIMITATIONS_NOTE,
    build_developer_alias_map,
    build_report_payload,
    export_report_csv,
    export_report_json,
    export_report_markdown,
    export_report_pdf,
    format_report_csv,
    format_report_json,
    format_report_markdown,
    format_report_pdf,
    prepare_privacy_filtered_records,
    sanitize_report_payload,
)


def _sensitive_records() -> list[ActivityRecord]:
    base = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
    return [
        ActivityRecord(
            session_id="s-1",
            developer_id="alice.smith@example.com",
            timestamp=base,
            duration_minutes=60.0,
            activity_type="deep_coding",
            context_switches=1,
            interruption_count=0,
            notes="CONFIDENTIAL_ALICE_PROJECT_X",
        ),
        ActivityRecord(
            session_id="s-2",
            developer_id="alice.smith@example.com",
            timestamp=base + timedelta(minutes=30),  # Triggers overlap warning mentioning developer_id
            duration_minutes=45.0,
            activity_type="code_review",
            context_switches=3,
            interruption_count=1,
            notes="ALICE_SECOND_SECRET",
        ),
        ActivityRecord(
            session_id="s-3",
            developer_id="bob.jones@example.com",
            timestamp=base + timedelta(days=1),
            duration_minutes=50.0,
            activity_type="debugging",
            context_switches=2,
            interruption_count=0,
            notes="CONFIDENTIAL_BOB_ISSUE_42",
        ),
    ]


def _run_all_analyzers(records: list[ActivityRecord]) -> list:
    return [
        FlowStateAnalyzer().analyze(records),
        CognitiveLoadAnalyzer().analyze(records),
        ProductivityAnalyzer().analyze(records),
        DataQualityProfiler().analyze(records),
        DeveloperComparisonAnalyzer().analyze(records),
        WorkRhythmAnalyzer().analyze(records),
        WorkloadDistributionAnalyzer().analyze(records),
        ProductivityForecastAnalyzer().analyze(records),
        ProductivityInsightsAnalyzer().analyze(records),
        PeriodComparisonAnalyzer().analyze(records),
    ]


def test_developer_alias_map_and_non_mutating_record_preparation() -> None:
    records = _sensitive_records()
    alias_map = build_developer_alias_map([r.developer_id for r in records])
    assert alias_map == {
        "alice.smith@example.com": "Developer 1",
        "bob.jones@example.com": "Developer 2",
    }

    sanitized, meta = prepare_privacy_filtered_records(
        records,
        anonymize_developers=True,
        redact_notes=True,
    )

    # Original in-memory records must remain completely unchanged
    assert records[0].developer_id == "alice.smith@example.com"
    assert records[0].notes == "CONFIDENTIAL_ALICE_PROJECT_X"
    assert records[2].developer_id == "bob.jones@example.com"
    assert records[2].notes == "CONFIDENTIAL_BOB_ISSUE_42"

    # Transformed copies have sequential aliases & redacted notes
    assert [r.developer_id for r in sanitized] == ["Developer 1", "Developer 1", "Developer 2"]
    assert all(r.notes == "[REDACTED]" for r in sanitized)
    assert meta["anonymized_developers"] is True
    assert meta["redacted_notes"] is True
    assert meta["redacted_notes_count"] == 3


def test_anonymized_and_redacted_exports_across_json_csv_markdown_and_pdf(
    tmp_path: Path,
) -> None:
    records = _sensitive_records()
    raw_results = _run_all_analyzers(records)
    raw_payload = build_report_payload(summarize_records(records), raw_results)

    # Also simulate an extra note inside a custom payload structure
    raw_payload["analytics_results"][0]["metrics"]["session_breakdown"][0]["notes"] = "EXTRA_SECRET_NOTE"

    json_text = format_report_json(raw_payload, anonymize_developers=True, redact_notes=True)
    csv_text = format_report_csv(raw_payload, anonymize_developers=True, redact_notes=True)
    md_text = format_report_markdown(raw_payload, anonymize_developers=True, redact_notes=True)
    pdf_bytes = format_report_pdf(raw_payload, anonymize_developers=True, redact_notes=True)
    pdf_text = pdf_bytes.decode("latin-1", errors="ignore")

    for exported in (json_text, csv_text, md_text, pdf_text):
        assert "alice.smith@example.com" not in exported
        assert "bob.jones@example.com" not in exported
        assert "CONFIDENTIAL_ALICE_PROJECT_X" not in exported
        assert "CONFIDENTIAL_BOB_ISSUE_42" not in exported
        assert "EXTRA_SECRET_NOTE" not in exported
        assert "Developer 1" in exported
        assert "Developer 2" in exported

    assert "do not guarantee complete anonymity" in json_text
    assert "do not guarantee complete anonymity" in csv_text
    assert "Privacy Settings Applied" in md_text
    assert "Privacy Settings Applied" in pdf_text

    # Verify summary totals & developer comparison consistency remain identical after anonymization
    parsed_raw = json.loads(format_report_json(raw_payload))
    parsed_anon = json.loads(json_text)
    assert parsed_anon["dataset_summary"] == parsed_raw["dataset_summary"]
    assert parsed_anon["analytics_results"][0]["notes"] != "[REDACTED]"

    raw_comp = next(r for r in parsed_raw["analytics_results"] if r["analyzer"] == "developer_comparison")
    anon_comp = next(r for r in parsed_anon["analytics_results"] if r["analyzer"] == "developer_comparison")
    assert anon_comp["metrics"]["developer_ids"] == ["Developer 1", "Developer 2"]
    assert (
        anon_comp["metrics"]["developer_comparisons"]["Developer 1"]["total_duration_minutes"]
        == raw_comp["metrics"]["developer_comparisons"]["alice.smith@example.com"]["total_duration_minutes"]
    )

    # Verify file export wrappers also support privacy flags
    j_path = export_report_json(raw_payload, tmp_path / "p.json", anonymize_developers=True, redact_notes=True)
    c_path = export_report_csv(raw_payload, tmp_path / "p.csv", anonymize_developers=True, redact_notes=True)
    m_path = export_report_markdown(raw_payload, tmp_path / "p.md", anonymize_developers=True, redact_notes=True)
    p_path = export_report_pdf(raw_payload, tmp_path / "p.pdf", anonymize_developers=True, redact_notes=True)
    assert all(p.exists() for p in (j_path, c_path, m_path, p_path))
    assert "alice.smith" not in m_path.read_text(encoding="utf-8")

    # Verify sanitize_report_payload leaves raw_payload untouched
    _ = sanitize_report_payload(raw_payload, anonymize_developers=True, redact_notes=True)
    assert "alice.smith@example.com" in json.dumps(raw_payload)
    assert PRIVACY_LIMITATIONS_NOTE
