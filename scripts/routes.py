"""Finds the ski tour destinations close to every snow station.

swisstopo publishes the ski routes together with the SAC. The route lines carry no heights, so the
place of a destination is found with the height model DHM25/200 of swisstopo: it lies where the lines
of its routes reach its altitude. The closest destinations around each station go to
data_clean/station_routes.csv, each with its easiest route.
Run from the repo root:  python scripts/routes.py
"""

import re
import sqlite3
import struct
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

# Where the downloads are kept, where the stations are and where the result goes
BASE = Path(__file__).resolve().parent.parent
RAW = BASE / "data_raw"
STATIONS = BASE / "data_clean" / "stations.csv"
TARGET = BASE / "data_clean" / "station_routes.csv"

# The two downloads from swisstopo and the one file that is needed out of each zip
ROUTES_URL = "https://data.geo.admin.ch/ch.swisstopo-karto.skitouren/skitouren/skitouren_2056.gpkg.zip"
ROUTES = RAW / "ski_routes_2056.gpkg"
HEIGHTS_URL = "https://data.geo.admin.ch/ch.swisstopo.digitales-hoehenmodell_25/data.zip"
HEIGHTS = RAW / "DHM200.asc"

RADIUS = 5.0        # km around a station in which destinations count
DESTINATIONS = 3    # destinations kept per station

# Finding the place of a destination on the lines of its routes, all in metres
BAND = 100     # heights this close to the best match count as matching the altitude
OFF = 250      # a best match further off than this is no match
NEAR = 150     # a point lies on a route if the route passes this close
GAP = 500      # matching points further apart than this are two separate places

# The SAC scale for ski tours in words. A plus or minus after the grade shifts it slightly and is left out
GRADES = {
    "L": "Easy",
    "WS": "Slightly difficult",
    "ZS": "Fairly difficult",
    "S": "Difficult",
    "SS": "Very difficult",
    "AS": "Exceptionally difficult",
    "EX": "Extremely difficult",
}


def fetch(url, file):
    """Downloads the zip and unpacks the one file that is needed. Skipped if the file is there already."""
    if file.exists():
        return
    print(f"Downloading {url} ...")
    archive = RAW / "_download.zip"
    with requests.get(url, stream=True, timeout=600) as response:
        response.raise_for_status()
        # The zips are large, so they are written to disk piece by piece
        with open(archive, "wb") as out:
            for chunk in response.iter_content(1 << 20):
                out.write(chunk)
    with zipfile.ZipFile(archive) as content:
        member = next(name for name in content.namelist() if name.endswith(file.name))
        file.write_bytes(content.read(member))
    archive.unlink()


def line_parts(geometry):
    """The line of a route as a list of parts, each an array of (east, north) in LV95.

    A GeoPackage stores a geometry as a short header and a bounding box, followed by the well-known
    binary of one line (type 1002) or of several lines (type 1005). Every point has three numbers.
    """
    box = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(geometry[3] >> 1) & 7]
    data = memoryview(geometry)[8 + box:]
    several = struct.unpack_from("<I", data, 1)[0] == 1005
    lines = struct.unpack_from("<I", data, 5)[0] if several else 1
    position = 9 if several else 0

    parts = []
    for _ in range(lines):
        count = struct.unpack_from("<I", data, position + 5)[0]
        points = np.frombuffer(data, dtype="<f8", count=3 * count, offset=position + 9)
        parts.append(points.reshape(count, 3)[:, :2])
        position += 9 + 24 * count
    return parts


def read_heights():
    """The height model as a table (north at the top) with the centre of its bottom left cell in LV95."""
    lines = HEIGHTS.read_text().split("\n")

    # The header has one name and one number per line, the heights follow
    header = {}
    while lines[0].strip()[:1].isalpha():
        name, value = lines.pop(0).split()[:2]
        header[name.lower()] = float(value)
    size = header["cellsize"]
    grid = np.array(" ".join(lines).split(), dtype="float64").reshape(int(header["nrows"]), int(header["ncols"]))
    grid[grid == header["nodata_value"]] = np.nan

    # The file gives the corner of the bottom left cell in LV03. LV95 adds 2 000 000 and 1 000 000
    east = header["xllcorner"] + size / 2 + 2_000_000
    north = header["yllcorner"] + size / 2 + 1_000_000
    return grid, east, north, size


def height_at(heights, points):
    """Height at each point, interpolated between the four cell centres around it. NaN outside the model."""
    grid, east, north, size = heights
    column = (points[:, 0] - east) / size
    row = (grid.shape[0] - 1) - (points[:, 1] - north) / size
    inside = (column >= 0) & (column <= grid.shape[1] - 1) & (row >= 0) & (row <= grid.shape[0] - 1)
    column, row = np.where(inside, column, 0), np.where(inside, row, 0)
    c, r = np.minimum(column.astype(int), grid.shape[1] - 2), np.minimum(row.astype(int), grid.shape[0] - 2)
    dc, dr = column - c, row - r
    height = (
        grid[r, c] * (1 - dc) * (1 - dr) + grid[r, c + 1] * dc * (1 - dr)
        + grid[r + 1, c] * (1 - dc) * dr + grid[r + 1, c + 1] * dc * dr
    )
    return np.where(inside, height, np.nan)


