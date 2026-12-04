import pandas as pd
import streamlit as st

from src.bulletin import danger_level
from src.data import (
    load_bulletin,
    load_routes,
    load_snow,
    load_stations,
    load_temperature,
    load_temperature_live,
)
from src.map import station_picker
from src.style import format_metres, setup_page

setup_page("Snow History")

# --- Data: snow and temperature of all stations, the station list, the ski routes and the avalanche bulletin ---
snow, live = load_snow()
stations = load_stations()
temp = load_temperature()
routes = load_routes()
bulletin = load_bulletin()

latest = snow["date"].max()

# --- Title, with a note if the live data could not be fetched ---
st.title("Snow History")
note = "" if live else " Live update unavailable, showing stored data."
st.caption(f"New snow and snow depth over the past weeks, to judge avalanche risk.{note}")

# --- Map style, station search and map. The column on the right shows the chosen station ---
selected, info_col = station_picker(stations, "history", optional=True)

with info_col:
    # Without a station there is nothing more to show
    if selected is None:
        st.info("Click a station on the map, or search for one above.")
        st.stop()

    # The chosen station and all its measurements
    station = stations[stations["station_code"] == selected].iloc[0]
    history = snow[snow["station_code"] == selected].sort_values("date")
    last_week = history[history["date"] > latest - pd.Timedelta(days=7)]

    # The depth shown is the station's last measured one, which can be older than the newest day in the data
    measured = history.loc[history["HS"].notna(), "date"]
    depth_day = measured.max() if not measured.empty else latest

    # Some stations publish no new snow figures at all, a sum of 0 cm would be wrong for them
    if last_week["HN_1D"].isna().all():
        new_snow = "n/a"
    else:
        new_snow = f"{last_week['HN_1D'].sum():.0f} cm"

    # --- Name, elevation and the two key figures ---
    st.subheader(station["name"])
    st.caption(f"{selected} · {format_metres(station['elevation'])} m a.s.l.")

    depth_col, new_col = st.columns(2)
    depth_col.metric(f"Snow depth · {depth_day.day} {depth_day:%b}", f"{station['HS']:.0f} cm")
    new_col.metric("New snow · last 7 days", new_snow)

    # --- Where to go: the ski tour destinations closest to the station ---
    st.markdown("###### Ski routes nearby")

    nearby = routes[routes["station_code"] == selected]
    if nearby.empty:
        st.caption("No ski route ends within 5 km of this station.")

    for route in nearby.itertuples():
        # 150 minutes become "2:30 h"
        hours, minutes = divmod(route.ascent_minutes, 60)
        ascent = f"{hours}:{minutes:02d} h, {format_metres(route.ascent_metres)} m"
        text_col, link_col = st.columns([3, 2], vertical_alignment="center")
        text_col.markdown(
            f"<div style='line-height:1.3'><b>{route.destination}</b>&nbsp;· {format_metres(route.elevation)}&nbsp;m</div>"
            "<div style='font-size:.8rem;color:#5B7189;line-height:1.4;margin:2px 0 .7rem'>"
            f"{route.difficulty}<br>Ascent {ascent}<br>{route.distance_km:.1f} km from the station</div>",
            unsafe_allow_html=True,
        )
        link_col.link_button("SAC route portal", route.url, width="stretch")

    st.caption("Source: swisstopo, SAC")

    # --- Is it safe: the danger level of the avalanche region the station lies in ---
    st.markdown("###### Avalanche danger")

    level, _ = danger_level(bulletin, station["lon"], station["lat"])

    if level is not None:
        number, label, background, text_colour = level
        st.markdown(
            f"<div style='background:{background};color:{text_colour};"
            "padding:.55rem .8rem;font-size:.95rem;font-weight:600;margin-bottom:1rem;"
            f"border:1px solid #0B3D6B'>{number} · {label}</div>",
            unsafe_allow_html=True,
        )
    else:
        st.caption(
            "No current bulletin for this location. Outside winter the bulletin "
            "is issued only after heavy snowfall."
        )

    st.link_button(
        "Open the avalanche bulletin →",
        "https://whiterisk.ch/en/conditions/bulletin",
    )

    st.caption(
        "SkiGuru shows measurements, not a danger assessment. Please use the SLF bulletin as the "
        "core of your avalanche assessment and SkiGuru to refine your planning."
    )

st.divider()

# --- Period: fixed, avalanche-relevant windows ---
PERIODS = {
    "Last 2 weeks": (
        14,
        "What has landed recently and what the wind did with it. This is the window "
        "the avalanche bulletin is mostly about.",
    ),
    "Last 4 weeks": (
        28,
        "Enough time to see whether the snow has settled and bonded, or whether fresh "
        "snow fell onto an old crust.",
    ),
    "Whole season": (
        None,
        "Weak layers that form early in the winter can still release avalanches months "
        "later, so the whole season matters, not only the past few weeks.",
    ),
}

