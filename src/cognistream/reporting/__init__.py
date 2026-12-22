"""Data visualization and reporting utilities."""

from cognistream.reporting.calendar_heatmap import (
    INTENSITY_LABELS,
    build_calendar_heatmap_data,
    classify_activity_intensity,
    get_calendar_day_summary,
)
from cognistream.reporting.exporter import (
    METHODOLOGY_NOTE,
    build_report_payload,
    export_report_csv,
    export_report_json,
    export_report_markdown,
    format_report_csv,
    format_report_json,
    format_report_markdown,
)
from cognistream.reporting.pdf_exporter import export_report_pdf, format_report_pdf
from cognistream.reporting.privacy import (
    PRIVACY_LIMITATIONS_NOTE,
    build_developer_alias_map,
    prepare_privacy_filtered_records,
    sanitize_report_payload,
)
from cognistream.reporting.visualizer import build_chart_spec

__all__ = [
    "INTENSITY_LABELS",
    "METHODOLOGY_NOTE",
    "PRIVACY_LIMITATIONS_NOTE",
    "build_developer_alias_map",
    "prepare_privacy_filtered_records",
    "sanitize_report_payload",
    "build_calendar_heatmap_data",
    "classify_activity_intensity",
    "get_calendar_day_summary",
    "build_report_payload",
    "export_report_json",
    "export_report_csv",
    "export_report_markdown",
    "export_report_pdf",
    "format_report_json",
    "format_report_csv",
    "format_report_markdown",
    "format_report_pdf",
    "build_chart_spec",
]
