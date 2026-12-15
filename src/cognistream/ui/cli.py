"""Command-line interface for CogniStream initial foundation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from cognistream.analytics import (
    CognitiveLoadAnalyzer,
    FlowStateAnalyzer,
    ProductivityAnalyzer,
)
from cognistream.config import AppConfig, load_config
from cognistream.data import load_activity_records, normalize_activity_records, summarize_records
from cognistream.reporting import build_report_payload


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="cognistream",
        description="CogniStream — Developer Flow-State & Cognitive Load Analytics (Foundation)",
    )
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("status", help="Display configuration and foundation status.")

    preview_parser = subparsers.add_parser(
        "preview",
        help="Run the foundation pipeline against sample or specified activity data.",
    )
    preview_parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Optional path to an activity JSON or CSV file (defaults to sample dataset).",
    )
    return parser


def run_pipeline_preview(config: AppConfig, input_path: Path | None = None) -> dict[str, object]:
    """Execute the end-to-end foundation pipeline on an activity dataset."""
    source = input_path or config.sample_data_file
    raw_records = load_activity_records(source)
    records = normalize_activity_records(raw_records)
    summary = summarize_records(records)

    analyzers = [
        FlowStateAnalyzer(min_flow_session_minutes=config.analytics.min_flow_session_minutes),
        CognitiveLoadAnalyzer(
            context_switch_threshold_per_hour=config.analytics.context_switch_threshold_per_hour
        ),
        ProductivityAnalyzer(),
    ]
    results = [analyzer.analyze(records) for analyzer in analyzers]
    return build_report_payload(summary=summary, results=results)


def format_status_banner(config: AppConfig) -> str:
    """Return a concise human-readable application status summary."""
    return (
        f"{config.app_name} v{config.version} [{config.environment}]\n"
        f"Data directory: {config.data_dir}\n"
        f"Sample dataset: {config.sample_data_file}\n"
        "Status: Flow-state and cognitive-load rule-based analytics active "
        "(productivity trends and full dashboard remain in progress)."
    )


def run_cli(argv: Sequence[str] | None = None, config: AppConfig | None = None) -> int:
    """Parse CLI arguments and execute the requested command."""
    active_config = config or load_config()
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "preview":
        payload = run_pipeline_preview(active_config, input_path=args.input)
        print(json.dumps(payload, indent=2))
        return 0

    print(format_status_banner(active_config))
    return 0
