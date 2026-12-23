# CogniStream

**Developer Flow-State & Cognitive Load Analytics**

> **Project Status:** Actionable Data Quality Recommendations Active (Commit 21) — All analytics modules, daily calendar heatmap, interactive session explorer, actionable data-quality recommendations, and privacy-configurable JSON, CSV, Markdown, and PDF report exports are implemented and tested.

---

## Objective

CogniStream is designed to help developers and engineering teams understand work patterns, uninterrupted deep-work sessions, context-switching overhead, and longitudinal productivity trends through structured developer activity analytics and reporting.

---

## Capabilities & Implementation Status

### Implemented Core Analytics (Rule-Based)

1. **Developer Activity Data Management** (`cognistream.data`) — Strict and diagnostic (`IngestionValidationReport`) JSON/CSV ingestion with UTF-8 BOM handling, whitespace trimming, empty CSV row skipping, clear row-level errors, duplicate `session_id` detection (`keep_last`, `keep_first`, `error`), mixed naive/aware timestamp normalization, and record partitioning.
2. **Flow-State Analytics** (`cognistream.analytics.flow_state.FlowStateAnalyzer`)
   - Identifies uninterrupted work sessions (`interruption_count == 0` and `duration_minutes >= min_flow_session_minutes`).
   - Computes duration totals, uninterrupted time ratio, average session duration, longest uninterrupted session, and interruption/switch rates per hour.
   - Scores each session on a transparent 0–100 rule-based scale (duration component + continuity component penalized by interruptions and context switches), categorizes into `Deep Flow`, `Moderate Focus`, `Light Focus`, or `Fragmented`, and attaches a human-readable explanation per session.
3. **Cognitive Load Analysis** (`cognistream.analytics.cognitive_load.CognitiveLoadAnalyzer`)
   - Computes context-switching frequency (`context_switches_per_hour`), activity-type transition rate, interruption patterns (total, hourly rate, interrupted session ratio, breakdown by activity type, and peak interruption session).
   - Measures workload fragmentation via short-session ratio, switching/interruption pressure, and a bounded `fragmentation_index` (`0.0–1.0`, `Low` / `Moderate` / `High`).
   - Detects individual high-switching sessions and hourly UTC windows (`high_switching_periods`) meeting or exceeding `context_switch_threshold_per_hour`.
   - Outputs an estimated `0–100` cognitive-load indicator (`Low` / `Moderate` / `High` / `Insufficient Data`) with plain-language explanations and explicit `low_sample_confidence` / `is_estimated_indicator` flags.
4. **Productivity Trend Analysis** (`cognistream.analytics.productivity.ProductivityAnalyzer`)
   - Aggregates total working duration (`total_minutes`, `total_hours`), daily productivity summaries (`daily_summaries`), and activity-type durations grouped by date (`minutes_by_date_and_type`).
   - Computes average daily activity duration across active days, identifies `most_active_day`, detects missing calendar days (`missing_dates`, `missing_days_count`), and summarizes descriptive duration direction (`increasing`, `decreasing`, `stable`, or `insufficient_data`).
   - Isolates multi-developer datasets via independent `developer_summaries` without mixing individual developer records.
5. **Activity Data Quality Profiling** (`cognistream.analytics.data_quality.DataQualityProfiler`)
   - Detects overlapping intervals within the same developer's timeline, zero-duration sessions, unusually long sessions, high context-switch or interruption counts, and invalid/incomplete records.
   - Emits structured informational warnings without silently modifying or deleting original records.
6. **Actionable Data Quality Recommendations** (`cognistream.analytics.quality_recommendations.DataQualityRecommendationAnalyzer`)
   - Consumes `DataQualityProfiler` warnings (plus developer attribution checks) in a separate read-only recommendation module without altering detection logic or mutating source records.
   - Generates prioritized (`High`, `Medium`, `Low`) explanations and concrete review actions for overlapping sessions, zero-duration or unusually long sessions, missing/invalid fields, and elevated context-switch or interruption counts.
6. **Developer Comparison Analytics** (`cognistream.analytics.developer_comparison.DeveloperComparisonAnalyzer`)
   - Compares session counts, durations, uninterrupted work, focus scores, context-switch rates, and activity-type shares across developers using per-active-day normalization for unequal observation periods.
   - Explicitly notes that comparisons describe recorded activity patterns rather than employee quality or actual human productivity, and never exposes private session notes.
7. **Work Rhythm Analytics** (`cognistream.analytics.work_rhythm.WorkRhythmAnalyzer`)
   - Summarizes activity distributions across UTC hours (00:00–23:00), weekdays (Monday–Sunday), and UTC time periods (`Night`, `Morning`, `Afternoon`, `Evening`), including average session duration by hour, peak hours, most active weekdays, uninterrupted sessions by period, and isolated per-developer rhythms.
   - Uses consistent UTC timestamp normalization and does not infer sleep patterns, health conditions, or personal wellbeing.
