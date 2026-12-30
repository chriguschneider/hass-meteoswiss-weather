"""Data models and exceptions for the OGD client.

Plain dataclasses, no Home Assistant imports (ADR-0001). ``None`` marks a
field the upstream file left empty; the client never invents a value.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any


class FileLayout(Enum):
    """How the rows of an hourly bulk file are sorted.

    Detected at runtime from byte-offset probes; picks the Range strategy:
    a date-major file is row-addressed hour block by hour block, a
    point-major file has the point's contiguous block located by binary
    search, and anything
    unexpected falls back to the full download.
    """

    # Sorted by Date first: the earliest hours of all points lead the file.
    DATE_MAJOR = "date_major"
    # Sorted by (point_type_id, point_id, Date): one point's rows are a block.
    POINT_MAJOR_TYPE = "point_major_type"
    # Sorted by (point_id, Date), types mixed: one point_id's rows are a block.
    POINT_MAJOR_ID = "point_major_id"
    # Unrecognised order: fetch the whole file and parse it (safe default).
    FALLBACK = "fallback"


class OgdError(Exception):
    """Base class for every error this package raises."""


class OgdConnectionError(OgdError):
    """The upstream file could not be fetched (network error, 4xx/5xx)."""


class OgdParseError(OgdError):
    """The upstream file was fetched but could not be understood."""


@dataclass(frozen=True, slots=True)
class Station:
    """A SwissMetNet automatic weather station."""

    abbr: str
    name: str
    canton: str
    lat: float
    lon: float
    height_masl: float | None


@dataclass(frozen=True, slots=True)
class Observation:
    """The latest 10-minute measurement from one station.

    Every measured field is optional: a station that does not carry a
    parameter, or a row that left it empty, yields ``None`` (docs/ogd.md).
    """

    station_abbr: str
    timestamp: datetime
    temperature: float | None = None
    humidity: float | None = None
    dew_point: float | None = None
    pressure_qff: float | None = None
    pressure_qfe: float | None = None
    wind_speed_kmh: float | None = None
    wind_bearing: float | None = None
    gust_kmh: float | None = None
    precipitation_10min: float | None = None
    sunshine_10min: float | None = None
    global_radiation: float | None = None
    # Snow depth
    snow_depth: float | None = None
    # Wind chill and QNH pressure
    wind_chill: float | None = None
    pressure_qnh: float | None = None
    # Soil temperature at three depths
    soil_temp_5cm: float | None = None
    soil_temp_10cm: float | None = None
    soil_temp_20cm: float | None = None
    # Air temperature 5 cm above ground
    air_temp_5cm: float | None = None
    # Diffuse and longwave radiation
    diffuse_radiation: float | None = None
    longwave_radiation: float | None = None


@dataclass(frozen=True, slots=True)
class ForecastPoint:
    """A local-forecast point (``ch.meteoschweiz.ogd-local-forecasting``).

    Only ``(point_id, point_type_id)`` is unique (docs/ogd.md §E4): a postal
    code can carry several points, so both fields identify a forecast row.
    """

    point_id: int
    point_type_id: int
    postal_code: str
    name: str
    lat: float
    lon: float
    height_masl: float | None


@dataclass(frozen=True, slots=True)
class DailyForecast:
    """One day of the 9-day local forecast for a point.

    Every measured field is optional: a parameter file that omitted the day,
    or left the cell empty, yields ``None`` rather than an invented value.
    Wind fields come from aggregated hourly blocks (issue #60, ADR-0002):
    ``native_wind_speed`` is the daily maximum of hourly mean wind speed,
    ``native_wind_gust_speed`` is the daily maximum gust, and ``wind_bearing``
    is the direction at the hour of maximum wind speed.

    ``precipitation_probability`` (%) is likewise derived, not read from a daily
    file: MeteoSwiss publishes no daily probability parameter, so it is the
    **maximum** of the hourly 3-hour probabilities (``rp0003i0``) whose window
    end falls in that local calendar day (issue #112, ADR-0002 revision 5). The
    max of P(rain in a window) is a lower bound for P(rain at any time of the
    day) — the conservative "chance of rain today" figure.
    """

    date: date
    temp_max: float | None = None
    temp_min: float | None = None
    precipitation: float | None = None
    precipitation_probability: float | None = None
    symbol: int | None = None
    native_wind_speed: float | None = None
    native_wind_gust_speed: float | None = None
    wind_bearing: float | None = None
    # Sunshine duration (minutes): the sum of the hourly ``sre000h0`` block over
    # the local calendar day, set only for complete days (23-25 rows across DST)
    # and ``None`` otherwise or when the block is missing (issue #178, ADR-0010).
    # MeteoSwiss publishes no daily sunshine parameter, so this is derived like
    # ``precipitation_probability`` from the point-major hourly block.
    sunshine_duration: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """A JSON-serialisable dict; unset fields stay ``None``."""
        return {
            "date": self.date.isoformat(),
            "temp_max": self.temp_max,
            "temp_min": self.temp_min,
            "precipitation": self.precipitation,
            "precipitation_probability": self.precipitation_probability,
            "symbol": self.symbol,
            "native_wind_speed": self.native_wind_speed,
            "native_wind_gust_speed": self.native_wind_gust_speed,
            "wind_bearing": self.wind_bearing,
            "sunshine_duration": self.sunshine_duration,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> DailyForecast:
        """Inverse of :meth:`to_dict`; raises Key/Type/ValueError if malformed."""
        day = raw["date"]
        if not isinstance(day, str):
            raise TypeError(f"not a date string: {day!r}")
        values: dict[str, Any] = {}
        for name in _DAILY_FLOAT_FIELDS:
            values[name] = _opt_number(raw.get(name), float)
        for name in _DAILY_INT_FIELDS:
            values[name] = _opt_number(raw.get(name), int)
        return cls(date=date.fromisoformat(day), **values)


_DAILY_FLOAT_FIELDS = (
    "temp_max",
    "temp_min",
    "precipitation",
    "precipitation_probability",
    "native_wind_speed",
    "native_wind_gust_speed",
    "wind_bearing",
)
_DAILY_INT_FIELDS = ("symbol", "sunshine_duration")


def _opt_number(raw: Any, kind: type) -> Any:
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        raise TypeError(f"not a number: {raw!r}")
    if kind is int and raw != int(raw):
        raise ValueError(f"not an integer: {raw!r}")
    return kind(raw)


@dataclass(frozen=True, slots=True)
class DailyBundle:
    """What one daily refresh yields (ADR-0002 revision 5, issue #107).

    ``daily`` is the 9-day forecast. ``zero_degree_level`` maps each forecast
    hour (aware UTC datetime, top of the hour) to the zero-degree level in m
    above sea level, read from the run's ``zprfr0hs`` rows. The parameter
    exists only at hourly resolution upstream, so the daily bundle carries it
    by hour; it is empty when the file is not published for the run or
    carries no row for the point.

    ``fetch_meta`` carries the escalation ladder metadata for every parameter
    that was freshly fetched (not served from cache) in this bundle
    construction: ``{param: (level, requests, bytes, layout_value)}``. Absent
    for a canary-confirmed bundle (canary said nothing changed — no file was
    re-fetched). The coordinator uses it to pass provenance to the store and
    to decide between :meth:`~.store.ForecastStore.put` and
    :meth:`~.store.ForecastStore.confirm` (ADR-0008 section 5).
    """

    daily: list[DailyForecast]
    zero_degree_level: dict[datetime, float] = field(default_factory=dict)
    # Hourly sunshine series read from the ``sre000h0`` point block of this run
    # (issue #178, ADR-0010): each forecast hour (aware UTC datetime, top of the
    # hour) mapped to its minutes of sunshine. Filed in the forecast store by the
    # coordinator exactly like ``zero_degree_level`` so a later hourly forecast
    # can carry ``sunshine_duration``. Empty when the block could not be fetched
    # without a full download or is not published for the point.
    sunshine_duration: dict[datetime, int] = field(default_factory=dict)
    fetch_meta: dict[str, tuple[int, int, int, str | None]] = field(
        default_factory=dict
    )


@dataclass(frozen=True, slots=True)
class HourlyForecast:
    """One hour of the local forecast for a point.

    ``time`` is an aware UTC datetime at the top of the hour. Every measured
    field is optional: a parameter file that omitted the hour, or left the
    cell empty, yields ``None`` rather than an invented value. The fields
    mirror the opt-in hourly parameter set (ADR-0002): temperature,
    precipitation, symbol, wind speed, gust and bearing, plus
    precipitation probability, zero-degree level and global
    radiation.
    """

    time: datetime
    temperature: float | None = None
    precipitation: float | None = None
    symbol: int | None = None
    wind_speed_kmh: float | None = None
    gust_kmh: float | None = None
    wind_bearing: float | None = None
    # 3-hour precipitation probability (rolling window ending at ``time``).
    precipitation_probability: float | None = None
    # Zero-degree level (m), snow-line material.
    zero_degree_level: float | None = None
    # Global radiation (W/m²).
    radiation: float | None = None
    # Sunshine duration in this hour (minutes, 0-60). Filed in the forecast
    # store from the daily point block (issue #178, ADR-0010); it never gates
    # whether an hour renders.
    sunshine_duration: int | None = None
    # Cloud cover by layer (%), high/mid/low. Off unless the cloud-layer
    # option is on — three extra files per fetch.
    cloud_high: float | None = None
    cloud_mid: float | None = None
    cloud_low: float | None = None
    # Temperature 10th/90th percentile (°C), the forecast's uncertainty
    # band. Off unless the percentile option is on — two extra date-major files.
    temperature_p10: float | None = None
    temperature_p90: float | None = None
    # Diffuse radiation (W/m²), the hourly mean ending at ``time``. Part of the
    # hourly opt-in (ADR-0002 amendment 2026-12-30), no option of its own.
    diffuse_radiation: float | None = None


@dataclass(frozen=True, slots=True)
class PollenStation:
    """One automatic pollen-monitoring station (``ch.meteoschweiz.ogd-pollen``).

    Same shape as :class:`Station` but kept separate to avoid type confusion
    between the weather-station and pollen-station networks.
    """

    abbr: str
    name: str
    canton: str
    lat: float
    lon: float
    height_masl: float | None


@dataclass(slots=True)
class PollenObservation:
    """Latest hourly pollen concentration from one station (ADR-0005, issue #53).

    ``ts_utc`` is the ``reference_timestamp`` of the upstream row, UTC.
    ``values`` maps each taxon code (e.g. ``kabetuh0``) to its concentration
    in grains/m³ (``None`` when the station left the cell empty). The key set
    comes from the file header, so it reflects what the station actually
    measures rather than the full 7-taxon set.
    """

    station_abbr: str
    ts_utc: datetime
    values: dict[str, float | None]


@dataclass(frozen=True, slots=True)
class HourlyHistoryRow:
    """One hour of a station's measured history (ADR-0007, issue #51).

    ``ts_utc`` is the ``reference_timestamp`` of the upstream row, UTC.
    Every other field is optional: an empty cell yields ``None`` rather than
    an invented value. The hourly mean/min/max temperatures match the shape
    of a Home Assistant long-term statistics row.
    """

    ts_utc: datetime
    temp_mean: float | None = None
    temp_min: float | None = None
    temp_max: float | None = None
    humidity: float | None = None
    dew_point: float | None = None
    pressure_qff: float | None = None
    wind_speed_kmh: float | None = None
    gust_kmh: float | None = None
    precipitation_sum: float | None = None
    sunshine: float | None = None
    global_radiation: float | None = None
