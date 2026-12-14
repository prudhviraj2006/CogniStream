"""Tests for configuration loading and path resolution."""

import json
from pathlib import Path

from cognistream.config import load_config


def test_load_default_config() -> None:
    config = load_config()
    assert config.app_name == "CogniStream"
    assert config.version == "0.1.0"
    assert config.analytics.min_flow_session_minutes == 25
    assert config.analytics.context_switch_threshold_per_hour == 6


def test_load_custom_config_file(tmp_path: Path, monkeypatch) -> None:
    custom_cfg = tmp_path / "custom.json"
    custom_cfg.write_text(
        json.dumps(
            {
                "app_name": "CogniStreamTest",
                "environment": "testing",
                "analytics": {"min_flow_session_minutes": 40},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("COGNISTREAM_LOG_LEVEL", "DEBUG")

    config = load_config(custom_cfg)
    assert config.app_name == "CogniStreamTest"
    assert config.environment == "testing"
    assert config.analytics.min_flow_session_minutes == 40
    assert config.log_level == "DEBUG"
