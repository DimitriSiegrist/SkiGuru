import datetime as dt

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from src.finder import (DEFAULT_IMPORTANCE, DEFAULT_TOTAL, LEVEL_KM, ROOT, benefit, consumer_surplus,
                        load_data, merge_tables, rank_resorts, scaled_attributes,
                        weights_from_importance)
from src.page3_style import (DEEP, GREY, ICE_AREA, LIGHT, RULE, SKY, TEXT, apply_style,
                              snowfall_html, snowing_now, verdict_html)
from src.resort_map import resort_map
from src.style import setup_page

setup_page("Resort Finder")

apply_style()   # page-3 look: blue tones, Mulish, light-blue sidebar, blue sliders, sticky resort name (src/page3_style.py)


def fmt_hours(h):
    """Decimal hours → "3 h 05 min" (minutes with two digits, so the text column sorts correctly below 10 h)."""
    m = round(h * 60)
    return f"{m // 60} h {m % 60:02d} min"


def reset_inputs():
    """"Reset": new keys for all sidebar inputs (counter reset_n) → Streamlit draws new widgets with their defaults.
    Deleting the old keys only changes the results, not what the sliders show."""
    st.session_state.reset_n = st.session_state.get("reset_n", 0) + 1


st.title("Resort Finder")
st.caption("Which ski resort is worth the trip from Zürich HB on your day?",
           help="Resorts are ranked by your consumer surplus (CS): what the day is worth to you minus everything "
                "it costs you (day pass, travel, travel time).")
st.caption("Set your day and preferences in the sidebar.")
snow_here = False                # True if it snows now at the selected resort


# cached for 6 h: the GitHub Actions update prices (weekly) and snow (twice a week) in data_clean/,
# so the online app picks up the new files without a reboot
@st.cache_data(ttl="6h", show_spinner="Loading resort data …")
def get_data():
    return merge_tables(load_data())


@st.cache_data(ttl="6h", show_spinner=False)
def get_stations():
    return pd.read_csv(ROOT / "data_clean" / "resort_stations.csv").set_index("resort_id")


@st.cache_data(ttl="6h", show_spinner=False)
def get_travel():
    """Train and car details per resort (out/back times, km, parking …) for the "Resort details" tab."""
    train = pd.read_csv(ROOT / "data_clean" / "travel_train.csv").set_index("resort_id")
    car = pd.read_csv(ROOT / "data_clean" / "travel_car.csv").set_index("resort_id")
    return train, car


try:
    data, stations = get_data(), get_stations()
    train_info, car_info = get_travel()
except (FileNotFoundError, ValueError) as e:   # a file in data_clean/ is missing, or a resort is missing in one
    st.error(f"A data file is missing or incomplete, so the ranking cannot be shown: {e}")
    st.stop()

dates = sorted(data.dropna(subset=["price"])["date"].unique())
first, last = dt.date.fromisoformat(dates[0]), dt.date.fromisoformat(dates[-1])

