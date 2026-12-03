# Specifications Resort Finder

## Goal
The resort finder calculates the consumer surplus of selected ski resorts in Switzerland for people who prefer skiing on slopes, ranking the ski resorts which have the highest utility for the user.

## Research Question
- Which ski resort gives a given user the highest net benefit on a given date, once pass price, travel cost and travel time are included?
- How does the ranking change when travel cost and value of time are included, compared with ranking by price alone?

## Model
formula: CS_{r,d} = B_{r,d}(w) - P_{r,d} - K_{r,d} - v * T_r
- B: money value (CHF) of a ski day at resort r on date d for a user with preference weights w
- B_{r,d} = B₀ + Σ_k w_k * x̃_{r,k,d}
  - B₀: what a ski day as such is worth to the user, at the most basic resort (CHF, user input, default 150); the same for every resort
  - x_{r,k,d}: value of attribute k at resort r on date d
    - attributes: piste km, vertical drop, top altitude, snowmaking share, share of pistes at the user's level, snow depth, new snow; optional: family, freeride and park rating
    - the number of lifts is not in B (ρ = 0.91 with piste km, size would count twice)
    - only snow depends on d
  - w_k: the CHF the user assigns to attribute k: w_k = total × importance_k / Σ importance
    - importance: slider 0–5 per attribute; total: CHF a day at the ideal resort is worth more than at the most basic one (default 250)
    - defaults: importance 3 for the core attributes, 0 for family / freeride / park
  - sum over all attributes k = 1, …, J
  - scale each attribute to 0-1: x̃_{r,k} = (x_{r,k} − lo_k) / (hi_k − lo_k), cut at 0 and 1
    - x_{r,k}: raw value of attribute k at resort r (e.g. piste km)
    - lo_k, hi_k: fixed reference range of attribute k = real lowest and highest value of the 25 resorts, rounded outward (not recomputed when a resort is added)
    - x̃_{r,k}: the scaled value. A resort at the bottom of the range gets 0, one at the top gets 1, everyone else lies in between in proportion
    - snow depends on d and has fixed caps: snow depth 0–200 cm, new snow over 3 days 0–30 cm
    - missing values count as 0.5 (neutral)
    - the weight w_k is then “CHF I’d pay for the best resort on this attribute compared with the worst”
- P: day-pass price of resort r on date d
- K: monetary travel cost (depends on d only for the car train: weekday / weekend fare)
- T: round-trip travel time
- v: user's value of time in CHF per hour
- CS: consumer surplus

## Inputs and Outputs
### Inputs
- start station: fixed to Zürich HB
- date
- budget (optional)
- B₀: value of a ski day as such (CHF)
- level (beginner, intermediate, expert) → which piste colour counts for the difficulty mix
- total in CHF and importance (0–5) per attribute → weights
- value of time (CHF per hour)
- travel option
  - train with: no pass, Halbtax or GA
  - car
- preferences for:
  - piste km
  - snow conditions (snow depth, new snow)
  - altitude (top)
  - difficulty mix
  - vertical drop
  - snowmaking share
    - share of a resort’s slopes that can be covered with artificial snow (snow cannons)
  - other preferences:
    - family-friendly
    - freeride options
    - parks

### Outputs
- ranked list of resorts by net value
- chart of price against travel time
- resorts above the budget are filtered out
- breakdown per resort: B against P, K and v * T
- snow outlook: typical snow depth over the season at the resort's station, with links to Dimi's snow pages

## Data sources
- day-pass prices for future dates
  - source: resort websites and ticket shops (scraped)
- resort attributes:
  - source: Skiresort.info
- public transport:
  - source: Open Swiss public transport API
- car:
  - source: OpenRouteService plus per-km assumption
- snow:
  - source: SLF IMIS snow stations
- resort locations:
  - source: resort websites (coordinates, base and top altitude)
  - linking snow data: match each resort to the nearest active snow station (by distance and altitude)

