#!/usr/bin/env python3
"""Upstream smoke test for MeteoSwiss open data.

Stdlib only (urllib, csv, json). Hits the live endpoints — run on a machine
with internet access or via the weekly smoke-test workflow.

Exit 1 if any check fails; each check prints a mark and description.

The workflow sets PYTHONIOENCODING=utf-8; non-ASCII marks are printed only
through a TextIOWrapper configured explicitly so the script is safe locally
too.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

# Reconfigure stdout for non-ASCII output regardless of the terminal locale.
sys.stdout = io.TextIOWrapper(
    sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True
)

OGD_BASE = "https://data.geo.admin.ch"
STAC_BASE = f"{OGD_BASE}/api/stac/v1"

COLLECTION_STATIONS = "ch.meteoschweiz.ogd-smn"
COLLECTION_FORECAST = "ch.meteoschweiz.ogd-local-forecasting"

STAC_ITEMS_URL = f"{STAC_BASE}/collections/{COLLECTION_FORECAST}/items"
META_POINT_URL = (
    f"{OGD_BASE}/{COLLECTION_FORECAST}/ogd-local-forecasting_meta_point.csv"
)
META_STATIONS_URL = (
    f"{OGD_BASE}/{COLLECTION_STATIONS}/ogd-smn_meta_stations.csv"
)
BER_OBS_URL = (
    f"{OGD_BASE}/{COLLECTION_STATIONS}/ber/ogd-smn_ber_t_now.csv"
)

# The parameter codes the integration fetches are the tripwire's source of
# truth: a hardcoded expectation that drifted from the integration is exactly
# what issue #34 was. Load them from the integration's own const.py instead of
# repeating them here. That module imports only ``__future__`` (the ogd package
# stays pure — ADR-0001), so it is loaded in isolation: importing the package
# proper would pull in aiohttp, which this stdlib-only script must not need.
def _load_ogd_const():
    const_path = (
        Path(__file__).resolve().parents[2]
        / "custom_components"
        / "meteoswiss_weather"
        / "ogd"
        / "const.py"
    )
    spec = importlib.util.spec_from_file_location("_ogd_const", const_path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError(f"cannot load ogd const from {const_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_OGD_CONST = _load_ogd_const()
# Daily params the integration fetches for the default forecast (ADR-0002).
DAILY_PARAMS = set(_OGD_CONST.DAILY_REQUIRED_PARAMS)
# Hourly params the integration fetches for the opt-in hourly forecast.
HOURLY_PARAMS = set(_OGD_CONST.HOURLY_REQUIRED_PARAMS)

# Accepted byte-order layouts of each hourly file the integration reads (issue
# #50). The Range strategy in ogd/hourly/layout.py detects the layout at runtime, so
# either known layout stays cheap; only "other" degrades the integration to a
# full download. "date" = sorted by Date (horizon prefix works); "point" = one
# point's rows contiguous (block Range works).
#
# The cloud files accept both layouts: upstream re-sorted them from date-major
# to point-major without announcement on 2026-08-31 (issues #97/#100), so a
# flip back would be another false alarm, not a degradation. The observed
# layout is printed by the cloud value-range check so drift stays visible in
# the CI log.
HOURLY_EXPECTED_LAYOUT = {
    "tre200h0": {"date"},
    "rre150h0": {"point"},
    "jww003i0": {"point"},
    "fu3010h0": {"point"},
    "fu3010h1": {"point"},
    "dkl010h0": {"point"},
    # Global and diffuse radiation (issue #318): point-major, measured
    # 2026-12-30 (docs/ogd.md, *Radiation*).
    "gre000h0": {"point"},
    "ods000h0": {"point"},
    "nprohihs": {"date", "point"},
    "npromths": {"date", "point"},
    "nprolohs": {"date", "point"},
    # Zero-degree level (issue #281): date-major since 2026-09-16 (issue #116),
    # read by the daily path's zero-degree sensor. Point-major is still read
    # cheaply by the ladder, so either layout passes; the printed layout makes
    # a flip visible in the CI log.
    "zprfr0hs": {"date", "point"},
}

# Cloud parameters to sanity-check for value range (issue #97).
CLOUD_PARAMS = ("nprohihs", "npromths", "nprolohs")

# Forecast point checked in the data files (postal code 3098 Köniz, n=00).
FORECAST_POINT_ID = "309800"
FORECAST_POINT_TYPE_ID = "2"

# Required columns in ogd-local-forecasting_meta_point.csv (docs/ogd.md E4).
POINT_META_REQUIRED = {
    "point_id",
    "point_type_id",
    "station_abbr",
    "postal_code",
    "point_name",
    "point_type_de",
    "point_type_fr",
    "point_type_it",
    "point_type_en",
    "point_height_masl",
    "point_coordinates_lv95_east",
    "point_coordinates_lv95_north",
    "point_coordinates_wgs84_lat",
    "point_coordinates_wgs84_lon",
}

# Required columns in ogd-smn_meta_stations.csv (docs/ogd.md A1; wildcard
# columns like station_exposition_* and station_url_* are excluded here).
STATION_META_REQUIRED = {
    "station_abbr",
    "station_name",
    "station_canton",
    "station_wigos_id",
    "station_dataowner",
    "station_data_since",
    "station_height_masl",
    "station_height_barometer_masl",
    "station_coordinates_lv95_east",
    "station_coordinates_lv95_north",
    "station_coordinates_wgs84_lat",
    "station_coordinates_wgs84_lon",
}

# Parameter codes the integration reads from the station 10-minute file
# (docs/ogd.md A1 table).
BER_REQUIRED_CODES = {
    "tre200s0",
    "ure200s0",
    "tde200s0",
    "prestas0",
    "pp0qffs0",
    "pp0qnhs0",
    "dkl010z0",
    "fu3010z0",
    "fu3010z1",
    "fkl010z0",
    "fkl010z1",
    "rre150z0",
    "sre000z0",
    "gre000z0",
    "tso005s0",
}

# SLF IMIS API (ADR-0009, docs/slf.md).
SLF_API_BASE = "https://measurement-api.slf.ch"
SLF_STATIONS_URL = f"{SLF_API_BASE}/public/api/imis/stations"
SLF_DAILY_SNOW_URL = f"{SLF_API_BASE}/public/api/imis/daily-snow"
# A known SNOW_FLAT station (STH2 Vorderstocken) used for the measurements probe.
SLF_PROBE_STATION = "STH2"
SLF_MEASUREMENTS_URL = (
    f"{SLF_API_BASE}/public/api/imis/station/{SLF_PROBE_STATION}"
    "/measurements?period_in_days=1"
)
# Required fields in each endpoint's JSON (docs/slf.md).
SLF_STATION_REQUIRED = {
    "code", "label", "lat", "lon", "elevation", "canton_code", "type",
}
SLF_MEASUREMENT_REQUIRED = {
    "station_code", "measure_date", "HS",
    "TA_30MIN_MEAN", "VW_30MIN_MEAN", "VW_30MIN_MAX", "DW_30MIN_MEAN",
}
SLF_DAILY_SNOW_REQUIRED = {"station_code", "measure_date", "HS", "HN_1D"}

_failures: list[str] = []


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310
        return resp.read()


def _range_get(url: str, start: int, end: int) -> tuple[bytes, int | None]:
    """Fetch bytes [start, end] (inclusive); return (body, total_size)."""
    req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}"})
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        body = resp.read()
        cr = resp.headers.get("Content-Range")
    total = None
    if cr and "/" in cr:
        tail = cr.rsplit("/", 1)[1].strip()
        total = int(tail) if tail.isdigit() else None
    return body, total


def _row_after(url: str, offset: int, total: int) -> tuple[int, int, str] | None:
    """First complete data row after the newline at/after ``offset``.

    Returns (point_id, point_type_id, Date) or None. Rows are short, so a 2 KB
    window always spans a whole row and its bounding newlines.
    """
    if offset >= total:
        return None
    end = min(offset + 2048, total) - 1
    body, _ = _range_get(url, offset, end)
    nl = body.find(b"\n")
    if nl == -1:
        return None
    nl2 = body.find(b"\n", nl + 1)
    line = body[nl + 1 : nl2] if nl2 != -1 else body[nl + 1 :]
    parts = line.split(b";", 3)
    if len(parts) < 3:
        return None
    try:
        return int(parts[0]), int(parts[1]), parts[2].decode("ascii", "ignore")
    except ValueError:
        return None


def _nondec(seq) -> bool:
    return all(a <= b for a, b in zip(seq, seq[1:], strict=False))


def _probe_rows(url: str) -> tuple[list[tuple[int, int, str]], int]:
    """Sample one row at each of 9 evenly spaced byte offsets."""
    _, total = _range_get(url, 0, 1023)
    if not total:
        return [], 0
    rows: list[tuple[int, int, str]] = []
    for i in range(9):
        row = _row_after(url, total * i // 9, total)
        if row is not None and (not rows or row != rows[-1]):
            rows.append(row)
    return rows, total


def _classify_rows(rows: list[tuple[int, int, str]]) -> str:
    """Classify probed rows as a "date", "point" or "other" layout."""
    if len(rows) < 3:
        return "other"
    dates = [r[2] for r in rows]
    type_keys = [(r[1], r[0]) for r in rows]
    ids = [r[0] for r in rows]
    if _nondec(dates) and len(set(dates)) > 1:
        return "date"
    if (_nondec(type_keys) and len(set(type_keys)) > 1) or (
        _nondec(ids) and len(set(ids)) > 1
    ):
        return "point"
    return "other"


def _classify_layout_live(url: str) -> str:
    """Classify an hourly file as "date", "point" or "other" via offset probes."""
    rows, _ = _probe_rows(url)
    return _classify_rows(rows)


def _report(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    line = f"{mark}  {label}"
    if detail:
        line += f": {detail}"
    print(line)
    if not ok:
        _failures.append(label)


def _find_latest_complete_run(
    doc: dict,
) -> tuple[str, dict[str, str]]:
    """Return (run_ts, {param: href}) for the newest run that has all needed params."""
    runs: dict[str, dict[str, str]] = {}
    for feat in doc.get("features", []):
        for asset_name, asset in feat.get("assets", {}).items():
            # Asset names: vnut12.lssw.YYYYMMDDHHMM.<param>.csv
            parts = asset_name.replace(".csv", "").split(".")
            if len(parts) < 4:
                continue
            run_ts = parts[2]
            param = parts[3]
            runs.setdefault(run_ts, {})[param] = asset["href"]

    required = DAILY_PARAMS | HOURLY_PARAMS
    for ts in sorted(runs, reverse=True):
        if required.issubset(runs[ts]):
            return ts, runs[ts]
    raise RuntimeError(
        f"no run with all required params; need {sorted(required)}"
    )


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------


def check_stac() -> tuple[str, dict[str, str]]:
    """Check 1: STAC items reachable and newest run has all required params."""
    label = "STAC items reachable, newest run has daily+hourly params"
    try:
        raw = _get(STAC_ITEMS_URL)
        doc = json.loads(raw)
        run_ts, hrefs = _find_latest_complete_run(doc)
        _report(label, True, f"run {run_ts}")
        return run_ts, hrefs
    except Exception as exc:
        _report(label, False, str(exc))
        return "", {}


_DAILY_LABEL = (
    "Every daily file has the postal-code point "
    f"{FORECAST_POINT_ID};{FORECAST_POINT_TYPE_ID} (issue #34 tripwire)"
)


def _check_one_daily_file(param: str, href: str) -> str:
    """Return "" if the daily file for ``param`` is good, else why it failed.

    Good means the header is ``point_id;point_type_id;Date;<param>`` and the
    file carries at least one row for the default postal-code point. Issue #34
    was a daily file (the station-only ``d``/``0`` variants) that had every
    station row but no postal-code row, so the default point silently got no
    temperatures — hence checking the postal-code row in *every* daily file.
    """
    raw = _get(href)
    text = raw.decode("iso-8859-1")
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    fields = set(reader.fieldnames or [])
    missing_cols = {"point_id", "point_type_id", "Date", param} - fields
    if missing_cols:
        return f"missing header cols {sorted(missing_cols)}"
    postal_row = any(
        r["point_id"] == FORECAST_POINT_ID
        and r["point_type_id"] == FORECAST_POINT_TYPE_ID
        for r in reader
    )
    if not postal_row:
        return f"no row for {FORECAST_POINT_ID};{FORECAST_POINT_TYPE_ID}"
    return ""


def check_daily_files(hrefs: dict[str, str]) -> None:
    """Check 2: every daily param file carries a postal-code row.

    The daily files are 0.2-1.3 MB each; downloading all four is cheap.
    """
    label = _DAILY_LABEL
    problems: list[str] = []
    for param in sorted(DAILY_PARAMS):
        href = hrefs.get(param)
        if not href:
            problems.append(f"{param}: no href in run")
            continue
        try:
            reason = _check_one_daily_file(param, href)
        except Exception as exc:  # noqa: BLE001 - report, do not abort other params
            reason = str(exc)
        if reason:
            problems.append(f"{param}: {reason}")
    _report(label, not problems, "; ".join(problems))


def check_hourly_layouts(hrefs: dict[str, str]) -> None:
    """Check: every hourly file the integration reads has its expected layout.

    The Range strategy (issue #50) depends on `tre200h0` being date-major and
    the symbol/precip/wind files being point-major; a re-sort upstream would
    silently degrade the integration to full downloads. Probing a few byte
    offsets per file is cheap (a handful of KB total).

    Also prints the observed layout per file so a drift is visible in the CI
    log without requiring an escalated fetch (ADR-0008 section 5, issue #126).
    """
    label = "Hourly files have their expected Range layout (issue #50)"
    problems: list[str] = []
    for param, allowed in sorted(HOURLY_EXPECTED_LAYOUT.items()):
        href = hrefs.get(param)
        if not href:
            problems.append(f"{param}: no href in run")
            continue
        try:
            got = _classify_layout_live(href)
        except Exception as exc:  # noqa: BLE001 - report, keep checking others
            got = f"error: {exc}"
        # Always print the observed layout (issue #126) so the CI log records
        # any change, even when the layout still matches an accepted value.
        print(f"   {param}: layout={got}")
        if got not in allowed:
            problems.append(
                f"{param}: expected {'/'.join(sorted(allowed))}, got {got}"
            )
    _report(label, not problems, "; ".join(problems))


def check_point_meta() -> None:
    """Check 3: Point meta header matches docs/ogd.md and contains 309800."""
    label = f"Point meta header matches + contains {FORECAST_POINT_ID}"
    try:
        raw = _get(META_POINT_URL)
        text = raw.decode("iso-8859-1")
        reader = csv.DictReader(io.StringIO(text), delimiter=";")
        fields = set(reader.fieldnames or [])
        missing_cols = POINT_META_REQUIRED - fields
        header_ok = not missing_cols
        point_found = any(r["point_id"] == FORECAST_POINT_ID for r in reader)
        parts: list[str] = []
        if missing_cols:
            parts.append(f"missing header cols: {sorted(missing_cols)}")
        if not point_found:
            parts.append(f"point {FORECAST_POINT_ID} not found")
        _report(label, header_ok and point_found, "; ".join(parts))
    except Exception as exc:
        _report(label, False, str(exc))


def check_ber_obs() -> None:
    """Check 4: BER t_now header has required codes; last row timestamp parses."""
    label = "BER t_now header has required codes + timestamp dd.mm.yyyy HH:MM"
    try:
        raw = _get(BER_OBS_URL)
        text = raw.decode("cp1252")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if not lines:
            _report(label, False, "empty file")
            return
        header_fields = set(lines[0].split(";"))
        missing_codes = BER_REQUIRED_CODES - header_fields
        header_ok = not missing_codes
        parts: list[str] = []
        if missing_codes:
            parts.append(f"missing codes: {sorted(missing_codes)}")
        ts_ok = False
        if len(lines) >= 2:
            last_parts = lines[-1].split(";")
            if len(last_parts) >= 2:
                ts_str = last_parts[1]
                try:
                    datetime.strptime(ts_str, "%d.%m.%Y %H:%M")
                    ts_ok = True
                except ValueError:
                    parts.append(
                        f"timestamp '{ts_str}' does not match dd.mm.yyyy HH:MM"
                    )
            else:
                parts.append("last row has fewer than 2 fields")
        else:
            parts.append("no data rows")
        _report(label, header_ok and ts_ok, "; ".join(parts))
    except Exception as exc:
        _report(label, False, str(exc))


def check_station_meta() -> None:
    """Check 5: Station meta header matches docs/ogd.md."""
    label = "Station meta header matches"
    try:
        raw = _get(META_STATIONS_URL)
        text = raw.decode("cp1252")
        reader = csv.DictReader(io.StringIO(text), delimiter=";")
        fields = set(reader.fieldnames or [])
        missing_cols = STATION_META_REQUIRED - fields
        ok = not missing_cols
        detail = f"missing: {sorted(missing_cols)}" if missing_cols else ""
        _report(label, ok, detail)
    except Exception as exc:
        _report(label, False, str(exc))


def _fetch_cloud_values(href: str) -> tuple[list[float], str]:
    """Extract the forecast point's values from a cloud file, layout-aware.

    Returns (values, layout). Upstream re-sorted the cloud files from
    date-major to point-major on 2026-08-31 (issue #100), so the fetch mirrors
    the runtime's two strategies instead of assuming a prefix works:

    - date-major: the earliest hours of all points lead the file, so a 200 KB
      prefix carries several rows for our point;
    - point-major: binary-search the point's contiguous ~5 KB block via tiny
      Range probes (same idea as ogd/hourly/point_major.py), then read one block.
    """
    param = href.rsplit(".", 2)[-2]  # e.g. "nprohihs" from "...nprohihs.csv"
    rows, total = _probe_rows(href)
    layout = _classify_rows(rows)

    if layout == "date":
        body, _ = _range_get(href, 0, 200 * 1024 - 1)
        text = body.decode("iso-8859-1", errors="replace")
        reader = csv.DictReader(io.StringIO(text), delimiter=";")
        vals: list[float] = []
        for row in reader:
            if (
                row.get("point_id") == FORECAST_POINT_ID
                and row.get("point_type_id") == FORECAST_POINT_TYPE_ID
            ):
                raw = row.get(param, "").strip()
                try:
                    vals.append(float(raw))
                except ValueError:
                    pass
        return vals, layout

    if layout == "point":
        # The block is parsed positionally, so pin the column order first.
        head, _ = _range_get(href, 0, 255)
        if not head.startswith(b"point_id;point_type_id;Date;"):
            raise ValueError(f"unexpected header: {head[:40]!r}")
        # Sort variant: (point_type_id, point_id) for most point-major files,
        # bare point_id with types mixed for the jww003i0 style (docs/ogd.md
        # §E4) — the cloud files arrived in the latter (issue #100).
        type_keys = [(r[1], r[0]) for r in rows]
        if _nondec(type_keys) and len(set(type_keys)) > 1:
            target = (int(FORECAST_POINT_TYPE_ID), int(FORECAST_POINT_ID))

            def key(r: tuple[int, int, str]) -> tuple[int, ...]:
                return (r[1], r[0])
        else:
            target = (int(FORECAST_POINT_ID),)

            def key(r: tuple[int, int, str]) -> tuple[int, ...]:
                return (r[0],)

        lo, hi = 0, total
        while lo < hi:
            mid = (lo + hi) // 2
            row = _row_after(href, mid, total)
            if row is None or key(row) >= target:
                hi = mid
            else:
                lo = mid + 1
        # ~220 rows x ~25 bytes per point; 64 KB covers the block comfortably.
        body, _ = _range_get(href, lo, min(lo + 64 * 1024, total) - 1)
        vals = []
        for line in body.split(b"\n")[1:]:  # first fragment may be partial
            parts = line.decode("iso-8859-1", errors="replace").split(";")
            if (
                len(parts) >= 4
                and parts[0] == FORECAST_POINT_ID
                and parts[1] == FORECAST_POINT_TYPE_ID
            ):
                try:
                    vals.append(float(parts[3].strip()))
                except ValueError:
                    pass
        return vals, layout

    return [], layout


def check_cloud_value_range(hrefs: dict[str, str]) -> None:
    """Check: cloud-layer values for the forecast point are in [0, 100] after scaling.

    MeteoSwiss silently changed nprohihs/npromths/nprolohs from percent (0–100)
    to fraction (0–1) on 2026-08-31 (issue #97). The integration applies a
    per-file heuristic: if max ≤ 1.0 → fraction → ×100. This check fetches the
    point's rows from each cloud file, applies the same heuristic, and verifies
    the scaled values land in [0, 100]. It also reports the detected format and
    layout so a future format change is visible in the CI log.
    """
    label = "Cloud-layer values in [0, 100] after unit heuristic (issue #97)"
    problems: list[str] = []
    for param in CLOUD_PARAMS:
        href = hrefs.get(param)
        if not href:
            problems.append(f"{param}: no href in run")
            continue
        try:
            vals, layout = _fetch_cloud_values(href)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{param}: fetch error: {exc}")
            continue
        if not vals:
            problems.append(
                f"{param}: no rows for {FORECAST_POINT_ID};"
                f"{FORECAST_POINT_TYPE_ID} ({layout} layout)"
            )
            continue
        fmt = "fraction" if max(vals) <= 1.0 else "percent"
        scaled = [v * 100 if fmt == "fraction" else v for v in vals]
        out_of_range = [v for v in scaled if not 0.0 <= v <= 100.0]
        if out_of_range:
            problems.append(
                f"{param}: {len(out_of_range)} value(s) outside [0,100] "
                f"after {fmt} scaling: e.g. {out_of_range[0]}"
            )
        else:
            print(f"   {param}: {layout} layout, {fmt} format, {len(vals)} "
                  f"rows, range [{min(scaled):.1f}, {max(scaled):.1f}]%")
    _report(label, not problems, "; ".join(problems))


# ---------------------------------------------------------------------------
# SLF IMIS checks (ADR-0009)
# ---------------------------------------------------------------------------


def check_slf_stations() -> None:
    """SLF check 1: /stations returns a non-empty list with required fields."""
    label = "SLF stations: reachable, required fields present"
    try:
        raw = _get(SLF_STATIONS_URL)
        data = json.loads(raw.decode())
        if not isinstance(data, list) or not data:
            _report(label, False, "empty or non-list response")
            return
        first = data[0]
        missing = SLF_STATION_REQUIRED - set(first.keys())
        snow_flat = [s for s in data if s.get("type") == "SNOW_FLAT"]
        ok = not missing and bool(snow_flat)
        detail = ""
        if missing:
            detail = f"missing keys: {sorted(missing)}"
        elif not snow_flat:
            detail = "no SNOW_FLAT stations found"
        else:
            detail = (
                f"{len(data)} stations, {len(snow_flat)} SNOW_FLAT; "
                f"first SNOW_FLAT: {snow_flat[0]['code']}"
            )
        _report(label, ok, detail)
    except Exception as exc:
        _report(label, False, str(exc))


def check_slf_measurements() -> None:
    """SLF check 2: /station/{code}/measurements returns rows with required fields."""
    label = (
        f"SLF measurements ({SLF_PROBE_STATION}): reachable, required fields present"
    )
    try:
        raw = _get(SLF_MEASUREMENTS_URL)
        data = json.loads(raw.decode())
        if not isinstance(data, list) or not data:
            _report(label, False, "empty or non-list response")
            return
        last = data[-1]
        missing = SLF_MEASUREMENT_REQUIRED - set(last.keys())
        ok = not missing
        detail = (
            f"missing keys: {sorted(missing)}" if missing
            else f"{len(data)} rows; newest measure_date={last.get('measure_date')}"
        )
        _report(label, ok, detail)
    except Exception as exc:
        _report(label, False, str(exc))


def check_slf_daily_snow() -> None:
    """SLF check 3: /daily-snow returns rows with required fields."""
    label = "SLF daily-snow: reachable, required fields present"
    try:
        raw = _get(SLF_DAILY_SNOW_URL)
        data = json.loads(raw.decode())
        if not isinstance(data, list) or not data:
            _report(label, False, "empty or non-list response")
            return
        first = data[0]
        missing = SLF_DAILY_SNOW_REQUIRED - set(first.keys())
        ok = not missing
        detail = (
            f"missing keys: {sorted(missing)}" if missing
            else f"{len(data)} rows; first station={first.get('station_code')}"
        )
        _report(label, ok, detail)
    except Exception as exc:
        _report(label, False, str(exc))


# ---------------------------------------------------------------------------
# OGC Features announcement probe (fail-soft, issue #258 / #57)
# ---------------------------------------------------------------------------

CHANGELOG_FEED_URL = "https://opendatadocs.meteoswiss.ch/changelog/rss.xml"
_CONTENT_NS = "http://purl.org/rss/1.0/modules/content/"
# Case-insensitive: the 1.1.2 item says "A feature API ..." in lower case.
OGC_ITEM_PATTERN = re.compile(r"\bOGC\b|Features? API", re.IGNORECASE)
# Items already seen and understood (measured 2026-11-18): the 1.1.2
# announcement. A match outside this set is news.
OGC_KNOWN_LINKS = frozenset({"https://opendatadocs.meteoswiss.ch/changelog/1.1.2"})


def check_ogc_announcement() -> None:
    """Notice a new OGC Features item in the changelog feed. Never fails.

    No OGC endpoint is published yet, so the official changelog feed is
    watched instead. Unreachable feed, parse error or a new match only print;
    the exit code is untouched.
    """
    try:
        root = ET.fromstring(_get(CHANGELOG_FEED_URL))
        new_items: list[tuple[str, str]] = []
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            body = item.findtext(f"{{{_CONTENT_NS}}}encoded") or ""
            text = f"{title} {item.findtext('description') or ''} {body}"
            if OGC_ITEM_PATTERN.search(text) and link not in OGC_KNOWN_LINKS:
                new_items.append((title, link))
    except Exception as exc:
        print(f"-  OGC announcement probe skipped: {exc}")
        return
    if not new_items:
        print(
            "-  OGC announcement probe: "
            "no new OGC/Features item in the changelog feed"
        )
        return
    lines = [
        f"NOTICE: new MeteoSwiss changelog item mentions OGC/Features: {t} ({lnk})"
        for t, lnk in new_items
    ]
    print("!" * 50)
    for line in lines:
        print(line)
    print("!" * 50)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        try:
            with open(summary, "a", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        except OSError as exc:
            print(f"-  could not write step summary: {exc}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> None:
    print("MeteoSwiss upstream smoke test")
    print("=" * 50)

    _run_ts, hrefs = check_stac()
    if hrefs:
        check_daily_files(hrefs)
        check_hourly_layouts(hrefs)
        check_cloud_value_range(hrefs)
    else:
        _report(_DAILY_LABEL, False, "skipped — STAC check failed")

    check_point_meta()
    check_ber_obs()
    check_station_meta()

    print()
    print("SLF IMIS checks")
    print("-" * 50)
    check_slf_stations()
    check_slf_measurements()
    check_slf_daily_snow()

    print()
    check_ogc_announcement()

    print("=" * 50)
    if _failures:
        print(f"FAILED — {len(_failures)} check(s): {', '.join(_failures)}")
        sys.exit(1)
    else:
        print("All checks passed.")


if __name__ == "__main__":
    main()