choice = st.radio("Period", list(PERIODS), index=1, horizontal=True)
days, explanation = PERIODS[choice]
st.caption(explanation)

# The measurements of the chosen period: the whole season runs from 1 October to 30 June
season = int(history["hyear"].max())

if days is None:
    season_start = pd.Timestamp(year=season - 1, month=10, day=1)
    season_end = pd.Timestamp(year=season, month=6, day=30)
    series = history[(history["date"] >= season_start) & (history["date"] <= season_end)]
else:
    series = history[history["date"] > latest - pd.Timedelta(days=days)]

if series.empty:
    st.warning("No measurements for this station in the selected period.")
    st.stop()

# --- Snow depth ---
st.markdown("##### Snow depth")

line = series.rename(columns={"date": "Date", "HS": "Snow depth in cm"})
line["Snow depth in cm"] = line["Snow depth in cm"].astype("float64").round(1)
st.line_chart(line.set_index("Date")["Snow depth in cm"], height=260, y_label="Snow depth in cm")

# --- New snow ---
st.markdown("##### New snow per day")

with st.expander("How is new snow per day calculated?"):
    st.markdown(
        "The station measures the total depth of the snowpack, but new snow is not "
        "simply the change in that number, because the pack settles and melts while "
        "fresh snow lands on top of it. Twenty centimetres of new snow can lift the "
        "measured depth by only fifteen, and on a warm spring day the depth can even "
        "fall while it is snowing.\n\n"
        "SLF's **SNOWPACK** model resolves this. It simulates the snowpack layer by layer "
        "from the station's own measurements of air temperature, humidity, wind and "
        "radiation, calculates how far each layer sank or melted, and attributes whatever "
        "is left over to fresh snowfall.\n\n"
        "The figure shown here is therefore modelled based on the station's measured "
        "snow depth and weather data.\n\n"
        "Source: [Snow cover modelling, SLF]"
        "(https://www.slf.ch/en/snow/snowpack/snow-cover-modelling/)"
    )

# One bar per day, or a note if SLF publishes no new snow for this station
bars = series.rename(columns={"date": "Date", "HN_1D": "New snow in cm"})
bars["New snow in cm"] = bars["New snow in cm"].astype("float64").round(1)
if bars["New snow in cm"].notna().any():
    st.bar_chart(bars.set_index("Date")["New snow in cm"], height=200, y_label="New snow in cm")
else:
    st.caption("**SLF publishes no new snow figure for this station in this period.**")

# --- Air temperature ---
st.markdown("##### Temperature")

with st.expander("How is the daily temperature calculated?"):
    st.markdown(
        "The station records air temperature every 30 minutes, so a full day has 48 "
        "readings, and the daily mean is the average of all of them.\n\n"
        "A day here runs from 7 in the morning to 7 the next morning, not midnight to "
        "midnight. That is when SLF reads the snow depth, at dawn, when the pack is at "
        "its coldest and has settled overnight. Using the same hours means the "
        "temperature and the snow describe exactly the same 24 hours.\n\n"
        "IMIS stations are powered by a solar panel and a battery, which rules out a "
        "heated, fan-ventilated sensor. Without a fan, sunshine warms the sensor "
        "housing itself, so on a calm bright day it reports its own temperature rather "
        "than the air's and can read a few degrees too warm. And if the panel stays "
        "iced over for weeks, the battery runs flat and the station stops reporting "
        "altogether. Readings are missing on about 7 per cent of days."
    )

station_temp = temp[temp["station_code"] == selected]

# The stored data is refreshed twice a week; the last days come live from the API
live_temp = load_temperature_live(selected)
if live_temp is not None:
    station_temp = pd.concat([station_temp, live_temp], ignore_index=True)
    station_temp = station_temp.drop_duplicates("date", keep="last")

# The temperatures of the same days as the snow charts above
temp_series = station_temp[
    (station_temp["date"] >= series["date"].min())
    & (station_temp["date"] <= series["date"].max())
].sort_values("date")

if temp_series.empty:
    st.caption("No temperature data available for this station.")
else:
    # One column per series, so each line gets a fixed colour: max red, mean dark blue, min light blue
    wide = temp_series.rename(columns={"date": "Date", "TA_max": "Max", "TA_mean": "Mean", "TA_min": "Min"})
    wide = wide[["Date", "Max", "Mean", "Min"]].astype({"Max": "float64", "Mean": "float64", "Min": "float64"})
    wide = wide.round({"Max": 1, "Mean": 1, "Min": 1})
    st.line_chart(
        wide,
        x="Date",
        y=["Max", "Mean", "Min"],
        y_label="Temperature in °C",
        color=["#D64545", "#0B3D6B", "#5FA4D6"],
        height=240,
    )   