## Assumptions and limitations
- 25 ski areas from 20 resorts (built as a pilot with Engelberg-Titlis first, then scaled up)
- the start station is fixed to Zurich HB (other start points not built)
- benefit (B):
  - additivity: the attributes contribute independently, with no interaction (e.g. more piste km is worth the same on a bad-snow day)
  - linearity: the value is proportional to the scaled attribute, with no diminishing returns; only snow has caps (snow depth 200 cm, new snow 30 cm over 3 days), above which more snow adds nothing
  - the user's valuations (importance sliders and total in CHF) reflect their true valuation. They're stated, not revealed, so they may be inaccurate
  - default weights (importance 3 for all core attributes, 0 for family / freeride / park, total CHF 250, B₀ = CHF 150) are a neutral choice, not estimated
    - in the research question (task 18) all profiles use the same default B → the size of the CS effect depends on these defaults; the ranking shift from K and v·T does not
  - "worth the trip" (CS ≥ 0) reacts strongly to the level of B (12 → 21 of 25 resorts between a total of CHF 250 and 300); B₀ moves the level but not the order → the ranking is the main result, CS ≥ 0 only a rough guide
  - scaling uses fixed reference ranges (real min/max of the 25 resorts, rounded outward), so B does not change when a resort is added; a new resort outside a range is cut off at 0 or 1
  - snow: expected values per calendar day from past winters at the matched station (median snow depth, typical new snow over 3 days), not a forecast for the chosen ski day (no snow forecast is built)
    - the matched station (≤ 15 km, measuring since 2016 or earlier, at ski-area altitude; rules relaxed if no station fits) represents the resort; a different altitude or exposure is ignored, and station snow is not piste snow
    - few winters at some stations (Arosa Lenzerheide: ROT3 Plang Bi, only since 2018 → 8 winters)
    - shared stations give identical snow values (Aletsch Arena / Belalp, Jakobshorn / Rinerhorn, Toggenburg / Flumserberg)
  - static attributes (piste km, vertical drop, top altitude, snowmaking) are constant during the season, and the resort is fully open; spring snow quality and lift closures are not modelled → late April has the highest CS (cheapest price, full snow score)
  - difficulty mix: the share of piste km at the user's level ignores absolute km (a small resort with a high black share scores fully for experts); size is covered by piste km
  - lifts are not in B (ρ = 0.91 with piste km, size would count twice)
  - missing Skiresort.info ratings (Chäserrugg) count as neutral (0.5)
- price (P):
  - the scraped price is the price the user actually pays: the adult standard day pass, with no discounts (student, age), combo passes or season pass
  - dynamic pricing: prices are a snapshot and may change later; the weekly re-scrape (GitHub Action, Wednesdays) only partly keeps them current
  - 4 resorts from fixed tariffs (Andermatt-Sedrun, Flumserberg, Stoos, Hoch-Ybrig), season dates partly assumed
  - late season: the scraper rejects a result with fewer than 30 days (plausibility check); once a resort has fewer than 30 days left (from about March), its prices are no longer updated and the last scraped prices stay (the app warns when a price is older than 14 days)
  - a day that drops out of a shop after it was scraped (closed, sold out) keeps its last scraped price and still counts as open
- travel (K, T):
  - door-to-door time: the walk from the station to the valley station (2–10 min each way) is included
  - round trip with a fixed travel time per resort: train time from one reference day (Thu 10 Dec 2026, timetable assumed the same on all weekdays); no delays, traffic or snow chains
  - car times from OpenRouteService (closed winter passes blocked; checked against Google Maps, within about ±25 min)
  - car cost is a fixed CHF 0.28 per km (variable costs only, TCS) plus a flat day parking fee; car-train fares by weekday / weekend
  - train fares looked up once on sbb.ch (normal fare, no Supersaver): full fare, Halbtax or GA as stated
  - the user travels alone. Group travel splits car costs, but each train fare counts separately
  - value of time v is constant and applies equally to all travel time
- budget filter counts only the money spent (P + K), not the time cost v·T
