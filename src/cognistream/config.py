"""Configuration loading and path resolution for CogniStream."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "default_settings.json"


@dataclass(frozen=True)
class AnalyticsSettings:
    """Thresholds and parameters for planned analytics modules."""

    min_flow_session_minutes: int = 25
    context_switch_threshold_per_hour: int = 6


@dataclass(frozen=True)
class ReportingSettings:
    """Configuration for report generation and exports."""

    default_format: str = "json"


@dataclass(frozen=True)
class AppConfig:
    """Top-level application configuration."""

    app_name: str = "CogniStream"
    version: str = "0.1.0"
    environment: str = "development"
    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data")
    raw_data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "raw")
    processed_data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "processed")
    sample_data_file: Path = field(
        default_factory=lambda: PROJECT_ROOT / "data" / "sample" / "sample_activity.json"
    )
    log_level: str = "INFO"
    analytics: AnalyticsSettings = field(default_factory=AnalyticsSettings)
    reporting: ReportingSettings = field(default_factory=ReportingSettings)


def _resolve_path(raw_path: str | Path, base_dir: Path) -> Path:
    """Resolve a relative path against base_dir, leaving absolute paths intact."""
    candidate = Path(raw_path)
    return candidate if candidate.is_absolute() else (base_dir / candidate).resolve()


def load_config(config_path: Path | None = None) -> AppConfig:
    """Load application configuration from JSON defaults and environment overrides."""
    target = config_path or DEFAULT_CONFIG_PATH
    payload: dict[str, Any] = {}
    if target.exists():
        payload = json.loads(target.read_text(encoding="utf-8"))

    analytics_raw = payload.get("analytics", {})
    reporting_raw = payload.get("reporting", {})

    env_name = os.getenv("COGNISTREAM_ENV", payload.get("environment", "development"))
    data_dir_raw = os.getenv("COGNISTREAM_DATA_DIR", payload.get("data_dir", "data"))
    log_level = os.getenv("COGNISTREAM_LOG_LEVEL", "INFO")

    return AppConfig(
        app_name=payload.get("app_name", "CogniStream"),
        version=payload.get("version", "0.1.0"),
        environment=env_name,
        data_dir=_resolve_path(data_dir_raw, PROJECT_ROOT),
        raw_data_dir=_resolve_path(payload.get("raw_data_dir", "data/raw"), PROJECT_ROOT),
        processed_data_dir=_resolve_path(
            payload.get("processed_data_dir", "data/processed"), PROJECT_ROOT
        ),
        sample_data_file=_resolve_path(
            payload.get("sample_data_file", "data/sample/sample_activity.json"),
            PROJECT_ROOT,
        ),
        log_level=log_level,
        analytics=AnalyticsSettings(
            min_flow_session_minutes=int(analytics_raw.get("min_flow_session_minutes", 25)),
            context_switch_threshold_per_hour=int(
                analytics_raw.get("context_switch_threshold_per_hour", 6)
            ),
        ),
        reporting=ReportingSettings(
            default_format=str(reporting_raw.get("default_format", "json")),
        ),
    )