8. **Workload Distribution Analytics** (`cognistream.analytics.workload_distribution.WorkloadDistributionAnalyzer`)
   - Calculates activity-type duration shares, Herfindahl concentration index (HHI), configurable session-length categories (`Short`, `Medium`, `Long`, `Extended`), daily and ISO-weekly workload summaries, and statistically high activity-duration days (`mean + 1.5 * std` with minimum baseline days).
   - Handles zero-duration sessions, small datasets, and multi-developer workloads safely without making medical or burnout claims.
9. **Productivity Forecasting Analytics** (`cognistream.analytics.forecasting.ProductivityForecastAnalyzer`)
   - Uses historical daily and weekly activity duration series to estimate short-term daily and weekly trends via transparent trailing moving-average and linear-trend methods (calendar-adjusted when missing dates create irregular activity).
   - Supports isolated per-developer forecasts where sufficient history exists, separates `historical_observation` from `estimated_forecast`, and explicitly marks estimates as uncertain and non-guaranteed.
10. **Automated Productivity Insights** (`cognistream.analytics.insights.ProductivityInsightsAnalyzer`)
   - Synthesizes deterministic, rule-based observations and actionable suggestions across flow-state, cognitive-load, productivity-trend, work-rhythm, and workload-distribution analytics (without external AI APIs or medical/burnout claims).
   - Attaches the underlying metric `evidence` dictionary to every insight and tracks `skipped_checks` and `low_sample_confidence` on sparse or empty datasets.
11. **Period-over-Period Analytics** (`cognistream.analytics.period_comparison.PeriodComparisonAnalyzer`)
   - Compares total duration, session counts, average session duration, uninterrupted work, focus scores, and context-switching rates across two user-selected (or midpoint-split) UTC date ranges, reporting absolute and percentage differences safely (including zero baselines and missing dates) at both overall and per-developer levels.

> **Methodology Note:** Flow-state scores, cognitive-load indicators, productivity duration trends, data-quality warnings, cross-developer comparisons, work-rhythm profiles, and workload-distribution indicators are transparent, rule-based descriptive metrics derived solely from `ActivityRecord` metadata (`duration_minutes`, `interruption_count`, `context_switches`, `activity_type`, `timestamp`, `developer_id`). They are **not** scientifically validated cognitive, medical, or employee-performance measurements.

9. **Interactive Analytics Dashboard** (`cognistream.ui.dashboard`)
   - Streamlit web interface with sidebar controls for selecting the sample dataset or uploading custom `.json` / `.csv` activity files (displaying explicit validation errors without silently falling back to sample data).
   - Interactive sidebar filters for UTC date range, activity types, and developers, plus configurable analyzer thresholds.
   - Eleven interactive dashboard sections (when multi-date data is present) powered by the core analytics modules and Plotly charts:
     - **Overview:** Total records, total working minutes, average session duration, uninterrupted focus sessions.
     - **Flow-State Analytics:** Uninterrupted work duration, focus scores (`0–100`), focus-level categories, Plotly distribution/score charts, and per-session explanations.
     - **Cognitive Load Analytics:** Estimated rule-based load indicators, context-switching frequency, interruption breakdowns, high-switching hourly periods, and explicit disclaimer that values are heuristic estimates rather than medical or scientifically validated measurements.
     - **Productivity Trends:** Daily duration trends, stacked activity-type breakdowns over time, active/missing day summaries, and isolated per-developer summaries.
     - **Data Quality Profiling:** Warning counts, clean-record ratio, category breakdown chart, expandable warning table, and prioritized actionable recommendations.
     - **Developer Comparison:** Per-active-day duration comparison chart, activity-type mix chart, and comparative table with unequal-period and low-volume notices.
     - **Work Rhythm Analytics:** Hourly (UTC) and weekday Plotly distribution charts, peak hours/weekdays, and uninterrupted-session period summary.
     - **Workload Distribution Analytics:** Activity-type distribution and session-length category Plotly charts, HHI concentration indicators, weekly workload table, and statistically flagged high-duration days.
     - **Period-over-Period Comparison:** Interactive Period A vs. Period B UTC date-range selectors, absolute/percentage delta metrics, and grouped Plotly duration comparison chart.
     - **Forecasting & Automated Insights:** Short-term statistical forecast table alongside evidence-backed rule-based insights.
     - **Activity Calendar Heatmap:** Plotly calendar grid (ISO weeks × weekdays) displaying daily duration intensity (`No Activity`, `Low`, `Medium`, `High`), developer scope selector, and single-date activity inspection.
     - **Session Explorer:** Filterable and sortable table of individual activity sessions (developer, activity type, UTC date range, duration, interruptions, context switches) with per-session detail inspection and Flow-State focus metrics.
     - **Report & Export:** In-memory JSON, CSV, Markdown, and PDF report downloads generated via `cognistream.reporting` for the active filtered dataset, with configurable options to anonymize developer IDs (`Developer 1`, `Developer 2`, ...) and redact private session notes.
