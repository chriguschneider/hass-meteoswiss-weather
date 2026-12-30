"""Constants for the pure-Python OGD client.

Duplicated from the integration's ``const.py`` on purpose: this package
imports nothing from Home Assistant (ADR-0001) so it can move to PyPI
unchanged. Keep the values here identical to the ones there.
"""

from __future__ import annotations

from datetime import timedelta

# Official MeteoSwiss open data (ADR-0001). Every request goes here.
OGD_FILE_BASE = "https://data.geo.admin.ch"
# STAC catalogue for discovering the newest local-forecast run (docs/ogd.md).
OGD_STAC_BASE = f"{OGD_FILE_BASE}/api/stac/v1"
COLLECTION_STATIONS = "ch.meteoschweiz.ogd-smn"
COLLECTION_PRECIP = "ch.meteoschweiz.ogd-smn-precip"
COLLECTION_FORECAST = "ch.meteoschweiz.ogd-local-forecasting"
COLLECTION_POLLEN = "ch.meteoschweiz.ogd-pollen"

# SwissMetNet station files are served as Windows-1252; forecast files are
# Latin-1; pollen files are also Windows-1252 (docs/ogd.md). All use ";" as
# the separator.
STATION_ENCODING = "cp1252"
FORECAST_ENCODING = "iso-8859-1"
POLLEN_ENCODING = "cp1252"
CSV_SEPARATOR = ";"

# The three station metadata CSVs live at the collection root.
META_STATIONS_URL = f"{OGD_FILE_BASE}/{COLLECTION_STATIONS}/ogd-smn_meta_stations.csv"
# Which station measures which parameter since when; used to skip sensors
# for parameters the chosen station does not carry (issue #46).
META_DATAINVENTORY_URL = (
    f"{OGD_FILE_BASE}/{COLLECTION_STATIONS}/ogd-smn_meta_datainventory.csv"
)

# Precipitation-only station network (ADR-0006, issue #56). Same meta shape as
# the full SwissMetNet (A1) but ~141 stations with rre150z0 only.
META_PRECIP_STATIONS_URL = (
    f"{OGD_FILE_BASE}/{COLLECTION_PRECIP}/ogd-smn-precip_meta_stations.csv"
)
META_PRECIP_DATAINVENTORY_URL = (
    f"{OGD_FILE_BASE}/{COLLECTION_PRECIP}/ogd-smn-precip_meta_datainventory.csv"
)

# Pollen metadata (download once, cache): station list, parameter names, and
# inventory of which station measures which taxon (docs/ogd.md §Pollen).
META_POLLEN_STATIONS_URL = (
    f"{OGD_FILE_BASE}/{COLLECTION_POLLEN}/ogd-pollen_meta_stations.csv"
)
META_POLLEN_PARAMETERS_URL = (
    f"{OGD_FILE_BASE}/{COLLECTION_POLLEN}/ogd-pollen_meta_parameters.csv"
)
META_POLLEN_DATAINVENTORY_URL = (
    f"{OGD_FILE_BASE}/{COLLECTION_POLLEN}/ogd-pollen_meta_datainventory.csv"
)

# Local-forecast metadata (download once, cache): the point list resolves a
# postal code to a forecast point, the parameter list names the columns.
META_POINT_URL = (
    f"{OGD_FILE_BASE}/{COLLECTION_FORECAST}/ogd-local-forecasting_meta_point.csv"
)
META_PARAMETERS_URL = (
    f"{OGD_FILE_BASE}/{COLLECTION_FORECAST}/ogd-local-forecasting_meta_parameters.csv"
)

# Point types in the point metadata (docs/ogd.md §E4): a postal-code centre
# is type 2, its point_id is ``PLZ * 100 + n``.
POINT_TYPE_STATION = 1
POINT_TYPE_POSTAL_CODE = 2
POINT_TYPE_MOUNTAIN = 3

# Daily parameter codes fetched for the default forecast (ADR-0002): max/min
# temperature, precipitation sum, weather symbol. Each file costs a few KB
# through the point's rows; the point-major blocks of DAILY_BLOCK_PARAMS ride
# every daily refresh as well.
#
# The ``p``-variants (``…px``/``…pn``/``…p0``) are used deliberately, not the
# ``d``/``0``-variants (``tre200dx``/``tre200dn``/``rka150d0``): the daily
# ``d`` files are aggregated over the UTC day and are published **for stations
# only** (point_type_id 1). The default configuration is a postal-code centre
# (type 2), for which those files carry no rows at all, so the forecast would
# silently have no temperatures or precipitation (issue #34). The ``p``-variants
# are aggregated over the **local calendar day** — the boundary the MeteoSwiss
# app uses — and are the only daily files that contain non-station points
# (types 1, 2 and 3). ``jp2000d0`` (the symbol) already covers all types.
DAILY_TEMP_MAX = "tre200px"
DAILY_TEMP_MIN = "tre200pn"
DAILY_PRECIPITATION = "rka150p0"
DAILY_SYMBOL = "jp2000d0"
DAILY_REQUIRED_PARAMS: tuple[str, ...] = (
    DAILY_TEMP_MAX,
    DAILY_TEMP_MIN,
    DAILY_PRECIPITATION,
    DAILY_SYMBOL,
)

