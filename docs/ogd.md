# MeteoSwiss open data: what the integration reads

Measured facts about the upstream files, recorded so that nobody (human or
agent) has to rediscover them. Verified on 2026-08-26 unless noted. The
authoritative documentation is https://opendatadocs.meteoswiss.ch — when
this file and the docs disagree, the docs win and this file gets a PR.

## Access

- **Catalogue:** STAC API at `https://data.geo.admin.ch/api/stac/v1/`.
  One collection per dataset; `GET /collections/<id>/items` lists items,
  each with `assets` whose `href` is a plain HTTPS URL.
- **Files:** `https://data.geo.admin.ch/<collection>/...`, no API key, no
  registration, CORS irrelevant (we fetch server-side). Served from S3:
  `ETag`, `Last-Modified`, `Accept-Ranges: bytes`, `Cache-Control:
  max-age=10, public` on the station files.
- **Licence:** CC BY 4.0. Attribution `"Source: MeteoSwiss"` is required on
  every entity. Terms: https://opendatadocs.meteoswiss.ch/general/terms-of-use
- **Fair use:** swisstopo may throttle clients that "strain geo.admin.ch to
  a disproportionately wide extent". ADR-0002 exists because of this.
- **Changes** are announced at https://opendatadocs.meteoswiss.ch/changelog.
  Roadmap (https://opendatadocs.meteoswiss.ch/general/roadmap): an OGC
  Features API with per-point local-forecast queries is announced as a beta
  for the end of 2026. Until then, everything below is bulk files.

Encoding differs per dataset: station CSVs are **Windows-1252**, local
forecast CSVs are **Latin-1 (ISO-8859-1)**. Separator is `;` everywhere.

## A1 — SwissMetNet automatic weather stations (`ch.meteoschweiz.ogd-smn`)

Current conditions. ~160 stations with the full parameter set.

### Metadata (three CSVs, download once, cache)

- `https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_stations.csv`
  Header (verified):
  `station_abbr;station_name;station_canton;station_wigos_id;station_type_de;…;station_dataowner;station_data_since;station_height_masl;station_height_barometer_masl;station_coordinates_lv95_east;station_coordinates_lv95_north;station_coordinates_wgs84_lat;station_coordinates_wgs84_lon;station_exposition_*;station_url_*`
  Example row: `ABO;Adelboden;BE;0-20000-0-06735;…;1321.0;1326.0;2609372.0;1148939.0;46.491703;7.560703;…`
- `…/ogd-smn_meta_parameters.csv` — parameter code, description (de/fr/it/en),
  unit, decimals, interval.
- `…/ogd-smn_meta_datainventory.csv` — which station measures which
  parameter since when.

Nearest-station selection: haversine over `station_coordinates_wgs84_*`,
filtered to stations that actually carry the needed parameters
(datainventory). Not every station has every column (e.g. no pressure at
some precipitation-only sites; collection `ch.meteoschweiz.ogd-smn-precip`
is a separate, precipitation-only network).

### Per-station files (STAC item id = lowercase abbreviation, e.g. `ber`)

`https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/<abbr>/ogd-smn_<abbr>_<granularity>_<window>.csv`

| granularity | meaning | files |
|---|---|---|
| `t` | 10-minute values | `_t_now.csv` (recent, **the one to poll**), `_t_historical_<decade>.csv` |
| `h` | hourly | `_h_now.csv`, `_h_recent.csv`, `_h_historical_<decade>.csv` |
| `d` | daily | `_d_recent.csv`, `_d_historical.csv` |
| `m` | monthly | `_m.csv` |

Verified for BER: `ogd-smn_ber_t_now.csv` is **17.6 KB**, refreshed about
every 10 minutes (docs say the `now` file may lag up to ~20 min), header:

```
station_abbr;reference_timestamp;tre200s0;tre005s0;tresurs0;xchills0;ure200s0;tde200s0;pva200s0;prestas0;pp0qnhs0;pp0qffs0;ppz850s0;ppz700s0;fkl010z1;fve010z0;fkl010z0;dkl010z0;wcc006s0;fu3010z0;fkl010z3;fu3010z1;fu3010z3;rre150z0;htoauts0;gre000z0;ods000z0;oli000z0;olo000z0;osr000z0;sre000z0;tso005s0;tso010s0;tso020s0
BER;26.08.2026 00:00;18;16.8;16.9;18;93.4;16.9;19.3;951.9;1016.9;1015.1;;;1.3;0.9;0.9;20;;3.2;1.3;4.7;4.7;0;0;0;;375;;;0;20.7;21.2;21.3
```

- `reference_timestamp` is `dd.mm.yyyy HH:MM` in **UTC**.
- Empty field = not measured / missing. The latest row is the last line;
  take the last row whose needed fields are non-empty.
- Codes the integration cares about (10-minute values):

| code | meaning | unit |
|---|---|---|
| `tre200s0` | air temperature 2 m | °C |
| `ure200s0` | relative humidity 2 m | % |
| `tde200s0` | dew point 2 m | °C |
| `prestas0` | pressure at station level (QFE) | hPa |
| `pp0qffs0` | pressure reduced to sea level (QFF) | hPa |
| `pp0qnhs0` | pressure reduced to sea level (QNH) | hPa |
| `dkl010z0` | wind direction, 10-min mean | ° |
| `fu3010z0` | wind speed, 10-min mean | km/h |
| `fu3010z1` | gust peak (1 s) | km/h |
| `fkl010z0` / `fkl010z1` | the same in m/s | m/s |
| `rre150z0` | precipitation, 10-min total | mm |
| `sre000z0` | sunshine duration, 10-min total | min |
| `gre000z0` | global radiation, 10-min mean | W/m² |
| `tso005s0` … | soil temperature at 5/10/20 cm | °C |

The legacy all-station snapshot
`https://data.geo.admin.ch/ch.meteoschweiz.messwerte-aktuell/VQHA80.csv`
(used by the app-API integrations) still exists but is **not** used here:
per-station `_t_now.csv` files are the documented OGD path.

### History files (measured 2026-08-28, station BER) — for the backfill (#51)

The STAC item of a station lists, next to `_t_now.csv`:

| file | content | size (BER) | updated |
|---|---|---|---|
| `ogd-smn_ber_h_now.csv` | hourly values, today | 1.5 KB | hourly |
| `ogd-smn_ber_h_recent.csv` | hourly values, 1 January of this year → yesterday 23:00 | 829 KB (5,736 rows) | daily, ~02:15 UTC |
| `ogd-smn_ber_h_historical_2020-2029.csv` | hourly values 2020-01-01 → 2025-12-31 | 7.6 MB | yearly (February) |
| `…_h_historical_2010-2019.csv` … `_1980-1989.csv` | one file per decade | 12.5 MB (2010s) | yearly |
| `ogd-smn_ber_d_recent.csv` / `_d_historical.csv` | daily values | 40 KB | daily |
| `ogd-smn_ber_t_recent.csv` / `_t_historical_<decade>.csv` | 10-minute values | — | daily / yearly |

Hourly header (verified):
`station_abbr;reference_timestamp;tre200h0;tre200hn;tre200hx;tre005h0;tre005hn;ure200h0;pva200h0;tde200h0;prestah0;pp0qffh0;pp0qnhh0;ppz700h0;ppz850h0;fkl010h1;dkl010h0;fkl010h0;fu3010h0;fu3010h1;fkl010h3;fu3010h3;wcc006h0;fve010h0;rre150h0;htoauths;gre000h0;oli000h0;olo000h0;osr000h0;ods000h0;sre000h0;…`
— the hourly **mean, min and max** of temperature (`tre200h0`/`hn`/`hx`)
are exactly what Home Assistant's long-term statistics store per hour.
`reference_timestamp` is `dd.mm.yyyy HH:MM` UTC, encoding Windows-1252,
`;`-separated, not gzip-encoded. A full backfill of one station is
`_h_recent` plus the decade files (8–13 MB each; 1980 onwards ≈ 45 MB,
one-off); `_h_recent` alone covers the current year.

## A2 — Precipitation stations (`ch.meteoschweiz.ogd-smn-precip`) — measured 2026-08-28

The rain-only network next to SwissMetNet: **141 automatic precipitation
stations** (`station_type_en` "Automatic precipitation stations"), meta
CSVs with the same columns as A1 (`…/ogd-smn-precip_meta_stations.csv`,
134 KB, with WGS84 coordinates and height; `_meta_parameters.csv`;
`_meta_datainventory.csv`). Parameters: `rre150z0` (10-minute sum),
`rre150h0`, `rre150d0` (6–6 UTC), `rka150d0` (0–0 UTC), `rre150m0`,
`rre150y0`.

Per-station files follow the A1 pattern:
`…/ogd-smn-precip/<abbr>/ogd-smn-precip_<abbr>_t_now.csv` — verified ABE:
1.2 KB, header `station_abbr;reference_timestamp;rre150z0`, 10-minute rows
since 00:00 UTC, the 07:30 row present at 07:48 (~15 min lag) — plus
`_t_recent`, `_t_historical_<decade>`, `_h_*`, `_d_*`, `_m`, `_y`.
Encoding Windows-1252.

Density: the nearest precipitation stations to Köniz (3098) are Belp
7.2 km, Laupen 13.3 km, Kiesen 16.7 km, next to the full SwissMetNet
station BER. This is the dataset behind the optional second
"precipitation station" (ADR-0006, #56).

## E4 — Local forecast (`ch.meteoschweiz.ogd-local-forecasting`)

The forecast the MeteoSwiss app shows, for ~5,627 points, 9 days, refreshed
**every hour**. This is the dataset ADR-0002 is about.

### Points (metadata, download once, cache)

`https://data.geo.admin.ch/ch.meteoschweiz.ogd-local-forecasting/ogd-local-forecasting_meta_point.csv`

Header (verified):
`point_id;point_type_id;station_abbr;postal_code;point_name;point_type_de;point_type_fr;point_type_it;point_type_en;point_height_masl;point_coordinates_lv95_east;point_coordinates_lv95_north;point_coordinates_wgs84_lat;point_coordinates_wgs84_lon`

| `point_type_id` | what | `point_id` scheme |
|---|---|---|
| 1 | weather station | numeric station id, `station_abbr` filled |
| 2 | postal code centre | **`PLZ * 100 + n`**, e.g. `309800` = 3098 Köniz, `309801` = 3098 Schliern b. Köniz |
| 3 | mountain point of interest | numeric |

**Only `(point_id, point_type_id)` is unique.** A postal code can have
several points (`n` = 00, 01, …); default to `n = 00` and let the config
flow offer the others.

Parameters metadata:
`…/ogd-local-forecasting_meta_parameters.csv` (code, description, unit).
Read it rather than hard-coding descriptions.

### Data files

One CSV **per parameter per hourly run**, each containing **all points**:

```
https://data.geo.admin.ch/ch.meteoschweiz.ogd-local-forecasting/<YYYYMMDD>-ch/vnut12.lssw.<YYYYMMDDHHMM>.<param>.csv
```

e.g. `…/20260826-ch/vnut12.lssw.202608262000.tre200h0.csv`. The run
timestamp is UTC. The STAC items listing (`/collections/ch.meteoschweiz.ogd-local-forecasting/items`)
held 2,208 assets = 69 runs × 32 files on 2026-08-26, i.e. about three
days of runs; take the **newest run that has all the files you need**
(files of one run land over a few minutes, `Last-Modified` differs by
parameter).

Header: `point_id;point_type_id;Date;<param>` — `Date` is `YYYYMMDDHHMM`
UTC. Example rows for temperature, hourly:

```
point_id;point_type_id;Date;tre200h0
1;1;202608252100;11.5
309800;2;202608252100;19.0
```

### Measured sizes and layout (run `202608262000`, from a Raspberry Pi 5)

| file | size | rows |
|---|---|---|
| `tre200h0` temperature, hourly | 32.5 MB | 1,237,940 |
| `rre150h0` precipitation, hourly | 31.3 MB | |
| `jww003i0` weather symbol, hourly | 29.8 MB | |
| `fu3010h0` wind speed, hourly | 31.4 MB | |
| `fu3010h1` gust, hourly | 32.3 MB | |
| `dkl010h0` wind direction, hourly | 31.1 MB | |
| `sre000h0` sunshine, hourly | 29.4 MB | |
| `nprohihs` high clouds, hourly | 32.5 MB | |
| `tre200dx` / `tre200dn` daily max / min temperature (UTC day, **stations only**) | 0.21 MB | 8,352 = 928 type-1 points × 9 days; **no type 2/3 rows** |
| `rka150d0` daily precipitation (UTC day, **stations only**) | 0.20 MB | stations only, as above |
| `tre200px` / `tre200pn` daily max / min temperature (**local day, all points**) | 1.33 MB | 50,670 = 8,352 type 1 + 36,639 type 2 + 5,679 type 3 |
| `rka150p0` daily precipitation (**local day, all points**) | 1.29 MB | all point types, as above |
| `jp2000d0` daily weather symbol (all points) | 1.2 MB | 50,670 = types 1 + 2 + 3 |

**The integration fetches the `p`-variants, not the `d`/`0`-variants.**
Measured on run `202608271100` (2026-08-27): `tre200dx`/`tre200dn`/`rka150d0`
contain **only** station points (`point_type_id=1`). The config-flow default is
a postal-code centre (`point_type_id=2`), which has **no rows at all** in those
files, so a daily forecast built from them silently has `temp_max=temp_min=
precipitation=None` (issue #34). The `p`-variants are aggregated over the
**local calendar day** (00:00–24:00 local, the boundary the MeteoSwiss app uses)
and are the only daily files that carry non-station points. On the 8,352 station
rows present in both files of a pair, `tre200dx` and `tre200px` agree on 97.3 %
of values — the same quantity on a better day boundary. Live `309800;2` values
on 2026-08-27: `tre200px=29.1`, `tre200pn=16.7`, `rka150p0=0.1`, `jp2000d0=2`.

- Download of a 32 MB file: 0.3 s on a fibre connection; naive Python
  split-parse: 1.8 s on a Pi 5. Parse in the executor.
- 220 hourly timestamps per point = 9 days + a few hours.
- Daily files are cheap; hourly files are the whole budget. See ADR-0002.

#### Row order — two layouts (measured 2026-08-28 run `202608280400`; cloud files re-measured 2026-09-01 run `202609010800`)

An earlier note here claimed rows are always sorted by `Date`, so a `Range`
request "cannot help". That is true for only a minority of the 16 hourly
files. Sampling rows at fixed byte offsets across each file shows two layouts:

| layout | sort key | files |
|---|---|---|
| **date-major** (all points per hour block, ~150 KB/h) | `Date`, then a fixed point order | `tre200h0`, `treq10h0`, `treq90h0`; `zprfr0hs` since at least 2026-09-16 (see below) |
| **point-major** (one point's ~220 rows contiguous, ~5 KB) | `(point_type_id, point_id, Date)` — ends with type-3 rows | `rre150h0`, `rre003i0`, `rp0003i0`, `fu3010h0`, `fu3010h1`, `dkl010h0`, `gre000h0`, `ods000h0`, `sre000h0` (and `zprfr0hs` until some day between 2026-08-28 and 2026-09-16) |
| **point-major, id-sorted** (types mixed) | `(point_id, Date)` | `jww003i0` (`834;3` at 3 MB, `5025;1` at 6 MB); `nprohihs`, `npromths`, `nprolohs` since 2026-08-31 (see below) |

**Sort order of the id (measured 2026-12-30, issue #316).** The tables above
say `point_id`, but the order differs per file. In `rre150h0`, run
`202612300800` (5819 point blocks), the `point_major` file sorts the id **as
text** within type 1 (1120 points: `…, 10239, 1024, …, 10299, 103, …`) and
type 3 (628 points: `1007, 1008, …, 1169, 213, …, 900`); type 2 (4071 postal
codes, all the same length) is the same in both orders. `jww003i0` (id-sorted)
sorts the id **as a number**. Upstream re-sorts without notice, so the client
tries the numeric order and then the text order and accepts a block only if
the row before it belongs to another point. In an id-sorted file an id can
exist in several types in adjacent blocks (89 ids of the point list; id 464 is
type 1 and type 3), so only the rows of the demanded `(type, id)` are taken.

**Cloud-layer unit change (issue #97):** `nprohihs`, `npromths`, `nprolohs`
changed from **percent (0–100)** to **fraction (0–1, two decimal places)**
between the runs of 2026-08-27 and 2026-08-31. The change was not announced;
`ogd-local-forecasting_meta_parameters.csv` declares the unit as `-`. The
integration applies a per-file heuristic: if `max(values for point) ≤ 1.0`
the file is fraction-encoded and is multiplied by 100 before storage, so Home
Assistant always receives percent values. A file with any value > 1.0 is
already in percent and is left unchanged.

**Cloud-layer row-order change (issues #97/#100):** the same silent 2026-08-31
change also re-sorted the three cloud files from date-major to point-major
(id-sorted, `jww003i0` style). The runtime layout detection absorbed it, but
these files have now demonstrably flipped layout once, so the weekly smoke
test accepts **either** layout for them (failing only on "other") and prints
the observed layout instead of pinning one.

**Zero-degree row-order change (issue #116):** `zprfr0hs` was point-major on
2026-08-28 and is date-major in every run sampled from 2026-09-16 on. Like the
cloud files, the change was not announced and MeteoSwiss documents no row
order at all, so no layout is ever assumed: the fetch ladder
(`ogd/hourly/`, `fetch_series`, ADR-0008) detects it per fetch and climbs to
a bigger read when a cheap one cannot prove it delivered every row.

**A date-major file is addressable per row (measured 2026-09-18, runs
`202609180500`/`0600`, point 309800;2):** every hour block lists the same
points in the same order, so the point sits at the same row index in every
block (2832 for Köniz in `zprfr0hs`, `tre200h0` and `tre200px`). The index is
per file, not global — `tre200h0` carries 5629 points per block, `zprfr0hs` and
`tre200px` 5632. `zprfr0hs` blocks are all exactly 148 428 bytes (integer
values of equal width); `tre200h0` blocks vary by about ±60 bytes, so a
position extrapolated from the file start drifts by kilobytes over a day and
each found row must re-anchor the next prediction. Live cost for a 48 h window
of `zprfr0hs`: 63 requests / 307 KB cold, 61 requests / 113 KB with the
remembered position, instead of a 1.5–4 MB prefix or the 33 MB file.

**In winter `zprfr0hs` blocks vary in size too (measured 2026-11-25, runs
`202611251100`/`1200`, issue #281):** the file is still date-major, but it now
carries **5821 points** per block, and once the zero-degree level drops below
1000 m the values mix 4, 3 and occasionally 2 digits. Block sizes then vary
per hour and per run: 153 341 bytes when every value has 4 digits, down to
~149 000 bytes on hours with ~4000 three-digit values (run `202611251100`:
153 071 B at `202611242100`, 150 930 B at `202611260600`, 148 978 B at
`202611271700`). The point's offset inside its block moves with it (Köniz:
77 750 B at `202611251500`, 75 589 B at `202611271700`). Between two runs of the same day the offsets of the
early blocks stay within tens of bytes (`202611251200` starts 35 B later in
run `1200` than in `1100`). The file is 33.5 MB.
A row position extrapolated across ~80 such blocks with one block size misses
by tens of KB, so the fetch predicts a remembered window from the rows found
next to it on the last refresh, not from one running block estimate. Offline
cost against the full file of run `202611251200`, window from 12:00 UTC:
48 h 64 requests / 352 KB cold, 50 requests / 188 KB with the remembered
position; 90 h (two windows) 117 / 566 KB cold, 94 / 393 KB remembered. All
at level 1.

**The daily files are date-major too:** `tre200px` has nine day blocks of 5632
rows (~148 KB each, ±100 bytes) with the point at a fixed row index. The four
daily files are therefore row-addressed at a **one-day step** (`Date` stamped
`YYYYMMDD0000`) exactly like the hourly ones: the whole nine-day run of one
point is 36 row reads well under 100 KB, instead of ~5.3 MB of full downloads
per changed run (the largest regular cost of a default installation, issue
#122). With only nine day blocks the probes of the layout classifier see
repeated rather than strictly increasing dates, so the classifier accepts a
non-decreasing date order as date-major once the point-major orders are ruled
out; addressing falls back to the whole file if it cannot prove all nine days.

**Run discovery:** the items listing is ~620 KB, `Cache-Control: max-age=600`,
no `ETag`. The single day item (`/items/<yyyymmdd>-ch`) is ~80 KB, carries an
`ETag` and answers `If-None-Match` with 304. A `HEAD` on a run's asset answers
200 when published and **403** when not.

- The origin is **CloudFront over S3**. `Range` is answered with 206 and
  `Accept-Ranges: bytes`; `If-None-Match` **plus** `Range` answers 304 when
  unchanged; `If-Range` with a matching ETag answers 206, a mismatch 200 with
  the full body. **No gzip** on the 30 MB files (small files like `meta_point`
  do arrive gzip-encoded). `Cache-Control: max-age=7200`. S3 does not serve
  multi-range requests.
- Date-major files of one UTC day all start at **21:00 UTC of the previous
  day** (they carry past hours), so byte offsets are stable across a day's
  runs.

**How the integration uses this (issue #50, `ogd/hourly/`):** it classifies
each file's layout at runtime from offset probes, then

- **point-major →** binary-searches the point's contiguous block by byte
  offset and fetches it with one `Range` GET (~5 KB); the block offset is
  cached per file and re-verified with a single probe on the next run;
- **date-major →** row-addresses the demanded hours (the ADR-0008 fetch
  ladder, levels 0–4 in the diagnostics), not a fixed byte prefix;
- **anything unrecognised →** downloads the whole file and logs a warning.

See ADR-0008 for the ladder and ADR-0002 for the budget.

**The detected layout, not the static group, drives both fetch and schedule
(issue #153).** Because a file can flip layout without notice (`zprfr0hs` is
date-major since 2026-09-16 yet still listed in the point-major group), the fetch
ladder decides about chunking from the layout it *detects*: a date-major demand
that would overrun the request cap — a long horizon, or a whole run with too many
hour blocks — is row-addressed in consecutive cap-sized windows (the #143 far-tail
mechanism) rather than falling to a prefix or the ~30 MB file. The coordinator's
hourly refresher likewise groups each demanded file by its last detected layout
(`FileHint`), so a re-sorted file rides the date-major near/far cadence (near
window on a changed canary, far remainder at most every `HOURLY_FAR_MAX_AGE`)
instead of being re-fetched whole on every changed run. A file with no hint yet
keeps its static assignment until a fetch classifies it.

**Shared request-concurrency limit (issue #132, measured 2026-09-19):** a cold
refresh with the hourly option and the cloud/percentile layers on fetches ~19
files, each row-addressed with several byte-range probes under one
`asyncio.gather` — **about 800 requests in ~2 s** against `data.geo.admin.ch`
(daily files 115, daily blocks 211, hourly date-major group 311, hourly
point-major group 159). The byte volume is small (~2.7 MB), but the *burst* is
not: the terms of use name access frequency as well as volume, and swisstopo
may throttle a client that strains the service. One `asyncio.Semaphore` per Home
Assistant instance (built in `_build_backend`, `__init__.py`) is shared by all
files of all config entries, so any number of entries together stays at
`OGD_MAX_CONCURRENT_REQUESTS`. It caps the requests in
flight to that value (6, `ogd/const.py`), turning the burst
into a steady trickle — a cold refresh then takes ~10–20 s instead of ~2 s. The
limit is *across* files; the per-file request cap (`SERIES_REQUEST_CAP`, 96) is
unchanged. Setup blocks on the first forecast refresh only without a usable
snapshot (first setup, unreadable file, another point or other hourly options,
a run older than 24 h); with one, the refresh runs in the background
(ADR-0008 amendment 2026-12-04).

#### Change rhythm across runs (measured 2026-08-27, all 24 runs, `tre200h0`)

A new file is published every hour, but the content of one point moves in
rhythms tied to the model cycles behind it. Consecutive runs compared for
the postal-code point `309800` and the station point `1` (same picture):

| forecast range | changes at (UTC run hour) | rhythm |
|---|---|---|
| today + tomorrow (d0–d1) | 02, 05, 08, 11, 14, 17, 20, 23 (small d0-only touches at 06, 15, 18, 19) | every 3 h — ICON-CH1 cycles (00/03/06/…) landing ~2 h later |
| days 2–5 | 04, 10, 16, 22, and again 05, 11, 17, 23 | every 6 h — ICON-CH2 cycles (00/06/12/18) landing ~4 h later, refined by the next CH1 run |
| days 6–9 | 05, 08, 11, 17, 20, 23 | with the runs above |
| past hours (the file starts at 21:00 UTC of the previous day) | never | — |

The runs at 01, 03, 07, 09, 12 and 13 UTC changed **nothing** for either
point. Fetching the near term at 02/05/08/…/23 UTC and the far range at
05/11/17/23 UTC catches every observed change with 8 near and 4 far
fetches per day; fetching every run wastes 6 of 24 downloads outright.
This was the basis of the tiered refresh (ADR-0002, revision 2; #54).

**Superseded by a second measurement (2026-09-20, `tre200h0` and `fu3010h0`,
point 309800;2, runs 06:00 and 07:00 UTC):** the 07:00 run, one of the six that
"changed nothing" above, moved every one of the next six hours — temperature by
up to 1.3 °C (07 h: 13.3 → 12.0 °C, 08 h: 15.5 → 16.3 °C), wind speed by up to
1.2 km/h. MeteoSwiss adjusts the near term about every hour. A timetable
derived from one day is therefore not a contract; the refresh is decided by a
canary read per run instead (ADR-0008 section 3, #125), and with the hourly
option on that means roughly one refresh per hour.

**No longer the refresh trigger (issue #125, ADR-0008 section 3, owner
decision 2).** These landing hours were measured once, on a single day, for one
parameter — not a contract. The integration no longer decides what to refresh
from that timetable: on every new run it reads a **canary** (the point's next
few hours of one representative file per group, a few KB with the remembered
byte positions above) and compares it with what it already holds. Equal values
keep the stored series and re-stamp it to the run; different values, or a canary
that cannot be read, refresh the group. The landing-hour sets
(`HOURLY_NEAR_RUN_HOURS`/`HOURLY_FAR_RUN_HOURS`) are gone; only the max-age
fallbacks remain, and only as a backstop that forces a refresh so a canary blind
spot can never let a series go stale unbounded. The same idea gates the daily
files (the representative `tre200px` maxima) so an unchanged run does not
re-download them. `tests/test_const.py` asserts the landing-hour sets no longer
exist.

### Parameter codes (from the docs; confirm against the meta CSV)

| hourly | meaning |
|---|---|
| `tre200h0` | temperature 2 m; `treq10h0` / `treq90h0` = 10 % / 90 % percentile |
| `rre150h0` | precipitation sum; `rreq10h0` / `rreq90h0` percentiles |
| `rre003i0`, `rp0003i0` | precipitation over a 3-hour interval and its probability. **Measured 2026-08-28:** `rp0003i0` has a row for **every hour** (217 rows per point, integer %, e.g. `0,0,0,2,6,18,41,57`), so it is a rolling 3-hour window; the meta description says only "during 3 hours", the sibling `jww003i0` says "preceding 3 hours" — treat the value as the window **ending** at `Date` unless the docs say otherwise |
| `jww003i0` | **weather symbol** (MeteoSwiss icon code, day/night variants) |
| `fu3010h0` | wind speed km/h; `fu3010h1` gust; `fu3q10h0` / `fu3q90h0` wind-speed 10 % / 90 % percentiles; `fu3q10h1` / `fu3q90h1` gust 10 % / 90 % percentiles |
| `dkl010h0` | wind direction ° |
| `sre000h0` | sunshine duration, minutes per hour (0–60); daily block since ADR-0010 |
| `gre000h0`, `ods000h0` | global / diffuse radiation |
| `nprohihs`, `npromths`, `nprolohs` | high / mid / low cloud cover (%; fraction 0–1 since 2026-08-31, scaled ×100 by the integration — issue #97) |
| `zprfr0hs` | zero-degree level |

| daily | meaning |
|---|---|
| `tre200px` / `tre200pn` | max / min temperature, **local calendar day (00:00–24:00 local), all point types** — the ones the integration fetches |
| `rka150p0` | precipitation total, **local calendar day, all point types** — the one the integration fetches |
| `tre200dx` / `tre200dn` | max / min temperature, **UTC day, stations only** — do **not** use for postal-code points (issue #34) |
| `rka150d0` | precipitation total, **UTC day (0 UTC – 0 UTC), stations only** — do **not** use for postal-code points (issue #34) |
| `jp2000d0` | **daily weather symbol** (all point types) |
| `rreq10p0` / `rreq90p0` | 10 % / 90 % quantile of the **daily precipitation amount** (mm), local day, all point types — these are quantiles of the *amount*, **not** a probability, and the integration does not use them (issue #112) |

**No daily probability parameter exists.** Verified 2026-09-17 against all 32
rows of `ogd-local-forecasting_meta_parameters.csv`: the only probability
MeteoSwiss publishes is the hourly `rp0003i0` ("probability of precipitation
during 3 hours", integer %). The daily `precipitation_probability` the weather
entity exposes is therefore **derived**, not read from a daily file: it is the
**maximum** of the point's `rp0003i0` 3-hour probabilities whose window end (see
`rp0003i0` below and the `Date` column) falls in that **local calendar day**
(`Europe/Zurich`, the boundary the daily `p`-variants and the wind aggregation
use). The max of P(rain in a 3-hour window) is a lower bound for P(rain at any
time of the day) — the conservative "chance of rain today" figure. A day with no
rows in the block stays `None` (issue #112, ADR-0002 revision 5). This is folded
into the default daily refresh via one ~5 KB point-major block fetch, next to the
wind blocks.

**Trap (issue #34):** the `p`-suffix on `tre200px`/`tre200pn` and the `p0` on
`rka150p0` are *not* percentiles/probabilities — the official
`ogd-local-forecasting_meta_parameters.csv` descriptions are "daily maximum /
minimum / total 00:00 – 24:00 local time". They are the same quantity as the
`d`/`0`-variants on the local-day boundary, and — unlike the `d`/`0` files —
they cover every point type. The `d`/`0` daily files are **station-only**, so
using them for the default postal-code point yields no temperatures at all.

### Radiation (`gre000h0`, `ods000h0`) — measured 2026-12-30 (issue #318)

Run `202612301000`, both files downloaded once:

- `ods000h0` ("Diffuse radiation; hourly mean", integer W/m²) is built like
  `gre000h0`: 30.4 MB, 5818 contiguous point blocks, ids sorted as **text**
  within each type, header `point_id;point_type_id;Date;ods000h0`, no other
  columns. One block is ~5 KB.
- Diffuse is never larger than global (57 000 values checked).
- **`Date` names the end of the hour**: the value is the mean of the hour
  before it. Compared with the radiation above the atmosphere at every 23rd
  point, 20 977 hours with light: read as the start of the hour, 2 329 of them
  have the sun below the horizon all hour and 3 537 are brighter than space.
  Read as the end, none are. The same test on `sre000h0` (10 268 hours with
  sunshine) gives 679 impossible hours for the start and 11 for the end.
- The hourly forecast entry keeps `Date` as its `datetime`, so a consumer takes
  `radiation` and `diffuse_radiation` as means of the hour **before** it.

### Sunshine duration (`sre000h0`) — measured 2026-10-19 (ADR-0010)

Run `202610190800`, full file downloaded once:

- 30.0 MB, **point-major**: 5818 points × 219 rows, each point's rows
  contiguous (~5 KB block), so it is fetched as a daily point block like the
  wind files, not as a date-major prefix.
- Header `point_id;point_type_id;Date;sre000h0`; integer **minutes of
  sunshine per hour**, 0–60; no empty cells in the whole file.
- First row 22:00 UTC of the previous day (local midnight), last row 219 h
  later: the current local day is complete, the last local day of the run is
  partial (1–2 rows) and gets no daily total.
- **No daily sunshine parameter exists**; the daily value is the sum over the
  local calendar day. Köniz (309800/2) totals from this run: 19.10. 203,
  20.10. 71, 21.10. 4, 22.10. 452, 23.10. 81, 24.10. 145, 25.10. 43 (25-hour
  DST day), 26.10. 318, 27.10. 528 min.
- **`Date` names the end of the hour** (settled 2026-12-30, see *Radiation*
  below; the first reading of 2026-10-19 could not tell). Daily totals are
  identical under both readings because the hours around midnight are 0. The
  integration stamps the hourly entry with `Date`, like every other hourly
  parameter.
- Type-3 point ids in the live file start at 435; the fixture
  `vnut12.lssw.202610190800.sre000h0.csv` keeps 48 real rows each of
  1/1, 309800/2 and 435/3.

The symbol codes must be mapped to Home Assistant conditions
(`sunny`, `partlycloudy`, `rainy`, `snowy`, `lightning-rainy`, …). The
mapping used by `Rudd-O/hamsclientfork` (MIT) is a usable reference for
the code list; verify against the app's icon set before trusting it.

## Pollen (`ch.meteoschweiz.ogd-pollen`) — measured 2026-08-28

The automatic pollen network: **15 stations**, abbreviations `P…` (PBE
Bern, PBS Basel, PBU Buchs SG, PCF La Chaux-de-Fonds, PDS Davos, PGE
Genève, PLO Locarno, PLS Lausanne, PLU Lugano, PLZ Luzern, PMU
Münsterlingen, PNE Neuchâtel, PPY Payerne, PSN Sion, PZH Zürich). Meta CSVs
in the A1 shape: `ogd-pollen_meta_stations.csv` (12.5 KB, WGS84
coordinates and height), `_meta_parameters.csv` (9 KB, names in
de/fr/it/en), `_meta_datainventory.csv` (20 KB).

**28 parameters = 7 taxa × 4 granularities.** Taxon prefixes: `kaalnu`
alder, `kabetu` birch, `kacory` hazel, `kafagu` beech, `kafrax` ash,
`kaquer` oak, `khpoac` grasses. Suffixes: `h0` hourly mean, `d0` daily
mean 6–6 UTC, `d1` daily mean 0–0 UTC, `y0` annual integral. Unit `No/m³`
(grains per cubic metre), integer.

Per-station files (STAC item id = lowercase abbreviation):
`…/ogd-pollen/<abbr>/ogd-pollen_<abbr>_h_now.csv` — verified PBE: 391
bytes, header
`station_abbr;reference_timestamp;kabetuh0;khpoach0;kaalnuh0;kacoryh0;kafaguh0;kafraxh0;kaquerh0`,
rows for today 00:00 → 07:00 UTC present at 07:48, so **hourly with about
one hour of lag** — plus `_h_recent.csv` (215 KB), `_h_historical_2020-2029.csv`,
`_d_recent.csv` (13 KB; the 6–6 UTC `d0` values fill in a day late, the
0–0 UTC `d1` values for yesterday are present), `_d_historical.csv`,
`_y.csv`. Encoding Windows-1252; timestamps `dd.mm.yyyy HH:MM` UTC. Daily
data since 1990, hourly since 2023 (datainventory).

Dataset behind the pollen platform (ADR-0005, #53).

## Adding the OGC Features backend

MeteoSwiss has announced a per-point OGC Features API (beta, "until the end of
2026" per its roadmap; no URL published yet, see #57). When it ships, swapping
it in stays contained: the entities never know which backend is behind the
coordinator. The seam is the `ForecastBackend` protocol in `ogd/backend.py`
and the factory hook `_backend_factory` in `__init__.py` (default
`BulkCsvBackend`, called with the shared `aiohttp.ClientSession`).

### The protocol

A backend implements three async methods (`ogd/backend.py`, `ForecastBackend`):

```python
async def fetch_daily(
    self,
    point: ForecastPoint,
    *,
    run: Run | None = None,
    hourly_horizon_days: int | None = None,
) -> DailyBundle: ...

async def fetch_hourly(
    self,
    point: ForecastPoint,
    *,
    horizon_days: int = HOURLY_HORIZON_FULL_RUN,
    params: tuple[str, ...] = HOURLY_REQUIRED_PARAMS,
    run: Run | None = None,
    window_start_override: datetime | None = None,
) -> list[HourlyForecast]: ...

async def fetch_hourly_canary(
    self,
    point: ForecastPoint,
    param: str,
    *,
    hours: int,
    run: Run | None = None,
) -> dict[datetime, float | int] | None: ...
```

- `fetch_daily` returns a `DailyBundle` (`ogd/models.py`): `daily`
  (the `list[DailyForecast]`), plus `zero_degree_level` and
  `sunshine_duration` as hour-keyed series the coordinator files in the
  forecast store, and `fetch_meta` (per-parameter provenance; empty when
  nothing was re-fetched, which makes the coordinator `confirm` the stored
  series instead of `put`ting it). The coordinator passes
  `hourly_horizon_days` only when the hourly option is on, so a backend can
  cover both needs with one download.
- `fetch_hourly` returns hourly rows for the demanded `params` over
  `horizon_days`; `window_start_override` moves the start of the window.
- `fetch_hourly_canary` cheaply reads the next `hours` hours of one `param`
  as `{hour: value}`; the coordinator compares it with the store to decide
  whether a group needs a refresh (ADR-0008). `None` or an empty result
  means "could not verify" and counts as changed.
- `run` is the `Run` the coordinator already discovered this tick. A backend
  that needs a run uses it; one that does not may ignore it.
- Raise `OgdConnectionError` / `OgdParseError` (`ogd/models.py`); the
  coordinator turns them into `UpdateFailed` and the repair issue.
- Optionally expose `layout_hint(param) -> FileLayout | None`; the
  coordinator reads it with `getattr`, so a backend without bulk files simply
  omits it.

### Steps

1. **New module** `ogd/ogc_features.py` with a class satisfying the protocol.
   Keep it in `ogd/` (pure Python, ADR-0001). `ForecastPoint` carries
   `(point_id, point_type_id)`, which identify the forecast row.
2. **Wire it up** by changing `_backend_factory`; a config-entry option is the
   natural gate while both backends coexist.
3. **Test it** with the `FakeBackend` pattern of `tests/test_backend_seam.py`.

### What the coordinator still does around the backend

`ForecastCoordinator._async_update_data` first calls
`latest_run_from_day_item` (`ogd/stac.py`, from `coordinator.py`) with the
cached today/yesterday STAC day items to find the current `Run` (conditional
requests, ADR-0002). An unchanged `run.timestamp` skips `fetch_daily`
entirely, and the resulting `Run` is what gets passed to all three backend
methods and used to stamp the store. A per-point API has no STAC run, so
either the backend ignores `run` and the coordinator's run discovery is
bypassed or replaced for it, or the run stamp is derived from the API's own
model-run field. Changing the coordinator to skip STAC discovery is
ADR-worthy (ADR-0002).

### Watching for the beta

The weekly smoke test (`tests/tools/smoke_test.py`, `check_ogc_announcement`)
reads the official changelog feed
`https://opendatadocs.meteoswiss.ch/changelog/rss.xml` and prints a notice
(and a `$GITHUB_STEP_SUMMARY` entry) for any item mentioning OGC / Feature API
that is not in its pinned set of known items (`/changelog/1.1.2`, the
announcement). It never fails the run.

## How to read the fetch diagnostics

The integration's HA diagnostics dump (`Developer Tools → Diagnostics → Download
Diagnostics`) includes a `store` section under `forecast_coordinator`. Each key
is a forecast parameter code (e.g. `zprfr0hs`, `tre200h0`); the value records
where the stored series came from and what the last real fetch cost.

| field | meaning |
|---|---|
| `run` | UTC timestamp of the run whose values are stored |
| `fetched_at` | when the integration fetched or confirmed this series |
| `source` | `"daily"` (the daily refresh path) or `"hourly"` (the eager hourly refresher) |
| `confirmed` | `true` when a canary read proved the new run's values match the stored ones and no re-download was needed (ADR-0008 §3) |
| `hours` | number of hour slots in the stored series |
| `stale` | `true` when the stored series is from an older run than the last discovered run |
| `level` | fetch-ladder level used: 0 = remembered positions, 1 = layout-aware addressing, 2 = widened window, 3 = prefix, 4 = full file |
| `requests` | HTTP requests made by the fetch (absent when the series was confirmed, not fetched) |
| `bytes` | bytes fetched (absent when confirmed) |
| `layout` | row-order layout last classified for the file: `date_major`, `point_major_type`, `point_major_id`, or `fallback` |

Next to the `store` section, `forecast_coordinator.hints_restored` reports
whether the fetch ladder's per-file hints were loaded from storage at setup
(issue #133). The hints (layout, learned byte positions, per UTC day) are
persisted per config entry and restored on the next start, so a refresh after a
restart is warm rather than cold: the hints keep the positions, the forecast
snapshot (below) keeps the values (a cold refresh with the hourly option and the
cloud/percentile layers on measured ~800 requests / ~2.7 MB of re-discovery).
The raw hints are not dumped — they are kept small; only the boolean appears. A
stale, corrupt or foreign store is ignored (the ladder re-verifies every
remembered position), so it can only ever cost a fresh look, never a wrong row.

`forecast_coordinator.forecast_restored` reports whether the forecast (store
series, daily forecast, refresh stamps, last daily bundle) was restored at
setup from `.storage/meteoswiss_weather.forecast.<entry_id>`. `true` means a
warm start: setup did not wait for the forecast. The snapshot is used only when
its run is younger than `FORECAST_SNAPSHOT_MAX_AGE` (24 h) and at least one day
is not over. The snapshot itself is not dumped; only the boolean appears. The
file is removed with the entry.

**Level 0–2** is cheap (a few KB per parameter). **Level 3** (a prefix of MBs)
or **level 4** (the whole ~30 MB file) means the cheap strategies could not
prove completeness — usually because MeteoSwiss re-sorted the file's rows.
This is correct but expensive. If the same parameter shows level 3 or 4 on
three consecutive refreshes, the integration raises a `forecast_fetch_escalated`
repair issue (ADR-0008 §5).

**Layout drift:** compare the `layout` field with the expected layouts in
`docs/ogd.md` (section "Row order"). A change from `point_major_*` to
`date_major` (or vice versa) is the usual cause of an escalated fetch.
The weekly smoke test (`tests/tools/smoke_test.py`) also prints the observed
layout per file so drift is visible in CI logs without waiting for three
consecutive escalated fetches.

## What is NOT in the open data

- **Weather warnings.** No dataset, not on the 2026 roadmap. The README
  points to Home Assistant's core `meteoalarm` integration (regional CAP
  feed). Do not add the app API for this (ADR-0001).
- **Pollen** is in the open data (`ch.meteoschweiz.ogd-pollen`, section
  above) and in scope since 2026-08-28 (ADR-0005, #53);
  `frimtec/hass-swiss-pollen` is the standalone alternative.
- **Radar / nowcast** (`ch.meteoschweiz.ogd-radar-precip`, INCA) is the
  radar integration's territory (ADR-0003).

## Other collections, for reference

| collection | content | format |
|---|---|---|
| `ch.meteoschweiz.ogd-smn-precip` | precipitation-only stations — see A2 | CSV |
| `ch.meteoschweiz.ogd-radar-precip` | radar composites, 5 min | ODIM HDF5 |
| `ch.meteoschweiz.ogd-forecasting-icon-ch1` / `-ch2` | ICON-CH1/CH2-EPS model output | GRIB2 |
| `ch.meteoschweiz.ogd-pollen` | pollen measurements — see the Pollen section | CSV |
