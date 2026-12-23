"""Pure-Python PDF 1.4 analytics report generator for CogniStream."""

from __future__ import annotations

from pathlib import Path
import textwrap
from typing import Any, Mapping, Sequence

from cognistream.reporting.exporter import METHODOLOGY_NOTE
from cognistream.reporting.privacy import PRIVACY_LIMITATIONS_NOTE, sanitize_report_payload

_PAGE_WIDTH = 612.0
_PAGE_HEIGHT = 792.0
_MARGIN_X = 48.0
_TOP_Y = 740.0
_BOTTOM_Y = 56.0
_CONTENT_WIDTH = _PAGE_WIDTH - (2 * _MARGIN_X)


def _pdf_safe_text(value: Any) -> str:
    """Normalize arbitrary text to printable Latin-1 and escape PDF literal delimiters."""
    if value is None:
        return "N/A"
    text = str(value)
    # Replace common Unicode punctuation with clean ASCII equivalents before Latin-1 encoding.
    replacements = {
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u2192": "->",
        "\r\n": " ",
        "\n": " ",
        "\r": " ",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    encoded = text.encode("latin-1", errors="replace").decode("latin-1")
    return encoded.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _find_analyzer(payload: Mapping[str, Any], name: str) -> Mapping[str, Any] | None:
    """Locate an analyzer entry in payload['analytics_results'] by name."""
    results = payload.get("analytics_results")
    if not isinstance(results, Sequence) or isinstance(results, (str, bytes)):
        return None
    for entry in results:
        if isinstance(entry, Mapping) and entry.get("analyzer") == name:
            return entry
    return None


class _PdfCanvas:
    """Lightweight multi-page PDF 1.4 layout builder with vector text, tables, and charts."""

    def __init__(self) -> None:
        self.pages: list[list[str]] = [[]]
        self.y: float = _TOP_Y

    def _cmds(self) -> list[str]:
        return self.pages[-1]

    def new_page(self) -> None:
        """Start a fresh page and reset vertical cursor."""
        self.pages.append([])
        self.y = _TOP_Y

    def ensure_space(self, needed_height: float) -> None:
        """Advance to a new page if remaining vertical space is below needed_height."""
        if self.y - needed_height < _BOTTOM_Y:
            self.new_page()

    def draw_text(
        self,
        text: str,
        x: float,
        y: float,
        *,
        size: float = 10.0,
        bold: bool = False,
        color: tuple[float, float, float] = (0.12, 0.14, 0.18),
    ) -> None:
        """Draw a single line of text at (x, y)."""
        font = "/F2" if bold else "/F1"
        r, g, b = color
        safe = _pdf_safe_text(text)
        self._cmds().append(
            f"BT {r:.3f} {g:.3f} {b:.3f} rg {font} {size:.1f} Tf 1 0 0 1 {x:.2f} {y:.2f} Tm ({safe}) Tj ET"
        )

    def draw_rect(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        fill_color: tuple[float, float, float] | None = None,
        stroke_color: tuple[float, float, float] | None = None,
        line_width: float = 0.6,
    ) -> None:
        """Draw a filled and/or stroked rectangle."""
        ops: list[str] = ["q"]
        if fill_color is not None:
            ops.append(f"{fill_color[0]:.3f} {fill_color[1]:.3f} {fill_color[2]:.3f} rg")
        if stroke_color is not None:
            ops.append(
                f"{line_width:.2f} w {stroke_color[0]:.3f} {stroke_color[1]:.3f} {stroke_color[2]:.3f} RG"
            )
        ops.append(f"{x:.2f} {y:.2f} {width:.2f} {height:.2f} re")
        if fill_color is not None and stroke_color is not None:
            ops.append("B")
        elif fill_color is not None:
            ops.append("f")
        else:
            ops.append("S")
        ops.append("Q")
        self._cmds().append(" ".join(ops))

    def add_title_banner(self, title: str, subtitle: str) -> None:
        """Render a clean header banner at the top of the report."""
        self.ensure_space(64.0)
        banner_h = 54.0
        self.draw_rect(
            _MARGIN_X,
            self.y - banner_h,
            _CONTENT_WIDTH,
            banner_h,
            fill_color=(0.11, 0.25, 0.42),
        )
        self.draw_text(
            title,
            _MARGIN_X + 14.0,
            self.y - 22.0,
            size=16.0,
            bold=True,
            color=(1.0, 1.0, 1.0),
        )
        self.draw_text(
            subtitle,
            _MARGIN_X + 14.0,
            self.y - 40.0,
            size=9.5,
            bold=False,
            color=(0.86, 0.92, 0.98),
        )
        self.y -= banner_h + 16.0

    def add_section_heading(self, heading: str) -> None:
        """Render a section heading with an accent underline."""
        self.ensure_space(34.0)
        self.draw_text(
            heading,
            _MARGIN_X,
            self.y,
            size=12.5,
            bold=True,
            color=(0.11, 0.25, 0.42),
        )
        self.draw_rect(
            _MARGIN_X,
            self.y - 5.0,
            _CONTENT_WIDTH,
            1.2,
            fill_color=(0.76, 0.83, 0.91),
        )
        self.y -= 20.0

    def add_paragraph(
        self,
        text: str,
        *,
        size: float = 9.5,
        bold: bool = False,
        indent: float = 0.0,
        color: tuple[float, float, float] = (0.18, 0.20, 0.24),
    ) -> None:
        """Wrap and render a paragraph cleanly across lines and pages."""
        usable_width = _CONTENT_WIDTH - indent
        approx_chars = max(24, int(usable_width / (size * 0.50)))
        lines = textwrap.wrap(str(text), width=approx_chars) or [""]
        line_h = size + 4.0
        for line in lines:
            self.ensure_space(line_h + 2.0)
            self.draw_text(
                line,
                _MARGIN_X + indent,
                self.y,
                size=size,
                bold=bold,
                color=color,
            )
            self.y -= line_h
        self.y -= 3.0

    def add_kv_grid(self, items: Sequence[tuple[str, str]]) -> None:
        """Render key-value summary cards in a two-column layout."""
        col_gap = 12.0
        card_w = (_CONTENT_WIDTH - col_gap) / 2.0
        card_h = 34.0

        for idx in range(0, len(items), 2):
            self.ensure_space(card_h + 8.0)
            pair = items[idx : idx + 2]
            for col_idx, (label, value) in enumerate(pair):
                cx = _MARGIN_X + col_idx * (card_w + col_gap)
                cy = self.y - card_h
                self.draw_rect(
                    cx,
                    cy,
                    card_w,
                    card_h,
                    fill_color=(0.96, 0.97, 0.99),
                    stroke_color=(0.82, 0.86, 0.91),
                )
                self.draw_text(
                    label,
                    cx + 8.0,
                    cy + 21.0,
                    size=8.0,
                    bold=False,
                    color=(0.38, 0.43, 0.50),
                )
                self.draw_text(
                    value[:42],
                    cx + 8.0,
                    cy + 7.5,
                    size=10.0,
                    bold=True,
                    color=(0.11, 0.16, 0.24),
                )
            self.y -= card_h + 8.0

    def add_table(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[str]],
        col_widths: Sequence[float],
    ) -> None:
        """Render a bordered table with automatic page continuation."""
        row_h = 18.0

        def _draw_header() -> None:
            self.ensure_space(row_h * 2)
            hy = self.y - row_h
            self.draw_rect(
                _MARGIN_X,
                hy,
                sum(col_widths),
                row_h,
                fill_color=(0.16, 0.31, 0.49),
                stroke_color=(0.16, 0.31, 0.49),
            )
            cursor_x = _MARGIN_X
            for title, width in zip(headers, col_widths):
                max_chars = max(4, int((width - 8.0) / 4.8))
                self.draw_text(
                    str(title)[:max_chars],
                    cursor_x + 4.0,
                    hy + 5.0,
                    size=8.5,
                    bold=True,
                    color=(1.0, 1.0, 1.0),
                )
                cursor_x += width
            self.y -= row_h

        _draw_header()
        for row_idx, row in enumerate(rows):
            if self.y - row_h < _BOTTOM_Y:
                self.new_page()
                _draw_header()

            ry = self.y - row_h
            bg = (0.97, 0.98, 0.99) if row_idx % 2 == 1 else (1.0, 1.0, 1.0)
            self.draw_rect(
                _MARGIN_X,
                ry,
                sum(col_widths),
                row_h,
                fill_color=bg,
                stroke_color=(0.84, 0.87, 0.91),
            )
            cursor_x = _MARGIN_X
            for cell, width in zip(row, col_widths):
                max_chars = max(4, int((width - 8.0) / 4.5))
                text = str(cell)
                if len(text) > max_chars:
                    text = text[: max_chars - 2] + ".."
                self.draw_text(
                    text,
                    cursor_x + 4.0,
                    ry + 5.0,
                    size=8.0,
                    bold=False,
                    color=(0.14, 0.16, 0.20),
                )
                cursor_x += width
            self.y -= row_h
        self.y -= 10.0

    def add_horizontal_bar_chart(
        self,
        title: str,
        bars: Sequence[tuple[str, float, tuple[float, float, float]]],
        unit: str = "",
    ) -> None:
        """Render a vector horizontal bar chart inside the PDF."""
        if not bars:
            return
        bar_row_h = 18.0
        chart_h = 26.0 + len(bars) * bar_row_h + 10.0
        self.ensure_space(chart_h + 6.0)

        box_y = self.y - chart_h
        self.draw_rect(
            _MARGIN_X,
            box_y,
            _CONTENT_WIDTH,
            chart_h,
            fill_color=(0.98, 0.99, 1.0),
            stroke_color=(0.84, 0.88, 0.92),
        )
        self.draw_text(
            title,
            _MARGIN_X + 10.0,
            self.y - 16.0,
            size=9.5,
            bold=True,
            color=(0.14, 0.25, 0.40),
        )

        max_val = max((val for _, val, _ in bars), default=0.0)
        label_w = 125.0
        value_w = 70.0
        track_w = _CONTENT_WIDTH - label_w - value_w - 24.0
        cursor_y = self.y - 34.0

        for label, value, color in bars:
            self.draw_text(
                str(label)[:22],
                _MARGIN_X + 10.0,
                cursor_y + 3.0,
                size=8.0,
                bold=False,
            )
            bar_x = _MARGIN_X + label_w + 10.0
            self.draw_rect(
                bar_x,
                cursor_y + 1.0,
                track_w,
                10.0,
                fill_color=(0.92, 0.94, 0.96),
            )
            if max_val > 0 and value > 0:
                fill_w = max(2.0, (value / max_val) * track_w)
                self.draw_rect(
                    bar_x,
                    cursor_y + 1.0,
                    fill_w,
                    10.0,
                    fill_color=color,
                )
            val_label = f"{value:.1f}{unit}" if isinstance(value, float) else f"{value}{unit}"
            self.draw_text(
                val_label,
                bar_x + track_w + 8.0,
                cursor_y + 3.0,
                size=8.0,
                bold=True,
            )
            cursor_y -= bar_row_h

        self.y = box_y - 10.0

    def build_bytes(self) -> bytes:
        """Compile all pages into a valid PDF 1.4 byte stream with footers and xref table."""
        total_pages = len(self.pages)
        for idx, page_cmds in enumerate(self.pages, start=1):
            r, g, b = 0.45, 0.49, 0.55
            footer_left = _pdf_safe_text("CogniStream -- Rule-Based Developer Activity Analytics")
            footer_right = _pdf_safe_text(f"Page {idx} of {total_pages}")
            page_cmds.append(
                f"BT {r:.3f} {g:.3f} {b:.3f} rg /F1 8.0 Tf 1 0 0 1 {_MARGIN_X:.2f} 32.00 Tm ({footer_left}) Tj ET"
            )
            page_cmds.append(
                f"BT {r:.3f} {g:.3f} {b:.3f} rg /F1 8.0 Tf 1 0 0 1 {_PAGE_WIDTH - _MARGIN_X - 55.0:.2f} 32.00 Tm ({footer_right}) Tj ET"
            )

        objects: dict[int, bytes] = {}
        # 1: Catalog, 2: Pages, 3: Helvetica, 4: Helvetica-Bold
        objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
        objects[4] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"

        page_obj_ids: list[int] = []
        next_id = 5
        for page_cmds in self.pages:
            content_bytes = ("\n".join(page_cmds) + "\n").encode("latin-1", errors="replace")
            content_id = next_id
            page_id = next_id + 1
            next_id += 2

            objects[content_id] = (
                f"<< /Length {len(content_bytes)} >>\nstream\n".encode("ascii")
                + content_bytes
                + b"endstream"
            )
            objects[page_id] = (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {int(_PAGE_WIDTH)} {int(_PAGE_HEIGHT)}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >>"
            ).encode("ascii")
            page_obj_ids.append(page_id)

        kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
        objects[2] = f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_obj_ids)} >>".encode("ascii")
        objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"

        buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: dict[int, int] = {}
        max_id = max(objects.keys())

        for obj_id in range(1, max_id + 1):
            offsets[obj_id] = len(buf)
            buf.extend(f"{obj_id} 0 obj\n".encode("ascii"))
            buf.extend(objects[obj_id])
            buf.extend(b"\nendobj\n")

        xref_offset = len(buf)
        buf.extend(f"xref\n0 {max_id + 1}\n".encode("ascii"))
        buf.extend(b"0000000000 65535 f \n")
        for obj_id in range(1, max_id + 1):
            buf.extend(f"{offsets[obj_id]:010d} 00000 n \n".encode("ascii"))

        buf.extend(
            (
                f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\n"
                f"startxref\n{xref_offset}\n%%EOF\n"
            ).encode("ascii")
        )
        return bytes(buf)