# Hourly parameter codes fetched for the opt-in hourly forecast (ADR-0002).
# Each of these files is ~30 MB and holds every point, so the set is the
# traffic budget: it is the documented minimum (temperature, precipitation,
# symbol, wind speed) plus gust and wind direction, which are included only
# because the hourly forecast entity exposes gust and bearing per hour.
HOURLY_TEMPERATURE = "tre200h0"
HOURLY_PRECIPITATION = "rre150h0"
HOURLY_SYMBOL = "jww003i0"
HOURLY_WIND_SPEED = "fu3010h0"
HOURLY_GUST = "fu3010h1"
HOURLY_WIND_DIRECTION = "dkl010h0"
# 3-hour precipitation probability (rolling window ending at Date), zero-degree
# level (snow-line material) and global radiation. They join the hourly minimum
# set whenever the hourly opt-in is on (ADR-0002 revision 4). The first and last
# are point-major (~5 KB block); ``zprfr0hs`` is date-major since 2026-09-16
# (docs/ogd.md §E4, "Row order").
HOURLY_PRECIP_PROBABILITY = "rp0003i0"
HOURLY_ZERO_DEGREE = "zprfr0hs"
HOURLY_RADIATION = "gre000h0"
# Diffuse radiation (W/m²), the hourly mean ending at ``Date``. Built like
# gre000h0 (point-major, ~5 KB block, docs/ogd.md *Radiation*, measured
# 2026-12-30). It has no option of its own: it rides the hourly opt-in with
# the global radiation (ADR-0002 amendment 2026-12-30, issue #318).
HOURLY_DIFFUSE = "ods000h0"
# Sunshine duration, minutes per hour (0-60). Point-major (~5 KB block,
# measured 2026-10-19), so it rides the daily point blocks like the wind files
# (ADR-0010). It has no hourly opt-in of its own and is not part of
# HOURLY_REQUIRED_PARAMS; the daily refresh always fetches it.
HOURLY_SUNSHINE = "sre000h0"
HOURLY_REQUIRED_PARAMS: tuple[str, ...] = (
    HOURLY_TEMPERATURE,
    HOURLY_PRECIPITATION,
    HOURLY_SYMBOL,
    HOURLY_WIND_SPEED,
    HOURLY_GUST,
    HOURLY_WIND_DIRECTION,
    HOURLY_PRECIP_PROBABILITY,
    HOURLY_ZERO_DEGREE,
    HOURLY_RADIATION,
)
# Fetched with the hourly set when upstream has them. A run is complete without
# them, and a missing or unreachable file only leaves its own field out
# (ADR-0002 amendment 2026-12-30).
HOURLY_OPTIONAL_PARAMS: tuple[str, ...] = (HOURLY_DIFFUSE,)

# The tiered refresh (ADR-0002 revision 2) fetches the hourly set in two
# groups scheduled independently:
#   - the **date-major** file(s) are split into the near/far horizon tiers, so
#     a short window carries the near term cheaply and the far range extends
#     it (docs/ogd.md §E4, "Row order");
#   - the **point-major** files are fetched per run as one point block of
#     ~220 rows (~5 KB), refreshed with every new run at negligible cost.
# The groups are a static default; the layout actually used for a file is the
# detected one, and a changed layout is caught by the canary.
# ``zprfr0hs`` (zero-degree) is listed in the point-major group only as a
# default; the ladder row-addresses it as a date-major file.
# tests/test_const.py asserts the two groups partition the required and the
# optional set.
HOURLY_DATE_MAJOR_PARAMS: tuple[str, ...] = (HOURLY_TEMPERATURE,)
HOURLY_POINT_MAJOR_PARAMS: tuple[str, ...] = (
    HOURLY_PRECIPITATION,
    HOURLY_SYMBOL,
    HOURLY_WIND_SPEED,
    HOURLY_GUST,
    HOURLY_WIND_DIRECTION,
    HOURLY_PRECIP_PROBABILITY,
    HOURLY_ZERO_DEGREE,
    HOURLY_RADIATION,
    HOURLY_DIFFUSE,
)

