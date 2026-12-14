# CogniStream

**Developer Flow-State & Cognitive Load Analytics**

> **Project Status:** Day 1 — Initial project foundation and modular scaffolding. Core analytics, cognitive modeling, and full visualizations described below are planned capabilities and are not yet fully implemented.

---

## Objective

CogniStream is designed to help developers and engineering teams understand work patterns, uninterrupted deep-work sessions, context-switching overhead, and longitudinal productivity trends through structured developer activity analytics and reporting.

---

## Planned Capabilities

1. **Developer Activity Data Management** — Structured ingestion, validation, normalization, and storage of developer activity and session logs.
2. **Flow-State Analytics** — Identification and scoring of sustained, low-interruption deep-work intervals.
3. **Cognitive Load Analysis** — Measurement of task switching, interruptions, and workload fragmentation signals.
4. **Productivity Trend Analysis** — Longitudinal aggregation of activity distributions and focus trends over time.
5. **Data Visualization & Reporting** — Interactive dashboards and structured report exports (JSON / CSV / Markdown).

### Current Foundation (Day 1)

- Clean `src/`-layout Python package (`cognistream`) with separated `data`, `analytics`, `reporting`, and `ui` layers.
- Configuration loader (`config/default_settings.json` + environment overrides).
- Activity data schema (`ActivityRecord`), JSON/CSV loader, and chronological deduplication preprocessor.
- Abstract `BaseAnalyzer` interface with baseline placeholder scaffolds (`FlowStateAnalyzer`, `CognitiveLoadAnalyzer`, `ProductivityAnalyzer`).
- Basic CLI entry point (`status` and `preview` commands) and Streamlit dashboard skeleton (`src/cognistream/ui/dashboard.py`).
- Unit test suite covering configuration, data pipeline, baseline analyzer interfaces, reporting, and CLI execution.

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
│       │   ├── flow_state.py
│       │   └── productivity.py
│       ├── data/
│       │   ├── __init__.py
│       │   ├── loader.py
│       │   ├── models.py
│       │   └── preprocessor.py
│       ├── reporting/
│       │   ├── __init__.py
│       │   ├── exporter.py
│       │   └── visualizer.py
│       └── ui/
│           ├── __init__.py
│           ├── cli.py
│           └── dashboard.py
└── tests/
    ├── __init__.py
    ├── test_analytics_foundation.py
    ├── test_cli.py
    ├── test_config.py
    └── test_data_pipeline.py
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

Run the foundation pipeline preview against the synthetic sample dataset:

```powershell
python -m cognistream preview
```

Optional Streamlit dashboard skeleton (requires `requirements.txt`):

```powershell
streamlit run src/cognistream/ui/dashboard.py
```

### 4. Run tests

```powershell
pytest
```
