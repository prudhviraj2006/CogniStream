"""Application interfaces (CLI and interactive dashboard) for CogniStream."""

from cognistream.ui.cli import run_cli
from cognistream.ui.session_explorer import (
    SESSION_TABLE_COLUMNS,
    VALID_SESSION_SORT_FIELDS,
    build_session_explorer_rows,
    build_session_table_rows,
    get_session_detail,
)

__all__ = [
    "run_cli",
    "SESSION_TABLE_COLUMNS",
    "VALID_SESSION_SORT_FIELDS",
    "build_session_explorer_rows",
    "build_session_table_rows",
    "get_session_detail",
]