# Additions behind per-entity gating (ADR-0002). Measured 2026-08-28 and
# 2026-09-01 (docs/ogd.md §E4, "Row order"): the two temperature-percentile
# files are **date-major**; the three cloud-cover files are **point-major**
# since 2026-08-31 (upstream re-sorted them; layouts can flip, hence runtime
# detection). Each extra file is still an
# extra fetch for one ``cloud_coverage`` number or the percentile band, so
# these files are fetched **only when the option that needs them is enabled**
# (the gusts/direction gating pattern of ADR-0002). They ride the same
# near/far tier schedule as the temperature file.
#
# High / mid / low cloud cover (%). ``cloud_coverage`` (HA's single number)
# is the maximum of the three layers; each layer is also exposed as an attribute.
HOURLY_CLOUD_HIGH = "nprohihs"
HOURLY_CLOUD_MID = "npromths"
HOURLY_CLOUD_LOW = "nprolohs"
HOURLY_CLOUD_PARAMS: tuple[str, ...] = (
    HOURLY_CLOUD_HIGH,
    HOURLY_CLOUD_MID,
    HOURLY_CLOUD_LOW,
)
# Temperature 10th / 90th percentile (°C), the forecast's uncertainty band.
HOURLY_TEMP_P10 = "treq10h0"
HOURLY_TEMP_P90 = "treq90h0"
HOURLY_TEMP_PERCENTILE_PARAMS: tuple[str, ...] = (HOURLY_TEMP_P10, HOURLY_TEMP_P90)


def hourly_date_major_params(
    *, cloud_layers: bool = False, temp_percentiles: bool = False
) -> tuple[str, ...]:
    """The date-major hourly files to fetch for the enabled options.

    A pure **fetch-set registry**: it maps the set of enabled entities/attributes
    to the upstream files they need. The base set is always the temperature file
    (``tre200h0``). The cloud-cover files and the temperature-percentile files
    are scheduled with it, so they join only when their option is on (ADR-0002
    per-entity gating). With nothing extra
    enabled the result is exactly :data:`HOURLY_DATE_MAJOR_PARAMS`, so nothing
    extra is ever fetched. tests/test_const.py asserts this.
    """
    params: list[str] = list(HOURLY_DATE_MAJOR_PARAMS)
    if cloud_layers:
        params.extend(HOURLY_CLOUD_PARAMS)
    if temp_percentiles:
        params.extend(HOURLY_TEMP_PERCENTILE_PARAMS)
    return tuple(params)

# The three point-major hourly wind files fetched with every daily refresh to
# populate ``native_wind_speed``, ``native_wind_gust_speed``, and
# ``wind_bearing`` on each ``DailyForecast`` entry (issue #60, ADR-0002
# revision 3). Each file's block is ~5 KB; all three together cost ~15 KB plus
# three verification probes — well inside the daily budget. The escalation
# ladder (ADR-0008 section 4) fetches each file; it can climb to the whole file
# only when nothing cheaper proves complete.
DAILY_WIND_PARAMS: tuple[str, ...] = (
    HOURLY_WIND_SPEED,
    HOURLY_GUST,
    HOURLY_WIND_DIRECTION,
)

# Every hourly block fetched with the daily refresh: the three wind files
# above, the 3-hour precipitation probability behind the derived daily
# probability (ADR-0002 revision 5) and the zero-degree level (revision 6).
# Neither has a daily variant upstream, so the daily figures can only come
# from the hourly files; the blocks ride along with the wind blocks so the
# values work without the hourly opt-in. The guardrail is per file: a block
# that is missing from the run degrades its own fields to None and never takes
# the other blocks down with it. ``zprfr0hs`` is date-major (~130 KB through
# its rows, see demand.py), the others are point-major blocks of ~5 KB.
#
# ``sre000h0`` joins the blocks for the daily sunshine total and the hourly
# sunshine series (issue #178, ADR-0010): MeteoSwiss publishes no daily
# sunshine parameter either, so the daily figure is the sum over the local
# calendar day of this point-major hourly block, fetched with every daily
# refresh regardless of the hourly opt-in. Unlike the other blocks it is not
# part of HOURLY_REQUIRED_PARAMS — it has no hourly option of its own.
DAILY_BLOCK_PARAMS: tuple[str, ...] = (
    *DAILY_WIND_PARAMS,
    HOURLY_PRECIP_PROBABILITY,
    HOURLY_ZERO_DEGREE,
    HOURLY_SUNSHINE,
)

# Per-file HTTP-Range strategy for the hourly bulk files (ADR-0002 revision,
# ADR-0008). The 30 MB files have two layouts, detected at runtime:
#   - "date-major": rows sorted by Date, one block of every point per hour; the
#     point's rows are addressed per hour block (a horizon prefix is only the
#     last resort of the ladder);
#   - "point-major": one point's ~220 rows are contiguous (~5 KB) and a single
#     Range request fetches them after a binary search over byte offsets.
# On anything the classifier does not recognise, fall back to the full file.