# --- sidebar inputs (task 17.1) ---
with st.sidebar:
    R = st.session_state.get("reset_n", 0)   # part of every input key; "Reset" increases it → new widgets with defaults
    with st.form("inputs", border=False):
        st.header("Your ski day")
        st.caption("Start point: Zürich HB")
        start = min(max(first, dt.date.today()), last)   # before the season → first day; during it → today
        day = st.date_input("Ski day", value=start, min_value=start, max_value=last, key=f"in_day_{R}")
        mode = st.radio("Travel", ["train", "car"], horizontal=True, key=f"in_mode_{R}")
        travel_pass = st.selectbox("Travel pass", ["none", "Halbtax", "GA"], index=1, key=f"in_pass_{R}")
        v = st.number_input("Value of time (CHF per hour)", min_value=0, max_value=200, value=20, step=5, key=f"in_v_{R}")
        use_budget = st.checkbox("Set a budget", key=f"in_use_budget_{R}")
        budget = st.number_input(
            "Budget for day pass + travel (CHF)", min_value=0, max_value=500,
            value=150, step=10, key=f"in_budget_{R}",
            help="The most you can or want to **spend** on the day: day pass (P) + travel cost (K). "
                "Resorts above it are removed from the ranking. The budget does not change how good a resort is "
                "or whether the trip is worth it. Your travel time is not counted, because you don't pay it in cash. "
                "Only used if \"Set a budget\" is ticked.")
        budget = budget if use_budget else None   # None → no filter in rank_resorts()
        B0 = st.slider(
            "What is a ski day as such worth to you? (B₀, CHF)", 0, 400, 150, step=10, key=f"in_B0_{R}",
            help="What a day of skiing is worth to you as such, at the most basic resort, before piste km, "
                "snow etc. are counted. It is the starting point of your benefit B; the attributes below add to it.\n\n"
                "**Difference from the budget:** the budget is what you *can spend* (a limit on P + K). "
                "B₀ is what the day is *worth to you*. A resort is worth the trip if "
                "B − P − K − v·T ≥ 0 (v·T = your travel time valued at your value of time).\n\n"
                "B₀ is the same for every resort, so it does not change the order of the ranking. "
                "It only decides how many resorts are worth the trip.")

        st.header("What matters to you")
        level = st.radio(
            "Your level", ["beginner", "intermediate", "expert"], index=1, horizontal=True, key=f"in_level_{R}",
            help="Decides which pistes count for \"Pistes at your level\": beginner → blue, "
                "intermediate → red, expert → black.")
        total = st.number_input(
            "How much more is a day at your ideal resort worth than at the most basic one? (CHF)",
            min_value=0, max_value=1000, value=DEFAULT_TOTAL, step=10, key=f"in_total_{R}",
            help="Extra CHF a day is worth to you at a resort that is best in everything you care about, "
                "compared with one that is worst in everything. This amount is split over the attributes below "
                "by their importance: CHF for an attribute = this amount × its importance ÷ sum of all importances. "
                "A resort gets the full CHF of an attribute if it is the best on it, none if it is the worst.")
        st.caption("Importance: 0 = not important … 5 = very important")
        LABELS = {"piste_km": "Piste km", "vertical_drop": "Vertical drop", "top_alt": "Top altitude",
                "snowmaking_share": "Snowmaking", "difficulty": "Pistes at your level",
                "x_snow_depth": "Snow depth", "x_new_snow": "New snow",
                "rating_family": "Family friendly", "rating_freeride": "Freeride", "rating_park": "Snow park"}
        HELP = {
            "piste_km": "Total length of the pistes (Skiresort.info). Worst 25 km, best 425 km.",
            "vertical_drop": "Height difference between the lowest and the highest point of the ski area. "
                            "Worst 600 m, best 2,400 m.",
            "top_alt": "Altitude of the highest point of the ski area; higher usually means more reliable snow. "
                    "Worst 1,800 m, best 3,900 m.",
            "snowmaking_share": "Share of the pistes with snowmaking (Skiresort.info), 0–100 %. "
                                "Matters most when there is little natural snow.",
            "difficulty": "Share of the resort's piste km in the colour of your level (see \"Your level\"). "
                        "A resort with many pistes at your level scores high.",
            "x_snow_depth": "Typical snow depth on your ski day: median over all past years on that calendar day "
                            "at the snow station nearest to the resort. Worst 0 cm, best 200 cm or more.",
            "x_new_snow": "Typical new snow over 3 days at that time of year: average over all past years at the same "
                        "station. Worst 0 cm, best 30 cm or more.",
            "rating_family": "How family friendly the resort is: Skiresort.info test rating, 1 to 5 stars.",
            "rating_freeride": "How good the freeride terrain is: Skiresort.info test rating, 1 to 5 stars.",
            "rating_park": "How good the snow parks are: Skiresort.info test rating, 1 to 5 stars.",
        }
        importance = {k: st.slider(label, 0, 5, DEFAULT_IMPORTANCE[k], help=HELP[k], key=f"in_imp_{k}_{R}")
                      for k, label in LABELS.items()}
        b1, b2 = st.columns(2)
        b1.form_submit_button("Apply", type="primary", width="stretch")
        b2.form_submit_button("Reset", on_click=reset_inputs, width="stretch")

# --- result ---
weights = weights_from_importance(importance, total)
cs = consumer_surplus(data, day.isoformat(), B0=B0, v=v, mode=mode, travel_pass=travel_pass,
                      level=level, weights=weights)
ranking = rank_resorts(cs, budget)

tab_rank, tab_details = st.tabs(["Ranking", "Resort details"])