def format_report_pdf(
    payload: Mapping[str, Any],
    *,
    anonymize_developers: bool = False,
    redact_notes: bool = False,
) -> bytes:
    """Render a CogniStream report payload into a multi-page PDF byte document."""
    effective = sanitize_report_payload(
        payload,
        anonymize_developers=anonymize_developers,
        redact_notes=redact_notes,
    )
    canvas = _PdfCanvas()

    generated_at = str(effective.get("generated_at") or "N/A")
    summary = effective.get("dataset_summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    record_count = int(summary_map.get("record_count", 0) or 0)
    total_duration = float(summary_map.get("total_duration_minutes", 0.0) or 0.0)
    activity_types = summary_map.get("activity_types") or []
    activity_text = ", ".join(str(a) for a in activity_types) if activity_types else "None"

    canvas.add_title_banner(
        "CogniStream Analytics Report",
        f"Generated At: {generated_at}  |  Records: {record_count}",
    )

    flow = _find_analyzer(effective, "flow_state")
    load = _find_analyzer(effective, "cognitive_load")
    prod = _find_analyzer(effective, "productivity_trends")
    dev_comp = _find_analyzer(effective, "developer_comparison")
    rhythm = _find_analyzer(effective, "work_rhythm")
    workload = _find_analyzer(effective, "workload_distribution")
    forecast = _find_analyzer(effective, "productivity_forecasting")
    insights = _find_analyzer(effective, "automated_insights")
    period_comp = _find_analyzer(effective, "period_comparison")
    quality_recs = _find_analyzer(effective, "data_quality_recommendations")

    fm = flow.get("metrics") if flow and isinstance(flow.get("metrics"), Mapping) else {}
    lm = load.get("metrics") if load and isinstance(load.get("metrics"), Mapping) else {}
    pm = prod.get("metrics") if prod and isinstance(prod.get("metrics"), Mapping) else {}

    # 1. Executive Summary
    canvas.add_section_heading("1. Executive Summary & Key Productivity Metrics")
    exec_cards = [
        ("Total Activity Records", str(record_count)),
        ("Total Working Duration", f"{total_duration:.1f} min ({total_duration / 60.0:.2f} hr)"),
        (
            "Uninterrupted Focus Sessions",
            f"{fm.get('eligible_uninterrupted_sessions', 0)} ({fm.get('uninterrupted_duration_minutes', 0.0)} min)",
        ),
        (
            "Overall Focus Level",
            f"{fm.get('overall_focus_level', 'N/A')} ({fm.get('average_focus_score', 0.0)}/100)",
        ),
        (
            "Estimated Cognitive Load",
            f"{lm.get('estimated_load_level', 'N/A')} ({lm.get('estimated_load_score') if lm.get('estimated_load_score') is not None else 'N/A'})",
        ),
        (
            "Active Days & Daily Avg",
            f"{pm.get('active_days', 0)} day(s) | {pm.get('average_daily_minutes', 0.0)} min/day",
        ),
    ]
    canvas.add_kv_grid(exec_cards)
    canvas.add_paragraph(f"Recorded Activity Types: {activity_text}")

    # 2. Flow-State & Cognitive Load
    canvas.add_section_heading("2. Flow-State & Cognitive Load Summaries")
    if flow is None and load is None:
        canvas.add_paragraph("No flow-state or cognitive-load analytics available.")
    else:
        if flow is not None:
            canvas.add_paragraph(
                f"Flow-State ({flow.get('status', 'unknown')}): "
                f"{fm.get('eligible_uninterrupted_sessions', 0)} uninterrupted session(s), "
                f"ratio {float(fm.get('uninterrupted_time_ratio', 0.0) or 0.0) * 100:.0f}%, "
                f"longest {fm.get('longest_uninterrupted_minutes', 0.0)} min, "
                f"average score {fm.get('average_focus_score', 0.0)}/100."
            )
            dist = fm.get("focus_level_distribution")
            if isinstance(dist, Mapping) and any(int(v or 0) > 0 for v in dist.values()):
                flow_bars = [
                    ("Deep Flow", float(dist.get("Deep Flow", 0)), (0.11, 0.62, 0.47)),
                    ("Moderate Focus", float(dist.get("Moderate Focus", 0)), (0.17, 0.55, 0.75)),
                    ("Light Focus", float(dist.get("Light Focus", 0)), (0.99, 0.68, 0.38)),
                    ("Fragmented", float(dist.get("Fragmented", 0)), (0.84, 0.19, 0.15)),
                ]
                canvas.add_horizontal_bar_chart("Focus-Level Session Distribution", flow_bars)

        if load is not None:
            canvas.add_paragraph(
                f"Cognitive Load ({load.get('status', 'unknown')}): "
                f"switches {lm.get('context_switches_per_hour', 0.0)}/hr "
                f"(total {lm.get('total_context_switches', 0)}), "
                f"interruptions {lm.get('interruptions_per_hour', 0.0)}/hr "
                f"(total {lm.get('total_interruptions', 0)}), "
                f"fragmentation {lm.get('fragmentation_level', 'N/A')} "
                f"({lm.get('fragmentation_index', 0.0)})."
            )
            if lm.get("indicator_explanation"):
                canvas.add_paragraph(str(lm["indicator_explanation"]), indent=8.0)

    # 3. Work Rhythm & Workload Summaries
    canvas.add_section_heading("3. Work Rhythm & Workload Distribution")
    if rhythm is None and workload is None:
        canvas.add_paragraph("Work rhythm and workload distribution summaries were not included.")
    else:
        if rhythm is not None:
            rm = rhythm.get("metrics") if isinstance(rhythm.get("metrics"), Mapping) else {}
            canvas.add_paragraph(
                f"Work Rhythm ({rhythm.get('status', 'unknown')}, UTC): "
                f"Peak hour {rm.get('peak_hour_label') or 'N/A'}, "
                f"Most active weekday {rm.get('most_active_weekday') or 'N/A'}, "
                f"Active days {rm.get('active_days', 0)} (gaps: {rm.get('missing_days_count', 0)})."
            )
            weekday_mins = rm.get("minutes_by_weekday")
            if isinstance(weekday_mins, Mapping) and any(float(v or 0) > 0 for v in weekday_mins.values()):
                wd_bars = [
                    (day, float(val or 0.0), (0.20, 0.51, 0.74))
                    for day, val in weekday_mins.items()
                    if float(val or 0.0) > 0
                ]
                canvas.add_horizontal_bar_chart("Activity Minutes by Weekday (UTC)", wd_bars, unit="m")

        if workload is not None:
            wm = workload.get("metrics") if isinstance(workload.get("metrics"), Mapping) else {}
            canvas.add_paragraph(
                f"Workload Distribution ({workload.get('status', 'unknown')}): "
                f"Concentration HHI {wm.get('concentration_index', 0.0)} ({wm.get('concentration_level', 'N/A')}), "
                f"Dominant activity '{wm.get('dominant_activity_type') or 'N/A'}', "
                f"Positive sessions {wm.get('positive_duration_sessions', 0)} "
                f"(zero-duration: {wm.get('zero_duration_sessions_count', 0)})."
            )
            act_mins = wm.get("minutes_by_activity_type")
            if isinstance(act_mins, Mapping) and any(float(v or 0) > 0 for v in act_mins.values()):
                act_bars = [
                    (act, float(val or 0.0), (0.46, 0.42, 0.69))
                    for act, val in sorted(act_mins.items(), key=lambda kv: -float(kv[1] or 0))
                ]
                canvas.add_horizontal_bar_chart("Minutes by Activity Type", act_bars, unit="m")

            len_dist = wm.get("session_length_distribution")
            if isinstance(len_dist, Sequence) and not isinstance(len_dist, (str, bytes)) and len_dist:
                rows = [
                    [
                        str(item.get("category", "")),
                        str(item.get("session_count", 0)),
                        f"{float(item.get('total_minutes', 0.0)):.1f}",
                        f"{float(item.get('share_of_sessions', 0.0)) * 100:.1f}%",
                    ]
                    for item in len_dist
                    if isinstance(item, Mapping)
                ]
                if rows:
                    canvas.add_table(
                        ["Length Category", "Sessions", "Total Min", "Session Share"],
                        rows,
                        [150.0, 95.0, 120.0, 151.0],
                    )

    # 4. Period-over-Period Comparison (when available)
    if period_comp is not None:
        canvas.add_section_heading("4. Period-over-Period Comparison")
        pcm = period_comp.get("metrics") if isinstance(period_comp.get("metrics"), Mapping) else {}
        if not pcm.get("comparison_ready"):
            expl = pcm.get("explanations") if isinstance(pcm.get("explanations"), Mapping) else {}
            canvas.add_paragraph(
                str(expl.get("summary") or "Insufficient records across two date ranges for comparison.")
            )
        else:
            pa = pcm.get("period_a") if isinstance(pcm.get("period_a"), Mapping) else {}
            pb = pcm.get("period_b") if isinstance(pcm.get("period_b"), Mapping) else {}
            ra = pa.get("date_range") if isinstance(pa.get("date_range"), Mapping) else {}
            rb = pb.get("date_range") if isinstance(pb.get("date_range"), Mapping) else {}
            canvas.add_paragraph(
                f"Period A: {ra.get('start', 'N/A')} to {ra.get('end', 'N/A')}  vs.  "
                f"Period B: {rb.get('start', 'N/A')} to {rb.get('end', 'N/A')}"
            )
            comps = pcm.get("comparisons") if isinstance(pcm.get("comparisons"), Mapping) else {}
            comp_rows: list[list[str]] = []
            for key, label in (
                ("total_duration_minutes", "Total Duration (min)"),
                ("session_count", "Session Count"),
                ("average_session_duration_minutes", "Avg Session (min)"),
                ("uninterrupted_duration_minutes", "Uninterrupted Min"),
                ("average_focus_score", "Avg Focus Score"),
                ("context_switches_per_hour", "Switches / Hr"),
            ):
                d = comps.get(key)
                if not isinstance(d, Mapping):
                    continue
                pct = d.get("percentage_change")
                pct_str = f"{pct:+.1f}%" if pct is not None else "N/A (0 base)"
                comp_rows.append(
                    [
                        label,
                        str(d.get("period_a", 0)),
                        str(d.get("period_b", 0)),
                        f"{float(d.get('absolute_change', 0)):+.2f}",
                        pct_str,
                    ]
                )
            if comp_rows:
                canvas.add_table(
                    ["Metric", "Period A", "Period B", "Delta", "% Change"],
                    comp_rows,
                    [166.0, 85.0, 85.0, 85.0, 95.0],
                )

    # 5. Productivity Forecasting & Automated Insights (when available)
    if forecast is not None or insights is not None:
        canvas.add_section_heading("5. Productivity Forecasting & Automated Insights")
        if forecast is not None:
            fcm = forecast.get("metrics") if isinstance(forecast.get("metrics"), Mapping) else {}
            if not fcm.get("daily_forecast_available"):
                canvas.add_paragraph(
                    str(
                        fcm.get("daily_forecast_explanation")
                        or "Insufficient historical active days for short-term forecasting."
                    )
                )
            else:
                canvas.add_paragraph(
                    f"Short-Term Daily Forecast (Estimated, Not Guaranteed -- {fcm.get('daily_forecast_method')}): "
                    f"Trend {fcm.get('daily_trend_direction')}, trailing avg "
                    f"{fcm.get('trailing_active_day_moving_average_minutes', 0.0)} min/day."
                )
                est_days = fcm.get("estimated_daily_forecast") or []
                f_rows = [
                    [
                        str(item.get("date", "")),
                        f"{float(item.get('estimated_minutes', 0.0)):.1f}",
                        f"{float(item.get('lower_bound_minutes', 0.0)):.1f} - {float(item.get('upper_bound_minutes', 0.0)):.1f}",
                    ]
                    for item in est_days
                    if isinstance(item, Mapping)
                ]
                if f_rows:
                    canvas.add_table(
                        ["Forecast Date", "Est. Minutes", "Range (Min)"],
                        f_rows,
                        [160.0, 140.0, 216.0],
                    )

        if insights is not None:
            im = insights.get("metrics") if isinstance(insights.get("metrics"), Mapping) else {}
            ins_list = im.get("insights") or []
            if not ins_list:
                canvas.add_paragraph("No automated insights generated due to insufficient valid data.")
            else:
                canvas.add_paragraph(f"Automated Rule-Based Insights ({len(ins_list)} observation(s)):")
                for item in ins_list[:8]:
                    if not isinstance(item, Mapping):
                        continue
                    canvas.add_paragraph(
                        f"[{str(item.get('severity', 'info')).upper()}] {item.get('title', '')}: "
                        f"{item.get('observation', '')} Suggestion: {item.get('suggestion', '')}",
                        indent=8.0,
                        size=8.8,
                    )

    # Developer Comparison (when available)
    if dev_comp is not None:
        dcm = dev_comp.get("metrics") if isinstance(dev_comp.get("metrics"), Mapping) else {}
        profiles = dcm.get("developer_profiles") or []
        if isinstance(profiles, Sequence) and not isinstance(profiles, (str, bytes)) and profiles:
            canvas.add_section_heading("Developer Comparison Summary")
            d_rows = [
                [
                    str(p.get("developer_id", "")),
                    str(p.get("active_days", 0)),
                    f"{float(p.get('minutes_per_active_day', 0.0)):.1f}",
                    f"{float(p.get('average_focus_score', 0.0)):.1f}",
                    f"{float(p.get('context_switches_per_hour', 0.0)):.2f}",
                ]
                for p in profiles
                if isinstance(p, Mapping)
            ]
            if d_rows:
                canvas.add_table(
                    ["Developer", "Active Days", "Min/Day", "Focus Score", "Switches/Hr"],
                    d_rows,
                    [146.0, 85.0, 95.0, 95.0, 95.0],
                )

    # Data Quality Recommendations (when available)
    if quality_recs is not None:
        qrm = (
            quality_recs.get("metrics")
            if isinstance(quality_recs.get("metrics"), Mapping)
            else {}
        )
        canvas.add_section_heading("Data Quality Recommendations")
        canvas.add_paragraph(str(qrm.get("summary") or "No recommendations available."))
        rec_items = qrm.get("recommendations") or []
        if isinstance(rec_items, Sequence) and not isinstance(rec_items, (str, bytes)) and rec_items:
            for item in rec_items[:8]:
                if not isinstance(item, Mapping):
                    continue
                canvas.add_paragraph(
                    f"[{str(item.get('priority', 'Low')).upper()}] {item.get('title', '')} "
                    f"(affected: {item.get('affected_count', 0)}): {item.get('explanation', '')} "
                    f"Action: {item.get('recommended_action', '')}",
                    indent=8.0,
                    size=8.8,
                )

    # Methodology & Limitations
    canvas.add_section_heading("Methodology & Limitations")
    note = str(effective.get("methodology_note") or METHODOLOGY_NOTE)
    canvas.add_paragraph(note, size=9.0, color=(0.30, 0.33, 0.38))

    privacy = effective.get("privacy")
    if isinstance(privacy, Mapping):
        canvas.add_section_heading("Privacy Settings Applied")
        canvas.add_paragraph(
            f"Developer IDs Anonymized: {bool(privacy.get('anonymized_developers', False))}  |  "
            f"Session Notes Redacted: {bool(privacy.get('redacted_notes', False))}",
            size=9.0,
            bold=True,
        )
        canvas.add_paragraph(
            str(privacy.get("note") or PRIVACY_LIMITATIONS_NOTE),
            size=8.8,
            color=(0.30, 0.33, 0.38),
        )

    return canvas.build_bytes()


def export_report_pdf(
    payload: Mapping[str, Any],
    target_path: Path,
    *,
    anonymize_developers: bool = False,
    redact_notes: bool = False,
) -> Path:
    """Write a generated PDF report payload to disk."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(
        format_report_pdf(
            payload,
            anonymize_developers=anonymize_developers,
            redact_notes=redact_notes,
        )
    )
    return target_path