# The forecast day boundary the app and the daily p-variants use; the hourly
# horizon is counted in full local calendar days against it (docs/ogd.md §E4).
FORECAST_TIMEZONE = "Europe/Zurich"

# "Full run" sentinel for the horizon option: fetch and keep every hour
# (~220 h) instead of trimming to a day horizon.
HOURLY_HORIZON_FULL_RUN = -1

# Date-major prefix budget. A date-major hour block is ~150 KB (all ~5,600
# points for one hour); size the prefix from the number of hours to the horizon
# with headroom, and extend it if a probe shows the horizon was not reached.
HOURLY_BYTES_PER_HOUR = 200_000
HOURLY_RANGE_SAFETY = 1.5

# The escalation ladder (ADR-0008 section 4): a level that would need more than
# this many requests for one file is skipped in favour of the next one, so
# saving bytes never turns into a request storm. 96 lets a 72 h horizon stay on
# row addressing. Owner decision 2026-09-18; tests/test_const.py asserts it.
SERIES_REQUEST_CAP = 96

# Shared concurrency limit for the open-data host (issue #132, ADR-0008). A cold
# refresh fans out ~19 files, each row-addressed with several byte-range probes,
# all under one ``asyncio.gather`` — about 800 requests in ~2 s against
# ``data.geo.admin.ch``. The byte volume is well inside the budget (ADR-0002),
# but the *burst* is not: the MeteoSwiss terms of use name access frequency as
# well as volume, and swisstopo may throttle a client that strains the service.
# One ``asyncio.Semaphore`` shared across all files of all config entries of the
# instance caps the requests in flight to this many however many entries
# refresh at once, so a refresh is a steady trickle (~10-20 s
# cold) instead of a spike. This bounds concurrency *across* files; the per-file
# request cap (:data:`SERIES_REQUEST_CAP`) is unchanged. tests/test_const.py
# asserts the value.
OGD_MAX_CONCURRENT_REQUESTS = 6
# Hours of zero-degree level fetched with the daily refresh: the sensor shows
# the current hour and steps through the cached hours between refreshes.
DAILY_ZERO_DEGREE_WINDOW_HOURS = 48

# Daily canary (ADR-0008 section 3, issue #125): on a new run the backend reads
# the representative daily file (tre200px, the temperature maxima) and, when its
# per-day values still match the last built forecast, keeps that forecast instead
# of re-fetching the other daily files and the point-major blocks. This is the
# staleness fallback that forces a full daily fetch anyway, so a canary that
# never sees a change can never serve a forecast older than this.
DAILY_MAX_AGE = timedelta(hours=6)

# A single data row is short (`id;type;YYYYMMDDHHMM;value`); this window is wide
# enough to always contain a complete row plus its neighbouring boundaries.
HOURLY_ROW_PROBE_BYTES = 1024
# Chunk size for reading a point-major block forward until the key changes.
HOURLY_BLOCK_CHUNK_BYTES = 16_384


def station_now_url(abbr: str) -> str:
    """URL of a station's 10-minute ``now`` file (the one to poll)."""
    lower = abbr.lower()
    return f"{OGD_FILE_BASE}/{COLLECTION_STATIONS}/{lower}/ogd-smn_{lower}_t_now.csv"


def precip_station_now_url(abbr: str) -> str:
    """URL of a precipitation station's 10-minute ``now`` file."""
    lower = abbr.lower()
    return (
        f"{OGD_FILE_BASE}/{COLLECTION_PRECIP}/{lower}"
        f"/ogd-smn-precip_{lower}_t_now.csv"
    )


def station_stac_item_url(abbr: str) -> str:
    """STAC item URL for a single station (id = lowercase abbreviation)."""
    return f"{OGD_STAC_BASE}/collections/{COLLECTION_STATIONS}/items/{abbr.lower()}"


def stac_items_url(collection: str) -> str:
    """STAC items listing for a collection (assets carry the file hrefs)."""
    return f"{OGD_STAC_BASE}/collections/{collection}/items"


def stac_day_item_url(collection: str, day_id: str) -> str:
    """STAC item URL for a single UTC-day forecast item (e.g. ``20260827-ch``).

    The day item is ~80 KB, carries an ``ETag``, and an ``If-None-Match`` round-trip
    costs 304 with 0 bytes when the item is unchanged (docs/ogd.md §E4 "Run discovery").
    """
    return f"{OGD_STAC_BASE}/collections/{collection}/items/{day_id}"


def pollen_now_url(abbr: str) -> str:
    """URL of a pollen station's hourly ``now`` file (the one to poll)."""
    lower = abbr.lower()
    return (
        f"{OGD_FILE_BASE}/{COLLECTION_POLLEN}/{lower}"
        f"/ogd-pollen_{lower}_h_now.csv"
    )
