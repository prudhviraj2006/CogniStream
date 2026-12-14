"""Report assembly and export helpers (initial foundation)."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from cognistream.analytics.base import AnalyticsResult
from cognistream.data.models import DatasetSummary


def build_report_payload(
    summary: DatasetSummary,
    results: Sequence[AnalyticsResult],
) -> dict[str, object]:
    """Combine dataset summary and analyzer outputs into a structured report payload."""
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stage": "initial_foundation",
        "dataset_summary": asdict(summary),
        "analytics_results": [asdict(result) for result in results],
    }


def export_report_json(payload: dict[str, object], target_path: Path) -> Path:
    """Write a report payload to disk as formatted JSON."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target_path
