"""Look of page 3 (Resort Finder) only: blue sliders, verdict box, live snow and sticky resort name.
Colours and fonts of the whole app are in .streamlit/config.toml and src/style.py; the blue tones here
are the same (from Dimi's snow map)."""

import random

import requests
import streamlit as st

# blue tones (deep, sky and light blue as in Dimi's snow scale in src/map.py)
DEEP = "#0B3D6B"      # titles, slider handle, CS bar, selected resort
SKY = "#2B86C5"       # lines, benefit bar, "worth the trip"
LIGHT = "#9CCBEC"     # cost bars
ICE = "#F0F6FB"       # sidebar background (lighter)
GREY = "#B5C3CF"      # "not worth it"
TEXT = "#16324F"      # chart labels
RULE = "#7A93AB"      # dashed "your ski day" lines
ICE_AREA = "#E3F0FA"  # light-blue area below lines (day-pass price)

CSS = f"""
<style>
/* sliders in blue: the filled part of the track is drawn in the theme colour (dark blue); a sky-blue layer in
   "screen" mode makes it a brighter blue and the grey rest of the track light blue */
[data-testid="stSlider"] div:has(> [data-testid="stSliderTickBar"]) > div:first-child::after {{
    content: ""; position: absolute; inset: 0; background: {SKY}; mix-blend-mode: screen; border-radius: inherit;
}}
[data-testid="stSlider"] div:has(> [data-testid="stSliderThumbValue"]) {{ background-color: {DEEP} !important; }}
[data-testid="stSliderThumbValue"] {{ color: {DEEP} !important; font-weight: 600 !important; }}

/* selected resort's name sticks at the top while scrolling (wrapper div, see 3_Resort_Finder.py) */
[data-testid="stLayoutWrapper"]:has(> .st-key-selected_resort),
[data-testid="stVerticalBlockBorderWrapper"]:has(> .st-key-selected_resort) {{
    position: sticky; top: 0; z-index: 999991;   /* in front of Streamlit's header (z-index 999990): no gap, whether the sidebar is open or not */
}}
.st-key-selected_resort {{ background: #ffffff; padding: .8rem 0 .3rem 0; border-bottom: 1px solid {ICE}; }}

/* resort search box in "Resort details": text as big as the station and resort names on the other pages */
/* (Streamlit 1.6x draws the selectbox as a text input, so size and font go on the input; heading font,
   since the selected resort works as the heading of the details below) */
.st-key-resort_search [data-testid="stSelectbox"] :is(input, [role="combobox"]) {{
    font-family: 'Instrument Serif', Georgia, serif !important; letter-spacing: -0.015em;
    font-size: 1.75rem !important; line-height: 1.3 !important; height: auto !important; color: {DEEP} !important; }}
/* and it stays at the top while scrolling through the resort details (same trick as the ranking) */
[data-testid="stLayoutWrapper"]:has(> .st-key-resort_search),
[data-testid="stVerticalBlockBorderWrapper"]:has(> .st-key-resort_search) {{ position: sticky; top: 0; z-index: 999991; }}
.st-key-resort_search {{ background: #ffffff; padding: .6rem 0 .6rem 0; border-bottom: 1px solid {ICE}; }}

/* less space above the title */
[data-testid="stMainBlockContainer"] {{ padding-top: 2.5rem !important; }}

/* altitude next to the selected resort's name */
.alt-tag {{ font-family: 'Mulish', sans-serif; font-size: 1rem; color: {RULE}; margin-left: .6rem; letter-spacing: -0.015em; }}

/* verdict box: brighter blue = worth the trip, warm red = not worth it */
.verdict {{ font-family: 'Mulish', sans-serif; letter-spacing: -0.015em; font-size: .95rem; font-weight: 400;
           padding: .7rem 1.1rem; border-radius: .6rem; margin: .2rem 0 .6rem 0; }}
.verdict.worth {{ background: #E6F2FC; color: #0A5A9C; }}
.verdict.not {{ background: #FCEAE5; color: #A5361F; }}

/* "snowing now" badge and falling snow (only when it snows at the selected resort) */
.snow-badge {{ display: inline-flex; align-items: center; gap: .4rem; font-family: 'Mulish', sans-serif; font-size: .9rem;
              font-weight: 600; color: {DEEP}; background: #E3F0FA; padding: .25rem .8rem; border-radius: 999px; }}
.snowfall {{ position: fixed; inset: 0; pointer-events: none; z-index: 999; overflow: hidden; }}
.snowfall i {{ position: absolute; top: -12px; border-radius: 50%; background: {LIGHT}; opacity: .75; animation: p3snow linear infinite; }}
@keyframes p3snow {{ 0% {{ transform: translate(0, 0); }} 50% {{ transform: translate(18px, 50vh); }} 100% {{ transform: translate(-8px, 105vh); }} }}
@media (prefers-reduced-motion: reduce) {{ .snowfall {{ display: none; }} }}
</style>
"""


def apply_style():
    """Puts the page-3 look on the page. Call once, right after setup_page()."""
    st.markdown(CSS, unsafe_allow_html=True)


SNOW_CODES = {71, 73, 75, 77, 85, 86}   # WMO weather codes for snowfall and snow showers


@st.cache_data(ttl=900, show_spinner=False)
def snowing_now(lat, lon, elevation):
    """True if it is snowing now at this point (Open-Meteo current weather: snowfall in the last hour
    or a snow weather code). Any error (no network, API down) → False, so the page still works."""
    try:
        r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
            "latitude": lat, "longitude": lon, "elevation": elevation, "current": "snowfall,weather_code"})
        r.raise_for_status()
        cur = r.json().get("current", {})
        return (cur.get("snowfall") or 0) > 0 or cur.get("weather_code") in SNOW_CODES
    except (requests.RequestException, ValueError):
        return False


def snowfall_html(resort):
    """Badge "Snowing now at …" plus falling snowflakes over the page."""
    random.seed(1)
    flakes = "".join(
        f'<i style="left:{random.uniform(0, 100):.1f}%;width:{s}px;height:{s}px;'
        f'animation-duration:{random.uniform(9, 18):.1f}s;animation-delay:-{random.uniform(0, 18):.1f}s"></i>'
        for s in (random.choice([4, 5, 6, 7]) for _ in range(40)))
    return (f'<div class="snowfall" aria-hidden="true">{flakes}</div>'
            f'<span class="snow-badge">&#10052; Snowing now at {resort}</span>')


def verdict_html(cs):
    """Brighter blue box if the trip is worth it (CS ≥ 0), warm red if not."""
    if cs >= 0:
        return f'<div class="verdict worth">Worth the trip: you gain CHF {cs:.0f} compared with staying home.</div>'
    return f'<div class="verdict not">Not worth it: the trip costs you CHF {-cs:.0f} more than it is worth to you.</div>'
