"""Downloads the 30-minute IMIS station files and aggregates them to daily values."""

import sys
import time
from pathlib import Path

import pandas as pd
import requests

# The repo root, so that the shared code in src can be imported
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from src.daily import COLUMNS, to_daily

# Where the station list is, where the daily values per station are kept and where the result goes
STATIONS = BASE / "data_clean" / "stations.csv"
CACHE = BASE / "data_raw" / "temp_daily"
TMP = BASE / "data_raw" / "_station.csv"
TARGET = BASE / "data_clean" / "daily_temp.parquet"
URL = "https://measurement-data.slf.ch/imis/data/by_station/{code}.csv"

CACHE.mkdir(parents=True, exist_ok=True)
TARGET.parent.mkdir(parents=True, exist_ok=True)


def download(code):
    """Downloads one station file to TMP. Returns False if the file does not exist."""
    with requests.get(URL.format(code=code), stream=True, timeout=600) as response:
        if response.status_code == 404:
            return False
        response.raise_for_status()
        # The files are large, so they are written to disk piece by piece
        with open(TMP, "wb") as file:
            for chunk in response.iter_content(1 << 20):
                file.write(chunk)
    return True


def aggregate(code):
    """Reads TMP and condenses the half-hourly values to daily values. Days cut off at either end are kept."""
    raw = pd.read_csv(TMP, usecols=lambda s: s in COLUMNS)
    return to_daily(raw, code, complete_only=False)


# --- The snow stations to fetch ---
codes = pd.read_csv(STATIONS)
codes = sorted(codes.loc[codes["type"] == "snow", "station_code"])

print(f"{len(codes)} snow stations\n")
start = time.time()
missing = []

# --- One station after the other: download, condense to days, keep the result in the cache ---
for i, code in enumerate(codes, 1):
    # A station that is in the cache already is not downloaded again
    cached = CACHE / f"{code}.parquet"
    if cached.exists():
        print(f"[{i:3}/{len(codes)}] {code}  already done")
        continue

    if not download(code):
        print(f"[{i:3}/{len(codes)}] {code}  no file on the server")
        missing.append(code)
        continue

    mb = TMP.stat().st_size / 1e6
    days = aggregate(code)
    days.to_parquet(cached, index=False)
    TMP.unlink()

    print(f"[{i:3}/{len(codes)}] {code}  {mb:5.1f} MB  ->  {len(days)} days")

print(f"\nDownload and aggregation took {(time.time() - start) / 60:.1f} minutes")

# --- All stations in one file ---
combined = pd.concat([pd.read_parquet(p) for p in sorted(CACHE.glob("*.parquet"))], ignore_index=True)
combined["station_code"] = combined["station_code"].astype("category")
combined.to_parquet(TARGET, index=False)

# --- Summary ---
print(f"\n{len(combined)} rows for {combined['station_code'].nunique()} stations")
print(f"{combined['date'].min().date()} to {combined['date'].max().date()}")
print(f"File: {TARGET.stat().st_size / 1e6:.1f} MB")
if missing:
    print(f"\nNo data file: {missing}")