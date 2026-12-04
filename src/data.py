"""Loading the data for the app: snow, temperature, stations, ski routes and avalanche bulletin."""

from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from src.daily import to_daily

# Where the stored data lies and where the live data comes from
BASE = Path(__file__).resolve().parent.parent
SNOW = BASE / "data_clean" / "daily_snow.parquet"
TEMPERATURE = BASE / "data_clean" / "daily_temp.parquet"
TEMPERATURE_RECENT = BASE / "data_clean" / "daily_temp_recent.parquet"
STATIONS = BASE / "data_clean" / "stations.csv"
ROUTES = BASE / "data_clean" / "station_routes.csv"
API = "https://measurement-api.slf.ch/public/api/imis/daily-snow"
MEASUREMENTS = "https://measurement-api.slf.ch/public/api/imis/station/{code}/measurements"
BULLETIN = "https://aws.slf.ch/api/bulletin/caaml/en/geojson"


@st.cache_data(ttl=1800, show_spinner=False)
def _fetch_api(days=7):
    """Fetches the last few days from the SLF API. Only 1, 3 or 7 are allowed."""
    response = requests.get(API, params={"period_in_days": days}, timeout=20)
    response.raise_for_status()

    new = pd.DataFrame(response.json())
    if new.empty:
        return None

    # The same columns as in the stored file. A slightly negative depth is a measuring error
    new["date"] = pd.to_datetime(new["measure_date"]).dt.normalize()
    new["hyear"] = new["date"].dt.year + (new["date"].dt.month >= 10).astype(int)
    new.loc[new["HS"] < 0, "HS"] = 0.0
    return new[["station_code", "date", "hyear", "HS", "HN_1D"]]


@st.cache_data(ttl=1800, show_spinner="Loading snow data ...")
def load_snow():
    """Returns (data, live). live is False if the API could not be reached."""
    # The stored history of all stations
    data = pd.read_parquet(SNOW)
    data["station_code"] = data["station_code"].astype(str)

    # The last days from the API. If it cannot be reached, the stored data is shown alone
    try:
        new = _fetch_api()
    except Exception:
        new = None

    # A day that is in both comes from the API
    if new is not None:
        data = pd.concat([data, new], ignore_index=True).drop_duplicates(["station_code", "date"], keep="last")
    return data.sort_values(["station_code", "date"]).reset_index(drop=True), new is not None


@st.cache_data(ttl=1800, show_spinner=False)
def load_temperature():
    """Daily air and snow surface temperatures per station.

    The archive holds the long history. The recent file holds the days added
    since by scripts/update_temperature.py and wins where both have a day.
    """
    # The long archive
    temp = pd.read_parquet(TEMPERATURE)
    temp["station_code"] = temp["station_code"].astype(str)

    # The days added since. A day that is in both files comes from the recent one
    if TEMPERATURE_RECENT.exists():
        recent = pd.read_parquet(TEMPERATURE_RECENT)
        recent["station_code"] = recent["station_code"].astype(str)
        temp = pd.concat([temp, recent], ignore_index=True)
        temp = (
            temp.drop_duplicates(["station_code", "date"], keep="last")
            .sort_values(["station_code", "date"])
            .reset_index(drop=True)
        )
    return temp


@st.cache_data(ttl=1800, show_spinner=False)
def load_temperature_live(code):
    """The last complete days of one station, straight from the SLF API.

    Fills the gap between two runs of the scheduled update. None if unavailable.
    """
    # Anything that goes wrong counts as no live data, the page then shows the stored days only
    try:
        response = requests.get(
            MEASUREMENTS.format(code=code), params={"period_in_days": 7}, timeout=15
        )
        response.raise_for_status()
        rows = response.json()
        if not rows:
            return None
        return to_daily(pd.DataFrame(rows), code)
    except Exception:
        return None


@st.cache_data(ttl=1800, show_spinner=False)
def load_bulletin():
    """Current SLF avalanche bulletin as GeoJSON. None if unavailable."""
    # Anything that goes wrong counts as no bulletin
    try:
        response = requests.get(BULLETIN, timeout=15)
        response.raise_for_status()
        content = response.json()
        if content.get("features"):
            return content
    except Exception:
        pass
    return None


@st.cache_data(ttl=1800, show_spinner=False)
def load_stations(active_days=7):
    """Snow stations with coordinates and current snow depth."""
    data, _ = load_snow()

    stations = pd.read_csv(STATIONS)
    stations = stations[stations["type"] == "snow"].copy()

    # Only stations that reported during the last days are shown
    last_seen = data.groupby("station_code")["date"].max()
    active = last_seen[last_seen >= last_seen.max() - pd.Timedelta(days=active_days)].index
    stations = stations[stations["station_code"].isin(active)]

    # The current snow depth is the last value each station measured
    latest = (
        data[data["station_code"].isin(stations["station_code"])]
        .sort_values("date")
        .groupby("station_code")
        .last()
        .reset_index()[["station_code", "HS"]]
    )
    stations = stations.merge(latest, on="station_code", how="left")
    stations["HS"] = stations["HS"].fillna(0).round(0)
    return stations


@st.cache_data(show_spinner=False)
def load_routes():
    """The ski tour destinations closest to each snow station, as written by scripts/routes.py."""
    return pd.read_csv(ROUTES, dtype={"station_code": str})