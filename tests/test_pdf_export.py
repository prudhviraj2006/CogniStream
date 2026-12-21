"""Tests for pure-Python PDF report generation and file exports."""

from datetime import datetime, timedelta, timezone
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
from cognistream.data import ActivityRecord, DatasetSummary, summarize_records
from cognistream.reporting import (
    build_report_payload,
    export_report_pdf,
    format_report_pdf,
)


def _multi_day_records() -> list[ActivityRecord]:
    base = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
    return [
        ActivityRecord(
            session_id="p1",
            developer_id="alice",
            timestamp=base,
            duration_minutes=60.0,
            activity_type="deep_coding",
            context_switches=1,
            interruption_count=0,
        ),
        ActivityRecord(
            session_id="p2",
            developer_id="alice",
            timestamp=base + timedelta(days=1),
            duration_minutes=75.0,
            activity_type="code_review",
            context_switches=2,
            interruption_count=1,
        ),
        ActivityRecord(
            session_id="p3",
            developer_id="bob",
            timestamp=base + timedelta(days=2),
            duration_minutes=90.0,
            activity_type="deep_coding",
            context_switches=0,
            interruption_count=0,
        ),
        ActivityRecord(
            session_id="p4",
            developer_id="bob",
            timestamp=base + timedelta(days=7),
            duration_minutes=120.0,
            activity_type="debugging",
            context_switches=3,
            interruption_count=1,
        ),
    ]


def test_pdf_export_contains_all_analytics_sections_charts_and_valid_structure(
    tmp_path: Path,
) -> None:
    records = _multi_day_records()
    results = [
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
    payload = build_report_payload(summarize_records(records), results)

    pdf_bytes = format_report_pdf(payload)
    out_file = export_report_pdf(payload, tmp_path / "reports" / "cognistream_report.pdf")

    assert out_file.exists()
    assert out_file.read_bytes() == pdf_bytes
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert pdf_bytes.rstrip().endswith(b"%%EOF")
    assert b"xref" in pdf_bytes
    assert b"/Type /Catalog" in pdf_bytes

    decoded = pdf_bytes.decode("latin-1", errors="ignore")
    assert "CogniStream Analytics Report" in decoded
    assert "1. Executive Summary & Key Productivity Metrics" in decoded
    assert "2. Flow-State & Cognitive Load Summaries" in decoded
    assert "3. Work Rhythm & Workload Distribution" in decoded
    assert "4. Period-over-Period Comparison" in decoded
    assert "5. Productivity Forecasting & Automated Insights" in decoded
    assert "Methodology & Limitations" in decoded
    # Vector bar chart titles & tables
    assert "Focus-Level Session Distribution" in decoded
    assert "Minutes by Activity Type" in decoded
    assert "Total Duration \\(min\\)" in decoded or "Total Duration (min)" in decoded
    assert "Short-Term Daily Forecast" in decoded


def test_pdf_export_handles_empty_missing_and_unicode_payloads_safely(tmp_path: Path) -> None:
    empty_summary = DatasetSummary(record_count=0, total_duration_minutes=0.0, activity_types=())
    empty_results = [
        FlowStateAnalyzer().analyze([]),
        CognitiveLoadAnalyzer().analyze([]),
        ProductivityAnalyzer().analyze([]),
        WorkRhythmAnalyzer().analyze([]),
        WorkloadDistributionAnalyzer().analyze([]),
        ProductivityForecastAnalyzer().analyze([]),
        ProductivityInsightsAnalyzer().analyze([]),
        PeriodComparisonAnalyzer().analyze([]),
    ]
    empty_payload = build_report_payload(empty_summary, empty_results)
    empty_pdf = format_report_pdf(empty_payload)
    assert empty_pdf.startswith(b"%PDF-1.4")
    assert empty_pdf.rstrip().endswith(b"%%EOF")
    assert b"Insufficient" in empty_pdf

    # Sparse/incomplete payload with None and Unicode punctuation
    sparse_payload = {
        "generated_at": None,
        "dataset_summary": None,
        "analytics_results": [],
        "methodology_note": "Rule-based \u2014 estimates \u2192 non-medical \u2022 test (parens).",
    }
    sparse_path = export_report_pdf(sparse_payload, tmp_path / "sparse.pdf")
    sparse_bytes = sparse_path.read_bytes()
    assert sparse_bytes.startswith(b"%PDF-1.4")
    assert sparse_bytes.rstrip().endswith(b"%%EOF")
    assert b"No flow-state or cognitive-load analytics available." in sparse_bytes