def place_of(lines, altitude, heights):
    """Where the routes of one destination reach its altitude, as (east, north). None if that is not clear.

    lines: the line parts of every route that leads to the destination
    """
    points = np.vstack([part for parts in lines for part in parts])
    route = np.concatenate([np.full(len(part), number) for number, parts in enumerate(lines) for part in parts])
    is_end = np.concatenate([np.isin(np.arange(len(part)), [0, len(part) - 1]) for parts in lines for part in parts])

    # How far the height of each point is from the altitude of the destination
    height = height_at(heights, points)
    off = np.where(np.isfinite(height), np.abs(height - altitude), np.inf)
    if off.min() > OFF:
        return None
    matching = np.flatnonzero(off <= off.min() + BAND)

    # Of the matching points, the ones that lie on the most routes
    on_routes = np.zeros(len(matching), dtype=int)
    for number in range(len(lines)):
        others = points[route == number]
        apart = np.hypot(points[matching, None, 0] - others[None, :, 0], points[matching, None, 1] - others[None, :, 1])
        on_routes += apart.min(axis=1) <= NEAR
    matching = matching[on_routes == on_routes.max()]

    # Most routes end at their destination, so an end of a line comes first and the best match second
    ends = matching[is_end[matching]]
    pool = ends if len(ends) else matching
    chosen = pool[off[pool].argmin()]

    # Matching points in a second place far away mean that the lines reach the altitude twice
    distance = np.sort(np.hypot(*(points[matching] - points[chosen]).T))
    if np.diff(distance).max(initial=0) > GAP:
        return None
    return points[chosen]


def to_lv95(lat, lon):
    """WGS84 to the Swiss coordinates LV95 with the approximate formulas of swisstopo, good to about a metre."""
    phi = (lat * 3600 - 169028.66) / 10000
    lam = (lon * 3600 - 26782.5) / 10000
    east = 2600072.37 + 211455.93 * lam - 10938.51 * lam * phi - 0.36 * lam * phi**2 - 44.54 * lam**3
    north = (
        1200147.07 + 308807.95 * phi + 3745.25 * lam**2 + 76.63 * phi**2
        - 194.56 * lam**2 * phi + 119.79 * phi**3
    )
    return east, north


RAW.mkdir(parents=True, exist_ok=True)
fetch(ROUTES_URL, ROUTES)
fetch(HEIGHTS_URL, HEIGHTS)

# --- The routes that are described in the SAC route portal ---
connection = sqlite3.connect(ROUTES)
routes = pd.read_sql_query(
    "select sacid, sactid, target_name, target_altitude, difficulty, difficulty_de, "
    "ascent_time, ascent_altitude, url_sac_en, geom from ski_routes_2056 where sacid is not null",
    connection,
)
connection.close()
routes["lines"] = routes["geom"].map(line_parts)
print(f"{len(routes)} routes to {routes['sactid'].nunique()} destinations")

# --- The place of every destination, found on the lines of all the routes that lead to it ---
heights = read_heights()
places = {}
for destination, group in routes.groupby("sactid"):
    place = place_of(list(group["lines"]), group["target_altitude"].iloc[0], heights)
    if place is not None:
        places[destination] = place
print(f"{len(places)} of them have a clear place, the others are left out")

# --- One row per destination: its easiest route with an ascent, and its place ---
ascents = routes[(routes["ascent_altitude"] > 0) & routes["ascent_time"].notna() & routes["sactid"].isin(places)]
easiest = ascents.sort_values(["difficulty", "ascent_time", "sacid"]).groupby("sactid").head(1).copy()
easiest["east"] = [places[destination][0] for destination in easiest["sactid"]]
easiest["north"] = [places[destination][1] for destination in easiest["sactid"]]

# --- The closest destinations around every snow station ---
stations = pd.read_csv(STATIONS)
stations = stations[stations["type"] == "snow"]
rows = []
for station in stations.itertuples():
    east, north = to_lv95(station.lat, station.lon)
    distance = np.hypot(easiest["east"] - east, easiest["north"] - north) / 1000
    near = easiest.assign(distance_km=distance)[distance <= RADIUS]
    for route in near.sort_values(["distance_km", "sactid"]).head(DESTINATIONS).itertuples():
        rows.append({
            "station_code": station.station_code,
            # "Stelli (GR, Schanfigg)" becomes "Stelli", "WS+" becomes "Slightly difficult"
            "destination": re.sub(r"\s*\(.*?\)", "", route.target_name).strip(),
            "elevation": round(route.target_altitude),
            "difficulty": GRADES[route.difficulty_de.rstrip("+-")],
            "ascent_minutes": int(route.ascent_time),
            "ascent_metres": int(route.ascent_altitude),
            "distance_km": round(route.distance_km, 1),
            "url": route.url_sac_en,
        })

result = pd.DataFrame(rows)
result.to_csv(TARGET, index=False)

# --- Summary ---
with_routes = result["station_code"].nunique()
without = sorted(set(stations["station_code"]) - set(result["station_code"]))
print(f"\n{len(result)} rows for {with_routes} of {len(stations)} stations written to {TARGET.name}")
print(f"Stations without a destination within {RADIUS:.0f} km: {without}")