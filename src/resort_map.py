"""Map of the ranked ski resorts on page 3 (Resort Finder): worth the trip = blue, not worth it = grey,
selected resort ringed; click a resort to select it. Same base map as Dimi's station map (src/map.py)."""

import pydeck as pdk
import streamlit as st

from src.map import BASEMAPS

WORTH = [31, 95, 147, 235]        # deep ice blue (Dimi's snow scale)
NOT_WORTH = [181, 181, 181, 235]  # grey
MIN_ZOOM = 7.5                    # no zooming out further: the swisstopo base map ends outside Switzerland
                                  # (for a full-width map; a narrow map can go lower, e.g. 6.9)


def resort_map(table, selected_id, height=460, key="resort_map", min_zoom=MIN_ZOOM):
    """table: ranking with resort_id, resort, rank, CS, worth, lat, lon.
    Draws the map and returns the resort_id clicked on it, or None."""
    df = table[["resort_id", "resort", "rank", "CS", "worth", "lat", "lon"]].copy()
    df["fill"] = [WORTH if w else NOT_WORTH for w in df["worth"]]
    df["cs_txt"] = df["CS"].map(lambda x: f"CHF {x:.0f}")
    df = df.drop(columns="worth")   # pydeck cannot send numpy booleans to the browser

    layers = [
        pdk.Layer(
            "ScatterplotLayer", id="resorts", data=df, get_position=["lon", "lat"],
            get_fill_color="fill", get_line_color=[255, 255, 255], get_radius=2500,
            radius_min_pixels=6, radius_max_pixels=16, line_width_min_pixels=1,
            stroked=True, filled=True, pickable=True, auto_highlight=True,
        ),
        pdk.Layer(   # ring around the selected resort
            "ScatterplotLayer", id="selection", data=df[df["resort_id"] == selected_id],
            get_position=["lon", "lat"], get_fill_color=[0, 0, 0, 0], get_line_color=[17, 17, 17],
            get_radius=4500, radius_min_pixels=11, radius_max_pixels=24, line_width_min_pixels=2,
            stroked=True, filled=False, pickable=False,
        ),
    ]
    event = st.pydeck_chart(
        pdk.Deck(
            layers=layers,
            map_style=BASEMAPS["Map"],
            initial_view_state=pdk.ViewState(latitude=46.8, longitude=8.2, zoom=min_zoom, min_zoom=min_zoom, max_zoom=12),
            tooltip={"text": "{rank}. {resort}\nConsumer surplus: {cs_txt}"},
        ),
        on_select="rerun", selection_mode="single-object", height=height, key=key,
    )
    hits = event.selection.get("objects", {}).get("resorts", [])
    return hits[0]["resort_id"] if hits else None