with tab_rank:
    st.subheader("Ranking")
    if ranking.empty:   # budget too low, or no resort open on that day
        if budget is None or cs["P"].isna().all():   # no resort open at all → the budget is not the reason
            st.info(f"No resort has a day-pass price on {day.day} {day:%B %Y}.")
        else:
            cheapest = (cs["P"] + cs["K"]).min()
            st.info(f"No resort fits your budget of CHF {budget} on {day.day} {day:%B %Y}. "
                    f"Cheapest day pass + travel on that day: CHF {cheapest:.0f}.")
        sel = None   # no resort to select → "Resort details" opens on the first resort
    else:
        # snow on that day (expected values, task 14) → merge on resort_id
        snow_day = data.loc[data["date"] == day.isoformat(), ["resort_id", "HS_exp", "HN3_exp"]]
        table = ranking.merge(snow_day, on="resort_id", how="left")
        table["worth"] = table["CS"] >= 0   # CS ≥ 0 → worth the trip compared with staying home
        table["T_txt"] = table["T_h"].map(fmt_hours)   # "3 h 30 min" for the table and the scatter tooltip

        st.caption(f"{table['worth'].sum()} of {len(table)} resorts are worth the trip. Click a row for details.",
                   help="Worth the trip = consumer surplus ≥ 0, i.e. the day is worth more to you than it costs.")
        event = st.dataframe(
            table[["rank", "resort", "CS", "worth", "P", "K", "T_txt", "HS_exp", "HN3_exp"]],
            hide_index=True,
            on_select="rerun", selection_mode="single-row",
            column_config={
                "rank": st.column_config.NumberColumn("#", width=40),   # width in pixels
                "resort": "Resort",
                "CS": st.column_config.NumberColumn("Consumer surplus", format="CHF %.0f",
                                                    help="Benefit B − day pass P − travel cost K − time cost v·T. "
                                                         "CS ≥ 0 → worth the trip compared with staying home."),
                "worth": st.column_config.CheckboxColumn("Worth the trip"),
                "P": st.column_config.NumberColumn("Day pass", format="CHF %.0f"),
                "K": st.column_config.NumberColumn("Travel cost", format="CHF %.0f",
                                                   help="Train fare or car cost for the round trip from Zürich HB, "
                                                        "with your travel pass."),
                "T_txt": st.column_config.TextColumn("Travel time"),
                "HS_exp": st.column_config.NumberColumn("Snow depth", format="%.0f cm",
                                                        help="Typical snow depth on that calendar day at the resort's "
                                                             "snow station (median over all past winters). "
                                                             "Not a forecast."),
                "HN3_exp": st.column_config.NumberColumn("New snow (3 days)", format="%.0f cm",
                                                         help="New snow that typically falls within 3 days at that time "
                                                              "of year at the resort's snow station (average over all "
                                                              "past winters). Not a forecast."),
            },
        )


        # resorts missing from the table: closed on that day (no price) or above the budget
        closed = cs.loc[cs["P"].isna(), "resort"].sort_values()
        if len(closed) > 0:
            with st.expander(f"Not open on {day.day} {day:%B %Y} ({len(closed)})"):
                st.caption(", ".join(closed))
        over_budget = cs["P"].notna().sum() - len(ranking)
        if over_budget > 0:
            st.caption(f"{over_budget} more open resort(s) above your budget of CHF {budget}.")

        # --- selected resort (task 17.3 + map): the last resort clicked in the table or on the map,
        #     otherwise the top-ranked resort ---
        rows = event.selection.rows
        table_pick = table.iloc[rows[0]]["resort_id"] if rows else None
        map_hits = st.session_state.get("resort_map", {}).get("selection", {}).get("objects", {}).get("resorts", [])
        map_pick = map_hits[0]["resort_id"] if map_hits else None
        pick = st.session_state.setdefault("finder_pick", {"table": None, "map": None, "id": None})
        new_click = False
        if map_pick != pick["map"]:          # new click on the map
            pick["id"], new_click = map_pick, map_pick is not None
        elif table_pick != pick["table"]:    # new click in the table
            pick["id"], new_click = table_pick, table_pick is not None
        pick["table"], pick["map"] = table_pick, map_pick
        ids = table["resort_id"].tolist()
        sel = table.iloc[ids.index(pick["id"])] if pick["id"] in ids else table.iloc[0]

        st.subheader("Map")
        st.caption("Click a resort to select it.",
                   help="Blue = worth the trip, grey = not worth it, ring = selected resort.")
        coords = data.drop_duplicates("resort_id")[["resort_id", "lat", "lon"]]
        resort_map(table.merge(coords, on="resort_id", how="left"), sel["resort_id"])

        # price against travel time for all open resorts on that day (task 17.4)
        sc = table.assign(status=table["worth"].map({True: "worth the trip", False: "not worth it"}))
        STATUS = alt.Scale(domain=["worth the trip", "not worth it"], range=[SKY, GREY])
        SHAPES = alt.Scale(domain=["worth the trip", "not worth it"], range=["circle", "triangle-down"])
        points = alt.Chart(sc).mark_point(filled=True, size=90).encode(
            x=alt.X("T_h:Q", title="Travel time, round trip (h)"),
            y=alt.Y("P:Q", title="Day pass (CHF)", scale=alt.Scale(zero=False, padding=12)),
            color=alt.Color("status:N", title=None, scale=STATUS),
            shape=alt.Shape("status:N", title=None, scale=SHAPES),
            tooltip=[alt.Tooltip("resort:N", title="Resort"), alt.Tooltip("rank:Q", title="Rank"),
                     alt.Tooltip("P:Q", title="Day pass (CHF)", format=".0f"),
                     alt.Tooltip("T_txt:N", title="Travel time, round trip"),
                     alt.Tooltip("CS:Q", title="Consumer surplus (CHF)", format=".0f")],
        )
        chosen = sc[sc["resort_id"] == sel["resort_id"]]
        ring = alt.Chart(chosen).mark_point(size=300, color=DEEP, strokeWidth=2).encode(x="T_h:Q", y="P:Q")
        name = alt.Chart(chosen).mark_text(align="left", dx=12, dy=-10, color=TEXT).encode(
            x="T_h:Q", y="P:Q", text="resort:N")

        st.subheader("Price and travel time")
        st.altair_chart((points + ring + name).properties(height=320))
        st.caption(f"Resorts open on {day.day} {day:%B %Y}.",
                   help="Hover over a point for details; the circled point is the resort selected in the ranking.")

        # share the selected resort's snow station with the snow pages (same key as pages 1 and 2);
        # only when the selected resort changes, so a station picked on a snow page is not overwritten
        if st.session_state.get("finder_resort") != sel["resort"]:
            st.session_state.finder_resort = sel["resort"]
            st.session_state.station = data.loc[data["resort_id"] == sel["resort_id"], "station_code"].iloc[0]


        # resort name stays at the top while scrolling through its charts (sticky, CSS at the top of the file)
        # altitude of the ski area (valley to top station) and live snow at the resort (Open-Meteo, cached 15 min)
        info = data.loc[data["resort_id"] == sel["resort_id"]].iloc[0]
        alt_txt = f"{info['base_alt']:,.0f}–{info['top_alt']:,.0f} m".replace(",", "'")
        st.markdown("<span class='resort-anchor'></span>", unsafe_allow_html=True)   # target of the jump
        with st.container(key="selected_resort"):
            st.markdown(f"### {sel['rank']}. {sel['resort']}<span class='alt-tag'>{alt_txt}</span>", unsafe_allow_html=True)
        snow_here = snowing_now(info["lat"], info["lon"], (info["base_alt"] + info["top_alt"]) / 2)
        if snow_here:
            st.markdown(snowfall_html(sel["resort"]), unsafe_allow_html=True)
        if new_click:
            # scroll the page down to the selected resort (small script in an invisible frame; the counter makes
            # Streamlit run it again on every new click)
            st.session_state["jumps"] = st.session_state.get("jumps", 0) + 1
            components.html(f"""<script>/* jump {st.session_state['jumps']} */
setTimeout(() => {{
  const a = window.parent.document.querySelector('.resort-anchor');
  if (a) a.scrollIntoView({{behavior: 'smooth', block: 'start'}});
}}, 350);
</script>""", height=0)
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Benefit B", f"CHF {sel['B']:.0f}")
        m2.metric("Day pass P", f"CHF {sel['P']:.0f}")
        m3.metric("Travel cost K", f"CHF {sel['K']:.0f}")
        m4.metric(f"Travel time (time cost CHF {sel['vT']:.0f})", fmt_hours(sel["T_h"]))
        m5.metric("Consumer surplus", f"CHF {sel['CS']:.0f}")

        st.markdown(verdict_html(sel["CS"]), unsafe_allow_html=True)   # blue if worth the trip, warm red if not


        # where the day-pass price comes from (task 17.5): fixed tariff or scraped shop price, and how old it is
        pinfo = data.loc[(data["resort_id"] == sel["resort_id"]) & (data["date"] == day.isoformat())].iloc[0]
        checked = dt.date.fromisoformat(pinfo["scraped_on"])
        if pinfo["price_source"] == "tariff":
            st.caption("Day pass: fixed price from the resort's price list (no date-specific online price).")
        else:
            st.caption(f"Day pass: online shop price for this date, scraped on {checked.day} {checked:%B %Y}.")
        age = (dt.date.today() - checked).days
        if age > 14:   # the price Action runs weekly → older than two runs means it failed
            st.warning(f"This price was last checked {age} days ago and may have changed.")


        # waterfall B − P − K − v·T = CS (task 17.3): each cost bar steps down from where the previous one ended
        steps = pd.DataFrame({
            "part": ["Benefit B", "Day pass P", "Travel cost K", "Time cost v·T", "CS"],
            "value": [sel["B"], -sel["P"], -sel["K"], -sel["vT"], sel["CS"]],
            "kind": ["benefit", "cost", "cost", "cost", "surplus"],
        })
        steps["end"] = steps["value"].cumsum()
        steps.loc[4, "end"] = sel["CS"]                 # CS bar starts at 0, not at the running total
        steps["start"] = steps["end"] - steps["value"]
        steps["label_x"] = steps[["start", "end"]].max(axis=1)

        bars = alt.Chart(steps).mark_bar(cornerRadius=4, size=22).encode(
            y=alt.Y("part:N", sort=None, title=None),
            x=alt.X("start:Q", title="CHF"),
            x2="end:Q",
            color=alt.Color("kind:N", legend=None,
                            scale=alt.Scale(domain=["benefit", "cost", "surplus"],
                                            range=[SKY, LIGHT, DEEP])),
            tooltip=[alt.Tooltip("part:N", title="Part"), alt.Tooltip("value:Q", title="CHF", format="+.0f")],
        )
        labels = alt.Chart(steps).mark_text(align="left", dx=6, color=TEXT).encode(
            y=alt.Y("part:N", sort=None), x="label_x:Q", text=alt.Text("value:Q", format="+.0f"),
        )
        zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color=RULE).encode(x="x:Q")
        st.altair_chart((bars + labels + zero).properties(height=220))


        # snow outlook for the selected resort (task 17.4): expected snow depth over the season at its station
        stn = stations.loc[sel["resort_id"]]
        season = data.loc[data["resort_id"] == sel["resort_id"], ["date", "HS_exp"]].copy()
        season["date"] = pd.to_datetime(season["date"])
        ski_day = season[season["date"] == pd.Timestamp(day)]

        st.subheader(f":blue[:material/ac_unit:] Typical snow depth over the season at {sel['resort']}")
        st.caption(f"What is normal at {stn['station_name']} at that time of year. Dashed line = your ski day.",
                   help=f"**How it is calculated:** for each calendar day, the median of the snow depths measured "
                        f"on that day in all past winters (since {stn['station_start_year']:.0f}). Example: the value "
                        "for 15 January is the middle one of all snow depths measured on a 15 January.\n\n"
                        f"**Where:** SLF snow station {stn['station_name']} ({stn['station_code']}, "
                        f"{stn['station_alt']:.0f} m, {stn['dist_km']:.1f} km from the resort), the station matched "
                        "to this resort.\n\n"
                        "Not a forecast for this winter. The same values go into your benefit B (snow depth).")
        base = alt.Chart(season).encode(x=alt.X("date:T", title=None, axis=alt.Axis(format="%b", tickCount="month")))
        line = base.mark_line(color=SKY, strokeWidth=2).encode(
            y=alt.Y("HS_exp:Q", title="Snow depth (cm)"))
        nearest = alt.selection_point(fields=["date"], nearest=True, on="mouseover", empty=False)
        picker = base.mark_rule(opacity=0).encode(
            tooltip=[alt.Tooltip("date:T", title="Date", format="%-d %B"),
                     alt.Tooltip("HS_exp:Q", title="Snow depth (cm)", format=".0f")]).add_params(nearest)
        hover = base.mark_circle(size=60, color=SKY).encode(y="HS_exp:Q").transform_filter(nearest)
        rule = alt.Chart(ski_day).mark_rule(color=RULE, strokeDash=[4, 4]).encode(x="date:T")
        dot = alt.Chart(ski_day).mark_point(filled=True, size=90, color=DEEP).encode(x="date:T", y="HS_exp:Q")
        st.altair_chart((line + picker + hover + rule + dot).properties(height=220))

        l1, l2 = st.columns(2)
        l1.page_link("pages/1_Snow_History.py", label="Snow History: this season at this station")
        l2.page_link("pages/2_Snow_Future.py", label="Snow Future: melt over the next 3 weeks")



        # breakdown per attribute (task 17.3): raw value → x̃ → w → w·x̃, same functions as the ranking
        row = data[(data["resort_id"] == sel["resort_id"]) & (data["date"] == day.isoformat())]
        x = scaled_attributes(row, level)
        _, contrib = benefit(x, weights, B0)
        r = row.iloc[0]
        colour = {"beginner": "blue", "intermediate": "red", "expert": "black"}[level]


        def stars(v):
            return "no test report (neutral)" if pd.isna(v) else f"{int(v)} of 5 stars"


        raw = {"piste_km": f"{r['piste_km']:.0f} km", "vertical_drop": f"{r['vertical_drop']:.0f} m",
               "top_alt": f"{r['top_alt']:.0f} m", "snowmaking_share": f"{r['snowmaking_share']:.0%} of pistes",
               "difficulty": f"{r[LEVEL_KM[level]] / r['piste_km']:.0%} {colour} km",
               "x_snow_depth": f"{r['HS_exp']:.0f} cm", "x_new_snow": f"{r['HN3_exp']:.0f} cm in 3 days",
               "rating_family": stars(r["rating_family"]), "rating_freeride": stars(r["rating_freeride"]),
               "rating_park": stars(r["rating_park"])}
        calc = pd.DataFrame({
            "Attribute": [LABELS[k] for k in LABELS],
            "Value": [raw[k] for k in LABELS],
            "x̃": [x[k].iloc[0] for k in LABELS],
            "w": [weights[k] for k in LABELS],
            "w·x̃": [contrib[k].iloc[0] for k in LABELS],
        })

        with st.expander(f"How is the consumer surplus of {sel['resort']} calculated?"):
            st.dataframe(calc, hide_index=True, column_config={
                "x̃": st.column_config.NumberColumn("Scaled x̃ (0–1)", format="%.2f"),
                "w": st.column_config.NumberColumn("Weight w", format="CHF %.2f"),
                "w·x̃": st.column_config.NumberColumn("Contribution w·x̃", format="CHF %.2f"),
            })
            st.markdown(f"Sum of contributions CHF {contrib.iloc[0].sum():.2f} + B₀ CHF {B0} "
                        f"= **B = CHF {sel['B']:.2f}**")
            st.markdown(f"B − P − K − v·T = {sel['B']:.2f} − {sel['P']:.2f} − {sel['K']:.2f} − {sel['vT']:.2f} "
                        f"= **CS = CHF {sel['CS']:.2f}**")

    scraped = dt.date.fromisoformat(data["scraped_on"].dropna().max())   # latest scrape of any resort
    with st.expander("How is the consumer surplus calculated in general – formula and data sources"):
        st.latex(r"CS = B - P - K - v \cdot T \qquad B = B_0 + \sum_k w_k \, \tilde{x}_k")
        st.markdown(f"""
**Consumer surplus (CS):** what the ski day is worth to you (B) minus everything it costs you.
CS ≥ 0 → the resort is worth the trip compared with staying home. Resorts are ranked by CS, highest first.

**Benefit B**
- **B₀:** what a ski day as such is worth to you, at the most basic resort. It is the same for every resort,
  so it changes how many resorts are worth the trip, not their order.
- **Attributes:** each one is scaled to x̃ between 0 (worst) and 1 (best) with a fixed range:
  x̃ = (x − worst) ÷ (best − worst), cut at 0 and 1. The ranges come from the real minimum and maximum
  of the 25 resorts and do not change when resorts are added. Missing values count as 0.5.
- **Weights w:** your CHF amount ("ideal vs. most basic resort") split by your importance sliders:
  w = amount × importance ÷ sum of all importances.
- **Pistes at your level:** share of the resort's piste km in your colour (beginner blue, intermediate red,
  expert black), scaled with a fixed range per colour.
- **Snow:** SLF snow station (IMIS) nearest to the resort. Where possible it is at most 15 km away, at
  ski-area altitude and has measured for at least 10 winters; where no station meets all three, the rules
  are relaxed (Toggenburg and Flumserberg: station at 1,610 m; Arosa Lenzerheide: station measuring only
  since 2018). Snow depth = median over all past winters on that calendar day
  (best: 200 cm or more); new snow = average new snow over 3 days at that time of year (best: 30 cm or more).
  These are typical values, not a forecast.
- **Ski area:** Skiresort.info (piste km per colour, lifts, altitudes, snowmaking, test ratings 1–5 stars).

**Costs**
- **Day pass P:** price for your date from the resorts' online shops (Pricenow, Peaksolution, Deskline and
  the resorts' own shops), latest scrape on {scraped.day} {scraped:%B %Y}; fixed tariffs where scraping does not work.
- **Travel cost K:** train = SBB fare from Zürich HB and back (Halbtax half price, GA free);
  car = round-trip km (OpenRouteService) × CHF 0.28/km (TCS variable costs) + day parking
  + car train (Lötschberg, Furka) or shuttle where needed.
- **Time cost v·T:** round-trip travel time T × your value of time v. Train: SBB timetable
  (transport.opendata.ch) + walk from the station to the valley station; car: OpenRouteService
  driving time, without traffic.

**Budget:** only a filter. Resorts where day pass + travel cost (P + K) is above your budget are removed;
v·T does not count, because you don't pay it in cash. The budget is what you *can spend*,
B₀ is what the day is *worth to you*.
""")

