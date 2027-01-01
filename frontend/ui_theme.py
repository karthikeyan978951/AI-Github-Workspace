"""Load the animated PrivateDocs theme in Streamlit."""
from pathlib import Path

import streamlit as st


def load_private_docs_css() -> None:
    """Load the animated stylesheet relative to the frontend package."""
    css_path = Path(__file__).resolve().parent / "assets" / "private_docs_animated.css"
    if not css_path.exists():
        st.warning(f"Animated PrivateDocs stylesheet not found: {css_path}")
        return
    st.html(css_path)
