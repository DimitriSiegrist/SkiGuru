"""Shared look for all SkiGuru pages."""

from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).resolve().parent.parent / "assets"
ICON = ASSETS / "icon.png"

STYLE = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&display=swap');

h1, h2, h3, h4, h5, h6 {
    font-family: 'Instrument Serif', Georgia, serif !important;
    font-weight: 400 !important;
    letter-spacing: -0.015em;
    color: #0B3D6B !important;   /* titles dark blue on all pages */
}

/* captions a little larger than Streamlit's default (0.875rem) */
[data-testid="stCaptionContainer"] { font-size: .94rem !important; }

/* text font (Mulish, set in .streamlit/config.toml) slightly tighter */
p, li, label, input, textarea, button, [data-testid="stCaptionContainer"], [data-testid="stMetricValue"] {
    letter-spacing: -0.015em;
}

h1 { font-size: 3.4rem !important; line-height: 1.05 !important; }

#MainMenu, footer { visibility: hidden; }

.st-key-group_touring, .st-key-group_piste {
    border: 1px solid #0B3D6B !important;
    border-radius: 0 !important;
}

a, a:visited, a:hover { color: #0B3D6B !important; }

hr { border-color: #E3EEF7 !important; }

.eyebrow {
    letter-spacing: .2em;
    text-transform: uppercase;
    font-size: .72rem;
    color: #5B7189;
    margin: 0 0 .4rem 0;
}
</style>
"""


def setup_page(title):
    """Sets page title, icon and style. Must be called first."""
    st.set_page_config(
        page_title=title,
        page_icon=str(ICON),
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(STYLE, unsafe_allow_html=True)