10. **Reporting & Exports** (`cognistream.reporting`)
   - Structured report payload assembly (`build_report_payload`) plus JSON (`format_report_json`, `export_report_json`), CSV (`format_report_csv`, `export_report_csv`), Markdown (`format_report_markdown`, `export_report_markdown`), and pure-Python multi-page PDF (`format_report_pdf`, `export_report_pdf`) generation featuring executive summaries, formatted tables, vector bar charts, optional forecasting/insights/period-comparison sections, and rule-based methodology notes.
   - **Privacy-Friendly Export Options** (`cognistream.reporting.privacy`): Supports replacing `developer_id` values with consistent sequential labels (`Developer 1`, `Developer 2`, ...) and redacting non-empty session `notes` (`[REDACTED]`) across JSON, CSV, Markdown, and PDF without mutating original in-memory records. *Privacy limitation:* anonymization does not guarantee complete anonymity—timestamps, session IDs, durations, activity types, and behavioral patterns remain in exported reports.

---

## Technology Stack

- **Language:** Python 3.12 (requires Python >= 3.11)
- **Core Foundation:** Python Standard Library (`dataclasses`, `pathlib`, `json`, `csv`, `argparse`)
- **Planned Analytics & UI Stack:** `pandas`, `plotly`, `streamlit`
- **Testing & Packaging:** `pytest`, `pyproject.toml` (`setuptools`)

---

## Project Structure

```text
CogniStream/
├── .env.example
├── .gitignore
├── pyproject.toml
├── requirements.txt
├── README.md
├── config/
│   └── default_settings.json
├── data/
│   ├── raw/
│   ├── processed/
│   └── sample/
│       └── sample_activity.json
├── src/
│   └── cognistream/
│       ├── __init__.py
│       ├── __main__.py
│       ├── config.py
│       ├── main.py
│       ├── analytics/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── cognitive_load.py
│       │   ├── data_quality.py
│       │   ├── developer_comparison.py
│       │   ├── flow_state.py
│       │   ├── forecasting.py
│       │   ├── insights.py
│       │   ├── period_comparison.py
│       │   ├── productivity.py
│       │   ├── quality_recommendations.py
│       │   ├── work_rhythm.py
│       │   └── workload_distribution.py
│       ├── data/
│       │   ├── __init__.py
│       │   ├── loader.py
│       │   ├── models.py
│       │   └── preprocessor.py
│       ├── reporting/
│       │   ├── __init__.py
│       │   ├── calendar_heatmap.py
│       │   ├── exporter.py
│       │   ├── pdf_exporter.py
│       │   ├── privacy.py
│       │   └── visualizer.py
│       └── ui/
│           ├── __init__.py
│           ├── cli.py
│           ├── dashboard.py
│           └── session_explorer.py
└── tests/
    ├── __init__.py
    ├── test_analytics_foundation.py
    ├── test_calendar_heatmap.py
    ├── test_cli.py
    ├── test_cognitive_load_analytics.py
    ├── test_config.py
    ├── test_dashboard.py
    ├── test_data_pipeline.py
    ├── test_data_quality.py
    ├── test_developer_comparison.py
    ├── test_flow_state_analytics.py
    ├── test_forecasting.py
    ├── test_insights.py
    ├── test_pdf_export.py
    ├── test_period_comparison.py
    ├── test_privacy_export.py
    ├── test_productivity_analytics.py
    ├── test_quality_recommendations.py
    ├── test_reporting.py
    ├── test_session_explorer.py
    ├── test_work_rhythm.py
    └── test_workload_distribution.py
```

---

## Setup Instructions

### 1. Create and activate a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install the package and dependencies

Install the core package in editable mode (plus `pytest` for tests):

```powershell
pip install -e ".[dev]"
```

To also install planned analytics and dashboard libraries (`pandas`, `plotly`, `streamlit`):

```powershell
pip install -r requirements.txt
```

### 3. Run the application

Check application status:

```powershell
python -m cognistream status
```

Run the pipeline preview against the synthetic sample dataset:

```powershell
python -m cognistream preview
```

Launch the interactive Streamlit analytics dashboard (requires `requirements.txt`):

```powershell
streamlit run src/cognistream/ui/dashboard.py
```

Inside the dashboard sidebar, you can explore the built-in sample dataset (`data/sample/sample_activity.json`), upload your own `.json` or `.csv` activity log, adjust flow/switching thresholds, and filter by UTC date range, activity type, or developer.

### 4. Run tests

```powershell
pytest
```
