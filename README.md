# SkiGuru

SkiGuru is a Streamlit app about skiing in Switzerland: how much snow lies at the stations right now and in past winters, how fast it will melt, and which ski resort gives *you* the best ski day.

**Live app:** https://skiguru.streamlit.app

Final project for *Data Analysis with Python* (UZH, HS26) by Dimitri Siegrist and Luisa Schnabel.

## Pages

| Page | What it does |
|---|---|
| **Home** | Overview and links to the three tools |
| **1 Snow History** | Measured snow depth and new snow at the SLF/IMIS stations, past winters for comparison, avalanche danger level |
| **2 Snow Future** | How the latest measured snow depth melts over the next days without new snow (degree-day melt model with a 95 % band) |
| **3 Resort Finder** | Ranks 25 Swiss ski resorts for a chosen date, start at Zurich HB, train or car, travel pass and budget by consumer surplus |

## Resort Finder: the model

For resort *r* on date *d*:

CS = B − P − K − v·T

- **B**: what the ski day is worth to the user (CHF) = baseline B₀ + Σ w_k · x̃_k. The attributes (piste km, vertical drop, top altitude, snowmaking, share of slopes at the user's level, snow depth, new snow, optional family/freeride/park) are scaled to 0–1 over fixed reference ranges; the weights w_k come from the user's importance sliders.
- **P**: scraped day-pass price for that date
- **K**: travel cost (return; train fare with Halbtax/GA, or car cost per km plus parking, shuttle and car train)
- **v·T**: value of time × round-trip travel time

Resorts above the budget (P + K) are dropped; the rest are ranked by CS. Snow values are historical values for that calendar day, not a forecast.

## Data pipeline

![Pipeline](docs/figures/pipeline_diagram.png)

| Script | Source | Output (`data_clean/`) |
|---|---|---|
| `scripts/scrape_prices.py` | Ticket shop booking APIs (one parser per platform; fixed tariffs where no shop can be scraped) | `prices.csv` (appended, old scrapes kept) |
| `scripts/clean_resorts.py` | Skiresort.info (`docs/resort_attributes.csv`) | `resorts.csv` |
| `scripts/travel_train.py` | transport.opendata.ch, fares from sbb.ch (`docs/train_fares.csv`) | `travel_train.csv` |
| `scripts/travel_car.py` | OpenRouteService, costs from TCS, parking (`docs/car_parking.csv`) | `travel_car.csv` |
| `scripts/snow_resorts.py` | Snow station data (below) | `resort_stations.csv`, `snow_expected.csv` |
| `scripts/clean_snow.py` | SLF IMIS daily snow values | `daily_snow.parquet` |
| `scripts/stations.py` | IMIS station lists (KML) | `stations.csv` |
| `scripts/temperature.py`, `scripts/update_temperature.py` | SLF IMIS half-hourly measurements | `daily_temp.parquet`, `daily_temp_recent.parquet` |
| `scripts/melt_model.py` | Snow and temperature data | `melt_model.json` |

`data_raw/` holds untouched inputs, `data_clean/` only files that a script writes, so every clean file can be rebuilt. Data decisions and assumptions are logged in `docs/data_decisions.md`.

### Automation (GitHub Actions)

- `update-prices.yml`: re-scrapes the day-pass prices every Wednesday
- `update-snow.yml`, `update-temperature.yml`: update the snow and temperature data every Monday and Thursday

Each workflow commits the new data, and the app picks it up on its next reload.

## Repository structure

```
Home.py                 start page
pages/                  the three app pages
src/                    logic used by the app (finder.py = consumer surplus and ranking, melt.py = melt model, data.py = loading)
scripts/                data collection and cleaning, one script per step
data_raw/, data_clean/  input and cleaned data
docs/                   hand-collected inputs, data decisions, figures
notebooks/              pilot analysis and research question (luisa_pilot.ipynb)
tests/                  test of the consumer surplus module
.github/workflows/      scheduled data updates
```

## Run locally

```bash
pip install -r requirements.txt
streamlit run Home.py
```

Run the scripts and tests from the repo root:

```bash
python scripts/scrape_prices.py
python -m pytest tests
```

`scripts/travel_car.py` needs an OpenRouteService key as `ORS_KEY` in a `.env` file in the repo root (not committed) or as an environment variable.

## License

MIT, see `LICENSE`.
