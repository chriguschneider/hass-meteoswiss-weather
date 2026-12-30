# ADR-0002: Traffic budget for the bulk local-forecast files

- **Status:** Accepted
- **Date:** 2026-08-26
- **Revised:** 2026-08-28 (issue #50) — see [Revision](#revision-2026-08-28-issue-50)
- **Revised again:** 2026-08-28 (issue #54) — see [Revision 2](#revision-2-2026-08-28-issue-54)
- **Revised again:** 2026-08-28 (issue #60) — see [Revision 3](#revision-3-2026-08-28-issue-60)
- **Revised again:** 2026-08-28 (issue #55) — see [Revision 4](#revision-4-2026-08-28-issue-55)
- **Revised again:** 2026-09-17 (issue #112) — see [Revision 5](#revision-5-2026-09-17-issue-112)
- **Revised again:** 2026-09-17 (issue #107) — see [Revision 6](#revision-6-2026-09-17-issue-107)
- **Partly superseded:** 2026-09-18 by [ADR-0008](0008-run-scoped-forecast-store.md) — the
  "never a full download for a default feature" guardrail of Revisions 3, 5 and 6 is
  replaced by the escalation ladder (issue #116), and the **lazy hourly provider of
  Revision 2 is removed** (issue #124): with the hourly option on, the demanded files
  are fetched by the coordinator's own refresh whether or not a card subscribes. The
  cost gate moves from "while something is watching" to the option itself

## Context

The local forecast (`ch.meteoschweiz.ogd-local-forecasting`) is published
as one CSV per parameter per hourly run, each holding **all ~5,600
forecast points** in Switzerland. Measured on 2026-08-26 (`docs/ogd.md`):

- hourly parameters (temperature, precipitation, symbol, wind, gust,
  direction, sunshine, clouds): **29–33 MB each**, ~1.24 million rows;
- daily parameters (min/max temperature, daily precipitation): the
  station-only UTC-day `d`/`0`-variants are 0.2 MB, but the integration must
  use the all-point local-day `p`-variants (`tre200px`/`tre200pn`/`rka150p0`)
  at ~1.3 MB each — the `d`/`0` files carry no postal-code points at all
  (issue #34); the daily symbol `jp2000d0` is 1.2 MB;
- rows are sorted by **time, not by point** — the ~220 rows of one point
  are spread across the whole file, so neither a streaming early exit nor
  an HTTP Range request can shorten the download (**corrected 2026-08-28:
  this holds for only 6 of the 16 hourly files; see the Revision below**);
- `ETag` / `Last-Modified` are served, but the files change every hour.

A weather entity with an hourly forecast needs at least four hourly
parameters: ~125 MB per refresh. Refreshed hourly that is 3 GB per day per
Home Assistant instance; across a few hundred HACS installs it reaches the
scale at which swisstopo's fair-use clause applies. MeteoSwiss has
announced an OGC Features API with per-point queries for the end of 2026,
which removes the problem — but not before.

## Decision

- **Daily forecast is the default** and is the only thing fetched unless
  the user opts in. It uses daily parameter files only (order of 5 MB per
  refresh: three all-point `p`-variant files at ~1.3 MB plus the 1.2 MB
  symbol).
- **Hourly forecast is an option, off by default.** When on, the client
  fetches at most the documented minimum parameter set (`tre200h0`,
  `rre150h0`, `jww003i0`, `fu3010h0`; gusts `fu3010h1` and direction
  `dkl010h0` only if an entity exposes them) and **never more often than
  every 3 hours**. The interval constant lives in `const.py` and is
  asserted by a test.
- **Every download is conditional** (`If-None-Match` / `If-Modified-Since`)
  and the run timestamp from the STAC item is compared first, so an
  unchanged run costs one small request.
- **CSV parsing runs in the executor**, never on the event loop; the
  parser keeps only the rows of the configured point.
- The client exposes the forecast through an interface (`fetch_daily`,
  `fetch_hourly` on the point) that a future backend for the per-point
  API can implement without touching the coordinator or the entities.
- Station measurements (`ch.meteoschweiz.ogd-smn`) are small per-station
  files and are refreshed every 10 minutes, matching their cadence.

## Consequences

- Users who want an hourly graph pay ~1 GB/day and know it: the option's
  description says so, and so does the README.
- Anything that raises the traffic (a new hourly parameter, a shorter
  interval, a second point per entry) needs to revisit this ADR, not just
  change a constant.
- When the point API ships, the backend swap is a contained change; this
  ADR is then superseded rather than edited.
- The daily default uses the local-calendar-day `p`-variants
  (`tre200px`/`tre200pn`/`rka150p0`), **not** the UTC-day `d`/`0`-variants
  (`tre200dx`/`tre200dn`/`rka150d0`): the `d`/`0` daily files are published for
  weather stations only, so the default postal-code point would get no
  temperatures or precipitation from them (issue #34). This raised the daily
  refresh from ~2 MB to ~5 MB — still three orders of magnitude below the
  hourly opt-in, so the decision above is unchanged.

## Revision (2026-08-28, issue #50)

The original Context said an HTTP `Range` request "cannot help" because the
files are sorted by time. Measuring the run `202608280400` at fixed byte
offsets corrected that premise: **the hourly files come in two layouts.**

| layout | files |
|---|---|
| **date-major** (all points per hour, ~150 KB/h) | `tre200h0`, `treq10h0`, `treq90h0`, `nprohihs`, `npromths`, `nprolohs` |
| **point-major** (one point's ~220 rows contiguous, ~5 KB) | `jww003i0`, `rre150h0`, `rre003i0`, `rp0003i0`, `fu3010h0`, `fu3010h1`, `dkl010h0`, `zprfr0hs`, `gre000h0`, `sre000h0` |

The origin (CloudFront over S3) answers `Range` with 206 and honours
`If-None-Match` **together with** `Range` (304 when unchanged). So each file
can be fetched with a strategy matched to its layout:

- **point-major → the point's block only.** A binary search over byte offsets
  with tiny `Range` probes locates the contiguous block, then one `Range` GET
  (~5 KB) fetches it. Three of the four minimum-set files become kilobytes.
- **date-major → a horizon prefix.** The earliest hours of all points sit at
  the file start, so `Range: bytes=0-<budget>` covers a chosen horizon.
  `tre200h0` is the only minimum-set file that stays in the megabytes.
- **The layout is detected at runtime** (offset probes classify the order),
  never hard-coded; an unrecognised order falls back to the full download and
  logs a warning. The weekly smoke test asserts the layout of every file.

**New option `hourly_horizon_days`** (options flow, only shown with the hourly
opt-in): how far ahead the hourly forecast is fetched, in **full local calendar
days** (Europe/Zurich — the boundary the daily `p`-variants and the app use).
Default **2** = the rest of today plus two full days (49–72 h). Choices 0–8 plus
"full run" (all ~220 h). It scales the date-major prefix; point-major files
always deliver the point's full run (they are cheap) and the entity trims to
the horizon so the forecast is consistent across files.

**Revised budget** (hourly opt-in, minimum set, default horizon): **~7–11 MB
per refresh** instead of ~125 MB — roughly **60–90 MB/day** instead of ~1 GB.
This does **not** change the decisions above: daily stays the default, hourly
stays opt-in and throttled to at most every 3 h, every request stays
conditional, and parsing stays in the executor keeping only the point's rows.
The seam and the announced per-point OGC Features API are unaffected. The
constants (`hourly_horizon_days`, the Range budget) live in `const.py`; raising
the traffic still means revisiting this ADR, not just editing a constant.

## Revision 2 (2026-08-28, issue #54)

> **Superseded 2026-09-18 by [ADR-0008](0008-run-scoped-forecast-store.md),
> implemented in issue #124.** The lazy fetch below is gone: with the hourly
> option on, the coordinator refreshes the demanded files into the forecast
> store on its own tick, whether or not a card subscribes. The near/far/point-major
> **schedule** described here is kept; only its "no subscriber means no download"
> trigger is replaced by the option itself. The rest of this section is retained
> for history.

Revision 1 kept the rule "never more often than every 3 hours". Measuring
all 24 runs of 2026-08-27 for two points (`docs/ogd.md`, "Change rhythm
across runs") showed that the hourly files change on model rhythms, not
hourly: the near term (today and tomorrow) moves at the runs of 02, 05, 08,
11, 14, 17, 20 and 23 UTC (ICON-CH1, every 3 h), days 2–5 at 04/05, 10/11,
16/17 and 22/23 UTC (ICON-CH2, every 6 h), and six runs a day change
nothing at all. Home Assistant, for its part, calls `async_forecast_hourly`
only while a subscriber exists or a `weather.get_forecasts` call asks.

Decisions that replace the flat 3-hour throttle:

- **Lazy fetch.** The hourly data is fetched from inside
  `async_forecast_hourly`, cached by run stamp and tier; the coordinator
  only tracks the run stamp. No subscriber and no service call means **no
  hourly download**, whatever the option says.
- **Near tier** — the date-major prefix up to the end of tomorrow (local
  day): refreshed when a new run exists and its UTC hour is one of
  02/05/08/11/14/17/20/23, or when the last near fetch is older than 3 h.
- **Far tier** — the rest of the chosen horizon (`hourly_horizon_days`):
  refreshed at the runs of 05/11/17/23 UTC, or when the last far fetch is
  older than 6 h.
- **Point-major files** (symbol, precipitation, wind, gusts, direction):
  refreshed with every new run — the point block costs ~5 KB.
- The landing hours and the two cadences live in `const.py` and are
  asserted by tests, like the old interval was.

Budget at the default horizon with a permanent subscriber: 8 near fetches
(~7 MB of `tre200h0` each) plus 4 far fetches (~4 MB more each) ≈ **70 MB
per day** — the same order as Revision 1, but the near term is at most one
run behind the model instead of up to three hours, and an instance nobody
looks at pays nothing. The seam and the announced per-point OGC Features
API remain the eventual replacement for all of this.

## Revision 3 (2026-08-28, issue #60)

**Daily wind fields on by default.** The three point-major wind files
(`fu3010h0`, `fu3010h1`, `dkl010h0`) are fetched concurrently with every
daily refresh and their per-point blocks aggregated into the daily forecast:

| field | meaning |
|---|---|
| `native_wind_speed` | maximum hourly mean wind speed of the day (km/h) |
| `native_wind_gust_speed` | maximum hourly gust of the day (km/h) |
| `wind_bearing` | direction at the hour of maximum wind speed (°) |

**Cost per run:** three block fetches at ~5 KB each ≈ **~15 KB** added to
the default daily refresh (~5 MB total). This is negligible next to the
existing daily files and well inside the budget for a default feature
(issue #34 set the bar at "order of 5 MB"; this raises it to ~5.015 MB).

**Guardrail:** `fetch_wind_block()` returns `None` for any file that is not
point-major. `_get_wind_texts()` in the backend logs a warning and sets a
sentinel value so no full-file download is ever triggered for a default
feature; wind fields remain `None` for that run.

**Cache sharing:** the wind block texts are cached by run stamp on the
backend instance. When the lazy hourly fetch runs for the same run, it
reuses the cached texts without a second download; when no cache hit exists
(e.g. hourly fetch before the first daily refresh), all `HOURLY_REQUIRED_PARAMS`
are fetched as before (pre-#60 behaviour).

The decisions above — daily stays default, hourly stays opt-in, every
request stays conditional, parsing stays in the executor — are unchanged.
The wind block fetches are guarded by the same point-major detection that
the hourly fetch uses (Revision 1); adding a non-point-major wind file in a
future run would only suppress wind fields, never trigger a full download.

## Revision 4 (2026-08-28, issue #55)

**Three additional point-major files join the hourly minimum set.** The files
`rp0003i0` (3-hour precipitation probability, integer %), `zprfr0hs` (zero-degree
level, m) and `gre000h0` (global radiation, W/m²) are all point-major (measured
2026-08-28: ~5 KB per point block). They are fetched whenever the hourly opt-in
is on — no per-entity gating, because each point block costs the same order as
the existing point-major files (symbol, precipitation, wind).

**Revised budget** (hourly opt-in, default horizon): the point-major group grows
from 5 to 8 files, adding ~15 KB per refresh of the point-major tier (~5 KB each).
Total point-major cost per run: **~40 KB** instead of ~25 KB — still negligible.
The date-major temperature file and the near/far tier schedule are unchanged.

**New hourly fields** exposed by the weather entity and the `HourlyForecast` model:
- `precipitation_probability` (B7): the 3-hour rolling probability ending at the
  forecast hour, mapped to the standard HA `precipitation_probability` forecast key.
- `zero_degree_level` (B8): m above sea level; additionally exposed as a sensor
  showing the current hour's value (snow-line material; hourly opt-in required).
- `radiation` (B10): global radiation (W/m²); hourly forecast attribute only.

The decisions above — daily stays default, hourly stays opt-in, every request
stays conditional, parsing stays in the executor — are unchanged.

## Revision 5 (2026-09-17, issue #112)

**Daily precipitation probability on by default.** `DailyForecast.precipitation_probability`
existed in the model and the weather entity already mapped it to the standard HA
`precipitation_probability` daily key, but nothing populated it — MeteoSwiss
publishes **no daily probability parameter** (verified against all 32 rows of
`ogd-local-forecasting_meta_parameters.csv`: the only probability is the hourly
`rp0003i0`, "probability of precipitation during 3 hours", integer %). The field
is therefore **derived** from that hourly block, the same way the daily wind
fields are derived from the hourly wind blocks (Revision 3):

| field | meaning |
|---|---|
| `precipitation_probability` | maximum of the point's `rp0003i0` 3-hour probabilities whose window end falls in the **local calendar day** (Europe/Zurich, the boundary the daily `p`-variants and `aggregate_daily_wind` use) |

The max of P(rain in window_i) is a lower bound for P(rain at any time of the
day) — the conservative and common "chance of rain today" approximation. A day
with no rows in the block stays `None`; the file starts at 21:00 UTC of the
previous day, so the last day may be aggregated over a partial set of hours.

**Cost per run:** one point-major block fetch at ~5 KB via the #50 Range
strategy, added to the default daily refresh (~5 MB total) next to the three
wind blocks — negligible, well inside the budget for a default feature.

**Guardrail:** `fetch_point_block()` (the renamed, now generic
`fetch_wind_block`) returns `None` for any file that is not point-major; a
missing `rp0003i0` asset (it publishes last, like the wind files) or a
connection error degrades the field to `None`. The full 30 MB download is never
triggered for a default feature, and the daily refresh still succeeds — the same
"never crash the default daily refresh" contract as the wind guardrail.

**Cache sharing:** the `rp0003i0` block text is cached by run stamp on the
backend, so when the lazy hourly fetch runs for the same run it reuses the block
instead of downloading it again (`rp0003i0` is already in the hourly minimum set
since Revision 4) — the same pattern as the wind cache.

The decisions above — daily stays default, hourly stays opt-in, every request
stays conditional, parsing stays in the executor — are unchanged.

(This is ADR-0002's fifth revision. Issue #112 anticipated a "revision 6" on the
assumption that a zero-degree daily fold had already landed as revision 5; that
change had not, so daily precipitation probability takes the revision-5 slot.)

## Revision 6 (2026-09-17, issue #107)

**The zero-degree block joins the daily refresh.** `zprfr0hs` is the only
zero-degree parameter MeteoSwiss publishes and it exists only at hourly
resolution, so under Revision 4 the zero-degree sensor could show a value
only when the hourly opt-in was on *and* something had already subscribed
to the hourly forecast *and* that subscription had happened before the
coordinator's hourly tick — a race with an unrelated consumer, permanently
`unknown` for everyone else. The file is point-major (docs/ogd.md, row
order), so its per-point block is the same ~5 KB the Revision 3 wind blocks
cost.

**Decision:** the daily refresh fetches the point-major blocks of
`DAILY_BLOCK_PARAMS` — the three wind files of Revision 3, the `rp0003i0`
probability block of Revision 5 and `zprfr0hs` — through one per-file path
(`_get_block_texts()`, replacing the separate wind and probability fetchers).
The backend returns a `DailyBundle`: the 9-day daily forecast plus the
zero-degree level by forecast hour. The coordinator carries that map in its payload, and the
zero-degree sensor reads the current hour from it — no hourly opt-in, no
card, no `get_forecasts` call. The sensor also re-evaluates at the top of
every hour so it advances without waiting for the next coordinator tick.

**Cost per run:** one more ~5 KB block plus its verification probe on the
default daily refresh: **~25 KB** of blocks (five files) instead of ~20 KB, on
top of the ~5 MB daily files. Still negligible.

**Guardrail, now per file:** a block that is not point-major, not yet
published for the run or unreachable is skipped with a warning and only its
own fields degrade to `None` — the daily wind no longer disappears because
the probability or zero-degree file had a bad day, and vice versa. The full 30 MB download
is still never triggered for a default feature.

**Cache sharing, unchanged in spirit:** the block texts are cached by run
stamp on the backend; when the hourly opt-in is on, the point-major tier
folds the cached zero-degree block in for the same run instead of fetching
the file a second time (the Revision 3 and 5 contract, extended to the
fourth block). The hourly forecast keeps sourcing its per-hour `zero_degree_level`
from the bulk parse, so the weather entity's hourly attribute is unchanged.

The decisions above — daily stays default, hourly stays opt-in, every request
stays conditional, parsing stays in the executor — are unchanged.

## Amendment 2026-12-30 (#318)

**Diffuse radiation joins the hourly point-major group.** `ods000h0` has the
same layout, size and point blocks as `gre000h0` (docs/ogd.md, *Radiation*).
Together they are what a tilted roof or a facade needs; global radiation alone
only allows an estimate.

- Fetched only with the hourly opt-in, in the point-major group next to
  `gre000h0`, with the same canary, cache and per-run block. No option of its
  own: one more block costs ~5 KB per refresh.
- **Optional** (`HOURLY_OPTIONAL_PARAMS`): it does not decide whether a run is
  complete, and a file that is missing, unreachable or without a row for the
  point leaves `diffuse_radiation` out of the entries and changes nothing else.
  It climbs the escalation ladder of ADR-0008 like every other block.
- New attribute of the hourly forecast entries: `diffuse_radiation` (W/m²), left
  out when unknown.

Decided by: owner.
