"""Main application entry point for CogniStream."""

from __future__ import annotations

import logging
import sys
from typing import Sequence

from cognistream.config import load_config
from cognistream.ui.cli import run_cli


def configure_logging(level: str) -> None:
    """Initialize standard application logging."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Application entry point."""
    config = load_config()
    configure_logging(config.log_level)
    return run_cli(argv=argv, config=config)


if __name__ == "__main__":
    sys.exit(main())