with tab_details:
    tab_one, tab_all = st.tabs(["Search a resort", "Compare all resorts"])

    # one row per resort with the fixed attributes (the same on every date)
    resorts = data.drop_duplicates("resort_id").sort_values("resort").set_index("resort_id")

    with tab_one:
        ids = resorts.index.tolist()
        # open on the resort clicked in the ranking (17.3); without a ranking: the first resort
        default = ids.index(sel["resort_id"]) if sel is not None else 0
        with st.container(key="resort_search"):   # bigger text, CSS in src/page3_style.py
            rid = st.selectbox("Resort", ids, index=default, format_func=lambda i: resorts.loc[i, "resort"])
        a = resorts.loc[rid]

        st.subheader("Ski area")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Pistes", f"{a['piste_km']:.0f} km")
        c2.metric("Lifts", f"{a['lifts']:.0f}")
        c3.metric("Altitude", f"{a['base_alt']:.0f}–{a['top_alt']:.0f} m")
        c4.metric("Vertical drop", f"{a['vertical_drop']:.0f} m")
        c5, c6, c7, c8 = st.columns(4)
        c5.metric("Blue pistes", f"{a['km_blue']:.0f} km · {a['km_blue'] / a['piste_km']:.0%}")
        c6.metric("Red pistes", f"{a['km_red']:.0f} km · {a['km_red'] / a['piste_km']:.0%}")
        c7.metric("Black pistes", f"{a['km_black']:.0f} km · {a['km_black'] / a['piste_km']:.0%}")
        c8.metric("Snowmaking", f"{a['snowmaking_share']:.0%} of pistes")

        def rating(v):
            return "no test report" if pd.isna(v) else f"{int(v)} of 5 stars"

        st.caption(f"Skiresort.info test ratings: family {rating(a['rating_family'])} · "
                   f"freeride {rating(a['rating_freeride'])} · snow park {rating(a['rating_park'])}")

        # day-pass price calendar Dec–Apr (latest scrape per day; gaps = no price: closed or not sold yet)
        cal = data.loc[data["resort_id"] == rid, ["date", "price", "price_source", "scraped_on"]].copy()
        cal["date"] = pd.to_datetime(cal["date"])
        open_days = cal.dropna(subset=["price"])

        st.subheader("Day-pass price")
        if open_days.empty:
            st.info("No day-pass prices for this resort yet.")
        else:
            p1, p2, p3 = st.columns(3)
            p1.metric("Cheapest day", f"CHF {open_days['price'].min():.0f}")
            p2.metric("Median", f"CHF {open_days['price'].median():.0f}")
            p3.metric("Most expensive day", f"CHF {open_days['price'].max():.0f}")

            pc_base = alt.Chart(cal).encode(x=alt.X("date:T", title=None, axis=alt.Axis(format="%b", tickCount="month")))
            # smooth line with a light-blue area below; y-axis with some room above and below, so that small
            # price changes do not look like big jumps
            lo, hi = float(open_days["price"].min()), float(open_days["price"].max())
            pad = max((hi - lo) * 0.6, hi * 0.05)
            pc_y = alt.Y("price:Q", title="Day pass (CHF)", scale=alt.Scale(domain=[lo - pad, hi + pad], nice=True))
            pc_area = pc_base.mark_area(interpolate="monotone", color=ICE_AREA, opacity=.9).encode(
                y=pc_y, y2=alt.datum(lo - pad))
            pc_line = pc_base.mark_line(interpolate="monotone", color=SKY, strokeWidth=2.2).encode(y=pc_y)
            pc_near = alt.selection_point(fields=["date"], nearest=True, on="mouseover", empty=False)
            pc_pick = pc_base.mark_rule(opacity=0).encode(
                tooltip=[alt.Tooltip("date:T", title="Date", format="%a %-d %B"),
                         alt.Tooltip("price:Q", title="Day pass (CHF)", format=".0f")]).add_params(pc_near)
            pc_dot = pc_base.mark_circle(size=60, color=SKY).encode(y="price:Q").transform_filter(pc_near)
            pc_ski = alt.Chart(cal[cal["date"] == pd.Timestamp(day)]).mark_rule(
                color=RULE, strokeDash=[4, 4]).encode(x="date:T")
            st.altair_chart((pc_area + pc_line + pc_pick + pc_dot + pc_ski).properties(height=240))

            if (open_days["price_source"] == "tariff").all():
                source = "Fixed price from the resort's price list (no date-specific online price)."
            else:
                last = dt.date.fromisoformat(open_days["scraped_on"].max())
                source = f"Online shop prices, scraped on {last.day} {last:%B %Y}."
            st.caption(f"{source} Gaps = days without a price (closed or not sold yet); "
                       "dashed line = your ski day.")

        # getting there from Zürich HB: train and car (same data as K and T in the ranking)
        def hm(minutes):
            h, m = divmod(int(round(minutes)), 60)
            return f"{h} h {m:02d} min" if h else f"{m} min"

        tr, ca = train_info.loc[rid], car_info.loc[rid]
        st.subheader("Getting there from Zürich HB")
        g1, g2 = st.columns(2, gap="large")
        with g1:
            st.markdown("**Train**")
            st.metric("Travel time, round trip", hm(tr["t_round_min"]))
            st.caption(f"Out {hm(tr['t_out_min'])}, back {hm(tr['t_back_min'])}, "
                       f"plus {tr['last_mile_min']:.0f} min walk each way.")
            st.metric("Fare, round trip", f"CHF {tr['fare_full_return']:.0f}")
            st.caption(f"With Halbtax CHF {tr['fare_halbtax_return']:.0f} · included in the GA.")
        with g2:
            st.markdown("**Car**")
            st.metric("Travel time, round trip", hm(ca["t_round_min"]))
            shuttle = (f", incl. {ca['extra_min_one_way']:.0f} min shuttle/walk each way"
                       if ca["extra_min_one_way"] > 0 else "")
            st.caption(f"{ca['km_round']:.0f} km; out {hm(ca['t_out_min'])}, back {hm(ca['t_back_min'])}{shuttle}.")
            st.metric("Cost, round trip", f"CHF {ca['k_car']:.0f}")
            extra = f" + shuttle CHF {ca['extra_chf_return']:.0f}" if ca["extra_chf_return"] > 0 else ""
            st.caption(f"{ca['km_round']:.0f} km × CHF {ca['cost_per_km']:.2f} + parking CHF {ca['parking_chf_day']:.0f}{extra}.")
            if ca["car_train_chf_mon_thu"] > 0:
                ct_wd, ct_we = ca["car_train_chf_mon_thu"], ca["car_train_chf_fri_sun"]
                fares = (f"CHF {ct_wd:.0f}" if ct_wd == ct_we
                         else f"CHF {ct_wd:.0f} Mon–Thu / CHF {ct_we:.0f} Fri–Sun")
                st.caption(f"Plus car train {fares}, round trip (added by date in the ranking).")

        # snow at the resort's station + location; share this resort's station with the snow pages
        # (own key, so the ranking's selection and this tab do not overwrite each other on every rerun)
        sd = stations.loc[rid]
        if st.session_state.get("details_resort") != rid:
            st.session_state.details_resort = rid
            st.session_state.station = sd["station_code"]

        sn, mp = st.columns([3, 2], gap="large")
        with sn:
            st.subheader(":blue[:material/ac_unit:] Snow")
            sea = data.loc[data["resort_id"] == rid, ["date", "HS_exp", "HN3_exp"]].copy()
            sea["date"] = pd.to_datetime(sea["date"])
            on_day = sea[sea["date"] == pd.Timestamp(day)]
            if not on_day.empty:
                s1, s2 = st.columns(2)
                s1.metric(f"Snow depth on {day.day} {day:%b}", f"{on_day['HS_exp'].iloc[0]:.0f} cm")
                s2.metric("New snow (3 days)", f"{on_day['HN3_exp'].iloc[0]:.0f} cm")
            sd_base = alt.Chart(sea).encode(x=alt.X("date:T", title=None, axis=alt.Axis(format="%b", tickCount="month")))
            sd_line = sd_base.mark_line(color=SKY, strokeWidth=2).encode(
                y=alt.Y("HS_exp:Q", title="Snow depth (cm)"))
            sd_near = alt.selection_point(fields=["date"], nearest=True, on="mouseover", empty=False)
            sd_pick = sd_base.mark_rule(opacity=0).encode(
                tooltip=[alt.Tooltip("date:T", title="Date", format="%-d %B"),
                         alt.Tooltip("HS_exp:Q", title="Snow depth (cm)", format=".0f"),
                         alt.Tooltip("HN3_exp:Q", title="New snow, 3 days (cm)", format=".0f")]).add_params(sd_near)
            sd_dot = sd_base.mark_circle(size=60, color=SKY).encode(y="HS_exp:Q").transform_filter(sd_near)
            sd_ski = alt.Chart(on_day).mark_rule(color=RULE, strokeDash=[4, 4]).encode(x="date:T")
            st.altair_chart((sd_line + sd_pick + sd_dot + sd_ski).properties(height=220))
            st.caption(f"Expected values (historical median/mean per calendar day) at {sd['station_name']} "
                       f"({sd['station_code']}, {sd['station_alt']:.0f} m, {sd['dist_km']:.1f} km from the resort); "
                       "dashed line = your ski day.")
            st.page_link("pages/1_Snow_History.py", label="Snow History at this station")
            st.page_link("pages/2_Snow_Future.py", label="Snow Future at this station")
        with mp:
            st.subheader("Location")
            st.map(pd.DataFrame({"lat": [a["lat"]], "lon": [a["lon"]]}), zoom=9, height=300)
            st.markdown(f"[Open in Google Maps](https://www.google.com/maps/search/?api=1&query={a['lat']},{a['lon']})")
            st.caption("Point = valley station.")

    with tab_all:
        # all resorts on the chosen day: fixed attributes + price, snow and travel time of that day
        comp = data[data["date"] == day.isoformat()].copy()
        for colour in ["blue", "red", "black"]:
            comp[f"share_{colour}"] = 100 * comp[f"km_{colour}"] / comp["piste_km"]   # in %
        comp["snowmaking_pct"] = 100 * comp["snowmaking_share"]
        comp["t_train_h"] = comp["t_train_min"] / 60
        comp["t_car_h"] = comp["t_car_min"] / 60
        comp["t_train_txt"] = comp["t_train_h"].map(fmt_hours)   # "3 h 30 min" for the table
        comp["t_car_txt"] = comp["t_car_h"].map(fmt_hours)

        f1, f2, f3 = st.columns(3)
        min_km = f1.slider("Minimum piste km", 0, int(comp["piste_km"].max()), 0, step=10)
        top_h = float(int(comp["t_train_h"].max()) + 1)
        max_train = f2.slider("Maximum train time, round trip (h)", 1.0, top_h, top_h, step=0.5)
        only_open = f3.checkbox(f"Only resorts open on {day.day} {day:%B %Y}")
        view = comp[(comp["piste_km"] >= min_km) & (comp["t_train_h"] <= max_train)]
        if only_open:
            view = view[view["price"].notna()]

        st.caption(f"{len(view)} of {len(comp)} resorts. Click a column header to sort, "
                   "e.g. by most blue km or the lowest price.")
        st.dataframe(
            view[["resort", "price", "piste_km", "km_blue", "share_blue", "km_red", "share_red",
                  "km_black", "share_black", "lifts", "top_alt", "vertical_drop", "snowmaking_pct",
                  "HS_exp", "t_train_txt", "t_car_txt"]].sort_values("resort"),
            hide_index=True,
            column_config={
                "resort": "Resort",
                "price": st.column_config.NumberColumn(f"Day pass {day.day} {day:%b}", format="CHF %.0f"),
                "piste_km": st.column_config.NumberColumn("Piste km", format="%.0f km"),
                "km_blue": st.column_config.NumberColumn("Blue", format="%.0f km"),
                "share_blue": st.column_config.NumberColumn("Blue %", format="%.0f %%"),
                "km_red": st.column_config.NumberColumn("Red", format="%.0f km"),
                "share_red": st.column_config.NumberColumn("Red %", format="%.0f %%"),
                "km_black": st.column_config.NumberColumn("Black", format="%.0f km"),
                "share_black": st.column_config.NumberColumn("Black %", format="%.0f %%"),
                "lifts": st.column_config.NumberColumn("Lifts", format="%.0f"),
                "top_alt": st.column_config.NumberColumn("Top altitude", format="%.0f m"),
                "vertical_drop": st.column_config.NumberColumn("Vertical drop", format="%.0f m"),
                "snowmaking_pct": st.column_config.NumberColumn("Snowmaking", format="%.0f %%"),
                "HS_exp": st.column_config.NumberColumn("Snow depth", format="%.0f cm"),
                "t_train_txt": st.column_config.TextColumn("Train, round trip"),
                "t_car_txt": st.column_config.TextColumn("Car, round trip"),
            },
        )
        st.caption("Empty day pass = not open on that day. Snow depth = expected value (historical) on that day.")
