"""Basic Streamlit dashboard interface skeleton for CogniStream."""

from __future__ import annotations

from cognistream.config import load_config
from cognistream.ui.cli import run_pipeline_preview


def render_dashboard() -> None:
    """Render the initial CogniStream dashboard skeleton in Streamlit."""
    try:
        import streamlit as st
    except ImportError as exc:
        raise RuntimeError(
            "Streamlit is not installed. Install optional analytics dependencies "
            "(`pip install -r requirements.txt`) to launch the web dashboard."
        ) from exc

    config = load_config()
    st.set_page_config(page_title=f"{config.app_name} — Foundation", layout="wide")
    st.title(f"{config.app_name} (v{config.version})")
    st.caption("Developer Flow-State & Cognitive Load Analytics — Initial Project Foundation")

    st.info(
        "This Streamlit view is a lightweight skeleton displaying JSON pipeline output. "
        "Rule-based flow-state and cognitive-load analytics are active; interactive charts "
        "and productivity trend views are not yet implemented."
    )

    if config.sample_data_file.exists():
        preview = run_pipeline_preview(config)
        st.subheader("Sample Pipeline Output")
        st.json(preview)
    else:
        st.warning(f"Sample dataset not found at {config.sample_data_file}")


if __name__ == "__main__":
    render_dashboard()
