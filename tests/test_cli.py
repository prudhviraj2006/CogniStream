"""Tests for the CogniStream CLI and main entry point."""

import json

from cognistream.main import main


def test_cli_status(capsys) -> None:
    exit_code = main(["status"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "CogniStream v0.1.0" in captured.out


def test_cli_preview(capsys) -> None:
    exit_code = main(["preview"])
    captured = capsys.readouterr()
    assert exit_code == 0
    payload = json.loads(captured.out)
    assert payload["stage"] == "initial_foundation"
    assert payload["dataset_summary"]["record_count"] == 2
    assert len(payload["analytics_results"]) == 3
