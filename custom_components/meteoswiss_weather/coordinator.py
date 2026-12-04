"""Data update coordinators for MeteoSwiss Weather.

Two coordinators back a config entry (ADR-0002):

- :class:`StationCoordinator` polls the configured SwissMetNet station's
  10-minute ``now`` file, revalidating it conditionally so an unchanged file
  costs a single 304.
- :class:`ForecastCoordinator` checks the newest local-forecast run once an
  hour and only downloads the (small) daily parameter files when the run
  stamp actually changed, so a quiet hour costs one small STAC request. When
  the hourly option is on it also refreshes the demanded hourly series into the
  :class:`~.store.ForecastStore` as part of the same tick.

With the hourly option on, the demanded files are fetched whether or not
anything subscribes (ADR-0008), driven by :class:`HourlyRefresher` from the
coordinator's own refresh. Every consumer — the daily forecast, the zero-degree
sensor, the hourly forecast — reads the store and nothing else, so no entity depends on
another consumer's fetch (the class of bug behind issue #107). The cost still
gates on the **option**: a feature that is off demands nothing (:mod:`.demand`).

Everything upstream-specific lives in the pure ``ogd`` client (ADR-0001);
the coordinators only translate its :class:`OgdError` into ``UpdateFailed``
and hand CSV parsing to the executor via the backend.

Exponential backoff for transient :class:`~ogd.OgdConnectionError` is built
into :class:`~homeassistant.helpers.update_coordinator.DataUpdateCoordinator`
(it marks the update as failed and HA's listener machinery reschedules it with
back-off automatically). No second layer is added here.

A structural :class:`~ogd.OgdParseError` (upstream changed its file layout)
is different: it will recur on every poll until the integration is updated.
The coordinators therefore post a HA repair issue on the first occurrence and
clear it as soon as parsing succeeds again.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.issue_registry import (
    IssueSeverity,
    async_create_issue,
    async_delete_issue,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    DEFAULT_HOURLY_HORIZON_DAYS,
    DOMAIN,
    FORECAST_CHECK_INTERVAL,
    FORECAST_SNAPSHOT_MAX_AGE,
    HINTS_SAVE_DELAY,
    HOURLY_CANARY_HOURS,
    HOURLY_FAR_MAX_AGE,
    HOURLY_HORIZON_FULL_RUN,
    HOURLY_NEAR_HORIZON_DAYS,
    HOURLY_NEAR_MAX_AGE,
    HOURLY_POINT_MAJOR_MAX_AGE,
    IMIS_UPDATE_INTERVAL,
    POLLEN_UPDATE_INTERVAL,
    STATION_UPDATE_INTERVAL,
)
from .demand import hourly_demand
from .ogd import (
    CachedResponse,
    DailyForecast,
    FileLayout,
    ForecastBackend,
    ForecastPoint,
    HourlyForecast,
    Observation,
    OgdConnectionError,
    OgdParseError,
    PollenObservation,
    Run,
    fetch_current,
    fetch_pollen_current,
    fetch_precip_current,
    horizon_end_utc,
    latest_run_from_day_item,
)
from .ogd.const import (
    COLLECTION_FORECAST,
    DAILY_REQUIRED_PARAMS,
    HOURLY_SUNSHINE,
    HOURLY_WIND_SPEED,
    HOURLY_ZERO_DEGREE,
)
from .ogd.forecast import HOURLY_FIELD_BY_PARAM
from .slf import (
    ImisDailySnow,
    ImisMeasurement,
    ImisNoDataError,
    SlfConnectionError,
    SlfParseError,
    fetch_imis_daily_snow,
    fetch_imis_latest,
)
from .store import ForecastStore

# Parse-error repair-issue keys. Each is both the translation key and the
# prefix of the per-entry issue id ``f"{key}_{entry_id}"`` (issue #251), so a
# successful poll of one entry never clears another entry's notice.
_ISSUE_STATION_PARSE = "parse_error_station"
_ISSUE_PRECIP_PARSE = "parse_error_precip"
_ISSUE_FORECAST_PARSE = "parse_error_forecast"
_ISSUE_POLLEN_PARSE = "parse_error_pollen"
_ISSUE_IMIS_PARSE = "parse_error_imis"
PARSE_ISSUE_KEYS: tuple[str, ...] = (
    _ISSUE_STATION_PARSE,
    _ISSUE_PRECIP_PARSE,
    _ISSUE_FORECAST_PARSE,
    _ISSUE_POLLEN_PARSE,
    _ISSUE_IMIS_PARSE,
)
# Prefix for the per-entry "station silent" repair issue (ADR-0009 amendment,
# #187). Full ID: f"{_ISSUE_IMIS_NO_DATA_PREFIX}{entry_id}" so two entries on
# different silent stations each get their own issue.
_ISSUE_IMIS_NO_DATA_PREFIX = "imis_no_data_"
# Prefix for per-parameter escalated-fetch repair issues (ADR-0008 section 5).
# Full ID: f"{_ISSUE_ESCALATED_PREFIX}{param}".
_ISSUE_ESCALATED_PREFIX = "forecast_fetch_escalated_"
# Number of consecutive L3+ fetches that triggers the repair issue.
_ESCALATION_THRESHOLD = 3

_LOGGER = logging.getLogger(__name__)


def parse_issue_id(key: str, entry_id: str) -> str:
    """The repair-issue id of parse-error ``key`` for one config entry."""
    return f"{key}_{entry_id}"


class ParseIssue:
    """Raise and clear one entry's parse-error repair issue.

    A structural parse error recurs on every poll until the integration is
    updated, so it is surfaced as a repair issue and cleared on the next
    successful parse. The id is per entry and the entry title is passed as the
    ``location`` placeholder so the notice names the location it is about.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, key: str) -> None:
        self._hass = hass
        self._key = key
        self._title = entry.title
        self.issue_id = parse_issue_id(key, entry.entry_id)

    def raise_issue(self) -> None:
        """Post (or keep) the repair issue."""
        async_create_issue(
            self._hass,
            DOMAIN,
            self.issue_id,
            is_fixable=False,
            severity=IssueSeverity.WARNING,
            translation_key=self._key,
            translation_placeholders={"location": self._title},
        )

    def clear(self) -> None:
        """Delete the repair issue; a no-op when none is posted."""
        async_delete_issue(self._hass, DOMAIN, self.issue_id)


@dataclass(frozen=True, slots=True)
class ForecastData:
    """The forecast coordinator's payload: the daily forecast.

    The hourly forecast is not carried here — its per-parameter series live in
    the coordinator's :class:`~.store.ForecastStore`, filled by the daily
    refresh and by :class:`HourlyRefresher`. Entities that show an hour of the
    forecast (the hourly forecast, the current-hour condition, the zero-degree
    sensor) read the store, because more than one path can deliver them
    (ADR-0008).
    """

    daily: list[DailyForecast]


# The point-major group's canary: a continuous field that moves with any model
# update (unlike precipitation, often 0 for hours), fetched with the daily blocks
# so on a coordinator tick its whole-run text is usually already in the shared
# cache — the canary then costs nothing (ADR-0008 section 3, issue #125).
_POINT_MAJOR_CANARY_PARAM = HOURLY_WIND_SPEED

# The HourlyRefresher's per-tier stamps carried by the forecast snapshot (#295);
# each names the private attribute ``_<name>``.
_REFRESHER_STAMPS: tuple[str, ...] = (
    "date_major_run",
    "near_fetch",
    "far_fetch",
    "point_major_run",
    "point_major_fetch",
)


def _aware_utc(raw: Any) -> datetime:
    """An ISO string as an aware UTC datetime; raises on anything else."""
    if not isinstance(raw, str):
        raise TypeError(f"not a datetime string: {raw!r}")
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        raise ValueError(f"naive datetime: {raw!r}")
    return parsed.astimezone(UTC)


class DailyTrafficAccumulator:
    """Bytes and requests fetched today from the forecast backend.

    Accumulates across all fetch paths — daily files, blocks, hourly files,
    canaries — by receiving the delta popped from the backend after each
    coordinator tick.  Resets at local midnight.  Serialisable to/from a plain
    dict so the coordinator can persist it across restarts via a
    ``helpers.storage.Store``.

    Deliberately free of Home Assistant imports (same discipline as the store).
    """

    def __init__(self) -> None:
        self.bytes_today: int = 0
        self.requests_today: int = 0
        # Local calendar date this accumulator covers; ``None`` before first record.
        self.reset_date: date | None = None

    def record(
        self, bytes_delta: int, requests_delta: int, local_date: date
    ) -> bool:
        """Add ``bytes_delta`` / ``requests_delta`` to today's totals; return changed.

        Resets both counters to zero (and starts fresh from the delta) when
        ``local_date`` has moved past the last reset date — i.e. local midnight.
        """
        if self.reset_date != local_date:
            self.bytes_today = 0
            self.requests_today = 0
            self.reset_date = local_date
        if bytes_delta == 0 and requests_delta == 0:
            return False
        self.bytes_today += bytes_delta
        self.requests_today += requests_delta
        return True

    def to_dict(self) -> dict:
        """Serialise for ``helpers.storage.Store``."""
        return {
            "date": self.reset_date.isoformat() if self.reset_date else None,
            "bytes": self.bytes_today,
            "requests": self.requests_today,
        }

    @classmethod
    def from_dict(cls, data: dict | None, local_date: date) -> DailyTrafficAccumulator:
        """Restore from a previously persisted dict; discard if the date changed."""
        acc = cls()
        if not isinstance(data, dict):
            return acc
        try:
            stored_date = date.fromisoformat(data["date"]) if data.get("date") else None
        except (ValueError, TypeError):
            return acc
        if stored_date != local_date:
            return acc
        try:
            acc.bytes_today = int(data.get("bytes", 0))
            acc.requests_today = int(data.get("requests", 0))
            acc.reset_date = stored_date
        except (TypeError, ValueError):
            return cls()
        return acc


class HourlyRefresher:
    """Refreshes the demanded hourly series into the store (ADR-0008).

    Owned by :class:`ForecastCoordinator` and driven from its refresh once per
    tick with the run the coordinator already discovered. When the hourly option
    is on the demanded files are fetched **whether or not anything subscribes**
    (ADR-0008, "Decided by the owner", item 1). Everything it fetches is filed in
    the store, per parameter, so every forecast consumer reads the store and
    nothing else.

    What triggers a refresh is a **canary** read, not a timetable (ADR-0008
    section 3, owner decision 2, issue #125). On every new run, before refreshing
    a group, it reads the point's next few hours of one representative file
    (:data:`HOURLY_CANARY_HOURS`, a few KB with the remembered byte positions) and
    compares them with the store: equal values keep the stored series and re-stamp
    it to the run (:meth:`~.store.ForecastStore.confirm`), different values — or a
    canary that cannot be read — refresh the group. The date-major group (the
    temperature file plus the gated cloud and percentile files, issue #69) is
    represented by the temperature file and split by distance (issue #143): a
    changed canary refreshes the **near window** (what fits row addressing under
    the request cap, ~100–150 KB) while the **far remainder** beyond it rides the
    far cadence alone and is fetched by row addressing in cap-sized windows, never
    the multi-MB prefix the whole horizon used to fall to. The point-major group
    (precip, symbol, wind, gust, direction, the B7/B8/B10 additions) is
    represented by the wind file. The landing-hour timetable of ADR-0002 revision
    2 is gone; the near/far/point-major ``max_age`` fallbacks remain and still
    force a refresh so a canary blind spot can never let a series go stale
    unbounded. Which files are demanded at all comes from the demand registry
    (:func:`~.demand.hourly_demand`), so a disabled feature demands nothing; which
    group each demanded file rides is decided per tick by its **detected layout**
    (:meth:`_grouped_params`), not the static list it was written into, so a file
    upstream re-sorted to date-major (``zprfr0hs``, issue #153) follows the
    date-major cadence rather than being re-fetched whole on every changed run.

    A refresh that fails for one parameter keeps its last good series (the store
    does this) and must never fail the daily forecast: :meth:`async_refresh`
    swallows :class:`~ogd.OgdParseError` (posting the shared forecast repair
    issue) and :class:`~ogd.OgdConnectionError` (logging it), always returning
    to the coordinator so the daily payload is unaffected.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        backend: ForecastBackend,
        point: ForecastPoint,
        store: ForecastStore,
        *,
        enabled: bool,
        horizon_days: int,
        cloud_layers: bool = False,
        temp_percentiles: bool = False,
        parse_issue: ParseIssue | None = None,
    ) -> None:
        self._hass = hass
        # The owning coordinator's forecast parse-error issue; ``None`` (tests
        # that drive the refresher alone) only logs a parse error.
        self._parse_issue = parse_issue
        self._backend = backend
        self._point = point
        self._store = store
        self._enabled = enabled
        self._horizon_days = horizon_days
        # The fetch plan for the enabled features, split by fetch strategy
        # (ADR-0008 section 2). ``None`` when the hourly option is off, so a run
        # demands nothing hourly and no hourly-only file is ever requested.
        self._demand = hourly_demand(
            enabled=enabled,
            cloud_layers=cloud_layers,
            temp_percentiles=temp_percentiles,
        )
        # The near window is the part of the horizon that fits row addressing
        # under the request cap (``HOURLY_NEAR_HORIZON_DAYS``, up to ~72 h): it is
        # refreshed on every changed run because MeteoSwiss adjusts the near term
        # about hourly (docs/ogd.md §E4). It must never reach past the configured
        # horizon: a user who narrows the horizon below the near reach (e.g.
        # horizon 0, "today only") would otherwise see the near fetch leak
        # temperature-only hours — with no symbol/precip/wind, since the
        # point-major group stays trimmed to the configured horizon.
        self._near_horizon_days = (
            self._horizon_days
            if (
                self._horizon_days != HOURLY_HORIZON_FULL_RUN
                and self._horizon_days < HOURLY_NEAR_HORIZON_DAYS
            )
            else HOURLY_NEAR_HORIZON_DAYS
        )
        # Whether the configured horizon reaches beyond the near window, i.e.
        # there is a far remainder to refresh at all (issue #143). The default
        # and every horizon the near window already covers has none, so their
        # cost is unchanged; only a longer horizon or the full run pays the far
        # tier, and then by row addressing in cap-sized windows, not a prefix.
        self._has_far_remainder = (
            self._horizon_days == HOURLY_HORIZON_FULL_RUN
            or self._horizon_days > HOURLY_NEAR_HORIZON_DAYS
        )
        # Per-group bookkeeping. The ``_fetch`` stamps are when each tier last
        # actually downloaded (the max-age clocks); the ``_run`` stamps are the
        # last run a group was evaluated for — fetched or canary-confirmed — so a
        # run is canaried at most once. The date-major near and far tiers share
        # one evaluated-run stamp because one canary read decides the group.
        self._date_major_run: datetime | None = None
        self._near_fetch: datetime | None = None
        self._far_fetch: datetime | None = None
        self._point_major_run: datetime | None = None
        self._point_major_fetch: datetime | None = None

    @property
    def enabled(self) -> bool:
        """Whether the hourly opt-in is on for this entry."""
        return self._enabled

    @property
    def horizon_days(self) -> int:
        """The configured hourly forecast horizon in local calendar days."""
        return self._horizon_days

    @property
    def demanded_params(self) -> tuple[str, ...]:
        """Every hourly parameter the enabled features demand (empty when off)."""
        return self._demand.params if self._demand is not None else ()

    @property
    def last_fetch(self) -> datetime | None:
        """When the most recent tier download completed; for diagnostics."""
        stamps = [
            stamp
            for stamp in (self._near_fetch, self._far_fetch, self._point_major_fetch)
            if stamp is not None
        ]
        return max(stamps) if stamps else None

    def export_stamps(self) -> dict[str, str | None]:
        """The tiers' refresh stamps as ISO strings, for the snapshot (#295)."""
        return {
            name: stamp.isoformat() if stamp is not None else None
            for name in _REFRESHER_STAMPS
            for stamp in (getattr(self, f"_{name}"),)
        }

    def import_stamps(self, data: Any) -> None:
        """Restore what :meth:`export_stamps` produced.

        All-or-nothing: every stamp is parsed before any is assigned, so a
        malformed payload raises (``KeyError``/``TypeError``/``ValueError``)
        and leaves the refresher as it was.
        """
        parsed: dict[str, datetime | None] = {}
        for name in _REFRESHER_STAMPS:
            raw = data[name]
            parsed[name] = None if raw is None else _aware_utc(raw)
        for name, stamp in parsed.items():
            setattr(self, f"_{name}", stamp)

    async def async_refresh(self, run: Run | None) -> bool:
        """Refresh whichever tiers are due for ``run``; return if the store changed.

        A no-op when the hourly option is off or no run has been discovered yet.
        Never raises: a structural parse error posts the shared forecast repair
        issue and a transient connection error is logged, both keeping the last
        good series so the daily forecast is unaffected (ADR-0008 section 1).
        """
        if self._demand is None or run is None:
            return False
        now = dt_util.utcnow()
        stamp = run.timestamp
        # Split the demanded files into the date-major and point-major groups by
        # their *detected* layout, not the static list they were written into
        # (issue #153): a file upstream re-sorted (e.g. zprfr0hs → date-major)
        # then rides the right cadence. Recomputed each tick from the backend's
        # current hints, which the daily fetch of this same tick has refreshed.
        date_major, point_major = self._grouped_params()
        try:
            changed = await self._refresh_date_major(run, stamp, now, date_major)
            changed = (
                await self._refresh_point_major(run, stamp, now, point_major)
                or changed
            )
        except OgdParseError as err:
            if self._parse_issue is not None:
                self._parse_issue.raise_issue()
            _LOGGER.warning("hourly forecast parse failed: %s", err)
            return False
        except OgdConnectionError as err:
            _LOGGER.warning("hourly forecast fetch failed: %s", err)
            return False

        if self._parse_issue is not None:
            self._parse_issue.clear()
        return changed

    def _grouped_params(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Split the demanded hourly files into date-major / point-major groups.

        Which group a file rides is decided by its **last detected layout** (the
        backend's :meth:`~ogd.backend.BulkCsvBackend.layout_hint`), not the static
        list it was written into (issue #153): upstream re-sorts files without
        notice (ADR-0008), so a file such as ``zprfr0hs`` — date-major upstream
        since 2026-09-16 (docs/ogd.md §E4) yet still in ``HOURLY_POINT_MAJOR_PARAMS``
        — must follow the date-major group's near/far cadence, or its far hours
        would be re-fetched on every changed run. A file with no hint yet keeps its
        static assignment. Order is preserved (date-major params first, then
        point-major), so the date-major canary stays the temperature file and the
        point-major canary the wind file.
        """
        assert self._demand is not None
        static_date_major = set(self._demand.date_major)
        layout_hint = getattr(self._backend, "layout_hint", None)
        date_major: list[str] = []
        point_major: list[str] = []
        for param in self._demand.params:
            layout = layout_hint(param) if layout_hint is not None else None
            if layout is FileLayout.DATE_MAJOR:
                is_date_major = True
            elif layout in (
                FileLayout.POINT_MAJOR_TYPE,
                FileLayout.POINT_MAJOR_ID,
            ):
                is_date_major = False
            else:
                # No hint yet, or an unrecognised layout: trust the static list
                # until a real fetch classifies the file.
                is_date_major = param in static_date_major
            (date_major if is_date_major else point_major).append(param)
        return tuple(date_major), tuple(point_major)

    async def _canary_changed(
        self, param: str, run: Run, now: datetime
    ) -> bool:
        """Whether ``param``'s next few hours differ from the store (ADR-0008 §3).

        Reads one representative file's coming hours cheaply and compares them
        with the stored series. A read that yields nothing (the file is
        unreachable, absent for the point, or no row was proven) counts as
        changed, so the group refreshes rather than trusting a series it could
        not verify.
        """
        canary = await self._backend.fetch_hourly_canary(
            self._point, param, hours=HOURLY_CANARY_HOURS, run=run
        )
        if not canary:
            return True
        return any(
            self._store.value_at(param, when) != value
            for when, value in canary.items()
        )

    async def _refresh_date_major(
        self, run: Run, stamp: datetime, now: datetime, params: tuple[str, ...]
    ) -> bool:
        """Refresh the date-major group, split into a near window and a far tail.

        The date-major group is the temperature file plus, when enabled, the B9
        cloud and B11 percentile files (issue #69). The temperature file is the
        group's canary. The refresh is split by **distance**, not only by trigger
        (issue #143):

        - the **near window** (``_near_horizon_days``, what fits row addressing
          under the request cap) is refreshed on every changed run — MeteoSwiss
          adjusts the near term about hourly — or on the near fallback; it is
          ~250 KB of row reads (:mod:`.demand`);
        - the **far remainder** beyond the near window is refreshed only at the
          far cadence (:data:`HOURLY_FAR_MAX_AGE`), never on a canary change,
          because it is the large part of a long-horizon refresh. It is fetched
          by row addressing in consecutive cap-sized windows
          (:func:`~.ogd.hourly.fetch_series_windows`)
          and merged into the store, which keeps the previous run's far hours
          until this replaces them (:meth:`~.store.ForecastStore.put`).

        A new run whose canary proved the group unchanged and whose far tail is
        still fresh keeps the stored series and re-stamps it to the run.

        ``params`` is the date-major group **as detected this tick** (issue #153):
        the temperature file, the gated cloud/percentile files, and any file the
        backend now classifies as date-major even though it was listed elsewhere.
        """
        if not params:
            return False
        run_changed = stamp != self._date_major_run
        # Read the canary at most once, and only when the near fallback has not
        # already made the near window due (a never-fetched or stale tier fetches
        # without a probe).
        verdict: list[bool] = []

        async def canary_changed() -> bool:
            if not verdict:
                verdict.append(await self._canary_changed(params[0], run, now))
            return verdict[0]

        changed = False

        near_due = (
            self._near_fetch is None
            or now - self._near_fetch >= HOURLY_NEAR_MAX_AGE
            or (run_changed and await canary_changed())
        )
        if near_due:
            hours = await self._backend.fetch_hourly(
                self._point,
                horizon_days=self._near_horizon_days,
                params=params,
                run=run,
            )
            self._near_fetch = now
            changed = self._publish(hours, params, stamp, now) or changed

        far_fetched = False
        if self._has_far_remainder:
            far_due = (
                self._far_fetch is None
                or now - self._far_fetch >= HOURLY_FAR_MAX_AGE
            )
            if far_due:
                near_end = horizon_end_utc(self._near_horizon_days, now)
                hours = await self._backend.fetch_hourly(
                    self._point,
                    horizon_days=self._horizon_days,
                    params=params,
                    run=run,
                    window_start_override=near_end,
                )
                self._far_fetch = now
                far_fetched = True
                changed = self._publish(hours, params, stamp, now) or changed

        if run_changed and not near_due and not far_fetched:
            # A new run whose canary proved the near window unchanged and whose
            # far tail is still fresh: keep the stored series but re-stamp it to
            # this run so it reads as current, not stale.
            for param in params:
                self._store.confirm(param, run=stamp, fetched_at=now)
        if run_changed:
            self._date_major_run = stamp
        return changed

    async def _refresh_point_major(
        self, run: Run, stamp: datetime, now: datetime, params: tuple[str, ...]
    ) -> bool:
        """Refresh the point-major group when the canary or the fallback says so.

        The wind file is the group's canary. A new run whose canary changed (or
        the max-age fallback firing) refreshes the whole group; a new run the
        canary proves unchanged keeps the stored series and re-stamps it (#125).

        ``params`` is the point-major group **as detected this tick** (issue
        #153): a file that upstream re-sorted to date-major has already been moved
        to the date-major group, so it is not fetched whole per run here.
        """
        if not params:
            return False
        run_changed = stamp != self._point_major_run
        due = (
            self._point_major_fetch is None
            or now - self._point_major_fetch >= HOURLY_POINT_MAJOR_MAX_AGE
            or (run_changed and await self._canary_changed(
                _POINT_MAJOR_CANARY_PARAM, run, now))
        )
        if due:
            hours = await self._backend.fetch_hourly(
                self._point,
                horizon_days=self._horizon_days,
                params=params,
                run=run,
            )
            self._point_major_run = stamp
            self._point_major_fetch = now
            return self._publish(hours, params, stamp, now)

        if run_changed:
            for param in params:
                self._store.confirm(param, run=stamp, fetched_at=now)
            self._point_major_run = stamp
        return False

    def _publish(
        self,
        hours: list[HourlyForecast],
        params: tuple[str, ...],
        run: datetime,
        now: datetime,
    ) -> bool:
        """File each fetched parameter's series in the store; return if it changed.

        An empty series (the file degraded) never replaces a stored one, so a
        partial refresh keeps the previous run's series for that parameter
        (ADR-0008 section 1, handled by :meth:`~.store.ForecastStore.put`).

        Passes escalation-ladder metadata (level, requests, bytes, layout) to
        the store when the backend exposes ``get_fetch_meta`` (ADR-0008 §5).
        Duck-typed so the future OGC Features backend need not implement it.
        """
        get_meta = getattr(self._backend, "get_fetch_meta", None)
        changed = False
        for param in params:
            field = HOURLY_FIELD_BY_PARAM[param]
            values = {
                hour.time: value
                for hour in hours
                if (value := getattr(hour, field)) is not None
            }
            meta = get_meta(param) if get_meta is not None else None
            changed = (
                self._store.put(
                    param,
                    values,
                    run=run,
                    fetched_at=now,
                    source="hourly",
                    level=meta[0] if meta is not None else None,
                    requests=meta[1] if meta is not None else None,
                    bytes_fetched=meta[2] if meta is not None else None,
                    layout=meta[3] if meta is not None else None,
                )
                or changed
            )
        return changed


def hourly_from_store(
    store: ForecastStore,
    params: tuple[str, ...],
    start: datetime | None = None,
) -> list[HourlyForecast]:
    """Rebuild the hourly forecast from the store's per-parameter series (ADR-0008).

    The store holds one series ``{hour → value}`` per parameter, whichever path
    filed it. This reassembles them by hour into :class:`~ogd.HourlyForecast`
    entries over the union of hours present in ``params``. Hours missing any of
    the four fields a weather card must render (temperature, symbol,
    precipitation, wind speed) are dropped so a tier boundary or a ragged file
    head never emits a blank or half-filled entry (issue #92).

    ``start`` (an aware UTC datetime) drops hours **before** it. The store merges
    every refresh over the last and never forgets an hour, so the fetch-time trim
    alone only bounds the first fetch: without this the forecast keeps starting
    at the hour of that first fetch (issue #92). ``None`` keeps every stored hour.
    """
    series_by_param: dict[str, object] = {}
    hours: set[datetime] = set()
    for param in params:
        series = store.get(param)
        if series is None:
            continue
        series_by_param[param] = series.values
        hours.update(series.values)

    result: list[HourlyForecast] = []
    for when in sorted(hours):
        if start is not None and when < start:
            continue
        fields: dict[str, float | int] = {}
        for param, values in series_by_param.items():
            value = values.get(when)  # type: ignore[attr-defined]
            if value is not None:
                fields[HOURLY_FIELD_BY_PARAM[param]] = value
        hour = HourlyForecast(time=when, **fields)  # type: ignore[arg-type]
        if (
            hour.temperature is None
            or hour.symbol is None
            or hour.precipitation is None
            or hour.wind_speed_kmh is None
        ):
            continue
        result.append(hour)
    return result


class _StationPollCoordinator[T](DataUpdateCoordinator[T]):
    """Poll one station file conditionally; the shared base of the station polls.

    Subclasses override :meth:`_fetch`, the poll interval, the repair-issue key,
    the coordinator-name label and the error-message noun; the conditional-
    request cache and the parse/connection handling are shared.
    """

    # Repair-issue key posted on a structural parse failure, the label used in
    # the coordinator name and the noun used in ``UpdateFailed`` messages.
    _issue_key = _ISSUE_STATION_PARSE
    _label = "observations"
    _kind = "station"
    _update_interval = STATION_UPDATE_INTERVAL

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        session: aiohttp.ClientSession,
        station_abbr: str,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{station_abbr} {self._label}",
            update_interval=self._update_interval,
        )
        self._session = session
        self._station_abbr = station_abbr
        self._parse_issue = ParseIssue(hass, entry, self._issue_key)
        # Reused across polls so the station file is revalidated conditionally
        # (If-None-Match / If-Modified-Since); get_text mutates it in place.
        self._cache = CachedResponse(body="")
        # Timestamp of the last successful update; exposed for diagnostics.
        self.last_success: datetime | None = None

    async def _fetch(self) -> T:
        raise NotImplementedError

    async def _async_update_data(self) -> T:
        try:
            obs = await self._fetch()
        except OgdParseError as err:
            self._parse_issue.raise_issue()
            raise UpdateFailed(
                f"{self._kind} {self._station_abbr} parse failed: {err}"
            ) from err
        except OgdConnectionError as err:
            raise UpdateFailed(
                f"{self._kind} {self._station_abbr} update failed: {err}"
            ) from err

        self._parse_issue.clear()
        self.last_success = dt_util.utcnow()
        return obs


class StationCoordinator(_StationPollCoordinator[Observation]):
    """Poll one station's latest 10-minute observation.

    :class:`PrecipStationCoordinator` reuses this by overriding
    :meth:`_fetch`, the repair-issue key and the log label (ADR-0006).
    """

    async def _fetch(self) -> Observation:
        """Fetch the latest observation for the configured station."""
        return await fetch_current(
            self._session, self._station_abbr, cache=self._cache
        )


class PrecipStationCoordinator(StationCoordinator):
    """Poll a precipitation-only station's latest 10-minute value (ADR-0006, #70).

    Only created when the user picks a second station from
    ``ch.meteoschweiz.ogd-smn-precip``. Same 10-minute conditional cadence as
    :class:`StationCoordinator`; the returned :class:`~ogd.Observation` carries
    only ``precipitation_10min`` (the collection's ``_t_now.csv`` has just
    ``rre150z0``), which is all the precipitation sensor and weather entity read
    from it.
    """

    _issue_key = _ISSUE_PRECIP_PARSE
    _label = "precipitation"

    async def _fetch(self) -> Observation:
        return await fetch_precip_current(
            self._session, self._station_abbr, cache=self._cache
        )


class ForecastCoordinator(DataUpdateCoordinator[ForecastData]):
    """Refresh the daily local forecast, skipping unchanged runs (ADR-0002).

    Keeps the daily forecast fresh from the newest complete run. When the hourly
    option is on it also refreshes the demanded hourly series into
    :attr:`store` through :attr:`hourly_refresher`, as part of the same tick and
    whether or not anything subscribes (ADR-0008). Entities that show an hour of
    the forecast read the store via :meth:`hourly_forecast` and
    :meth:`~.store.ForecastStore.value_at`.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        session: aiohttp.ClientSession,
        backend: ForecastBackend,
        point: ForecastPoint,
        *,
        hourly_enabled: bool = False,
        hourly_horizon_days: int = DEFAULT_HOURLY_HORIZON_DAYS,
        hourly_cloud_layers: bool = False,
        hourly_temp_percentiles: bool = False,
        hints_store: Store | None = None,
        traffic_store: Store | None = None,
        forecast_store: Store | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"forecast {point.name}",
            update_interval=FORECAST_CHECK_INTERVAL,
        )
        self._session = session
        self._backend = backend
        self._point = point
        # Persisted fetch-ladder hints (issue #133, ADR-0008). The backend keeps
        # its per-file hints in memory; this store lets them survive a restart or
        # reload so the next refresh is not cold. ``None`` (a backend without
        # hints, or a test) simply disables persistence. Restored at setup via
        # :meth:`async_load_hints` and saved (debounced) after every refresh whose
        # hints changed. ``_saved_hints`` is the last snapshot written, so an
        # unchanged tick never schedules a write.
        self._hints_store = hints_store
        self._saved_hints: dict | None = None
        # Whether a persisted hint set was restored at setup; for diagnostics
        # (the raw hints are never dumped — they are kept small, issue #133).
        self.hints_restored = False
        # Daily traffic counters (issue #146): bytes and requests fetched today,
        # fed from the backend after each tick. Persisted per config entry so the
        # sensors survive a restart within the day without resetting to zero.
        self._traffic_store = traffic_store
        self.traffic = DailyTrafficAccumulator()
        # Forecast snapshot (issue #295, ADR-0008 amendment 2026-12-04): restored
        # by :meth:`async_restore_snapshot` at setup and saved, debounced, after a
        # tick that changed it. ``_saved_snapshot_key`` is the change key of the
        # last written (or restored) snapshot.
        self._forecast_store = forecast_store
        self._saved_snapshot_key: dict[str, Any] | None = None
        # Whether a usable snapshot was restored at setup; for diagnostics.
        self.forecast_restored = False
        # What the snapshot's fingerprint must match for it to be restored: the
        # point and every option that changes which hourly series are held.
        self._fingerprint: dict[str, Any] = {
            "point_id": point.point_id,
            "point_type_id": point.point_type_id,
            "hourly_enabled": hourly_enabled,
            "hourly_horizon_days": hourly_horizon_days,
            "cloud_layers": hourly_cloud_layers,
            "temp_percentiles": hourly_temp_percentiles,
        }
        # Timestamp of the run the current daily data came from; exposed for
        # diagnostics and used to skip re-downloading an unchanged run.
        self.last_run: datetime | None = None
        # The run discovered by the latest tick, handed down to every fetch of
        # that tick so nothing below lists STAC again (ADR-0008 section 3).
        self.run: Run | None = None
        # Timestamp of the last successful update; exposed for diagnostics.
        self.last_success: datetime | None = None
        # Day-item caches for conditional run discovery (issue #120, ADR-0008).
        # Two caches survive between ticks so ETag-based 304 responses are
        # possible; they are rotated on a UTC day boundary (today → yesterday).
        self._day_item_date: date | None = None
        self._today_item_cache = CachedResponse(body="")
        self._yesterday_item_cache = CachedResponse(body="")
        # Per-parameter series of the point; the one source for entities that
        # show an hour of the forecast, whichever path fetched it (ADR-0008).
        self.store = ForecastStore()
        # Parameters that currently have an active escalation repair issue, so
        # the issue can be cleared when the streak drops below the threshold.
        self._escalation_issue_params: set[str] = set()
        # One forecast parse-error issue for the daily and the hourly path.
        self._parse_issue = ParseIssue(hass, entry, _ISSUE_FORECAST_PARSE)
        # The eager hourly refresh: the coordinator drives it once per tick from
        # its own refresh, so the demanded files are fetched whenever the option
        # is on, with no dependency on a subscriber (ADR-0008).
        self.hourly_refresher = HourlyRefresher(
            hass,
            backend,
            point,
            self.store,
            enabled=hourly_enabled,
            horizon_days=hourly_horizon_days,
            cloud_layers=hourly_cloud_layers,
            temp_percentiles=hourly_temp_percentiles,
            parse_issue=self._parse_issue,
        )

    async def _async_update_data(self) -> ForecastData:
        # Rotate the day-item caches on a UTC day boundary so the ETag for
        # today's item does not pollute yesterday's URL on the following day.
        today_date = dt_util.utcnow().date()
        if self._day_item_date != today_date:
            self._yesterday_item_cache = self._today_item_cache
            self._today_item_cache = CachedResponse(body="")
            self._day_item_date = today_date

        # The store never forgets an hour on its own (issue #164); drop the
        # passed ones every tick, keeping the running hour.
        self.store.prune(
            dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        )

        try:
            run = await latest_run_from_day_item(
                self._session,
                COLLECTION_FORECAST,
                DAILY_REQUIRED_PARAMS,
                self._today_item_cache,
                self._yesterday_item_cache,
            )
        except OgdParseError as err:
            self._parse_issue.raise_issue()
            raise UpdateFailed(f"forecast run discovery parse failed: {err}") from err
        except OgdConnectionError as err:
            raise UpdateFailed(f"forecast run discovery failed: {err}") from err
        self.run = run

        # An unchanged run means the MB-scale daily files would be identical:
        # skip the download entirely and keep serving what we have (ADR-0002).
        if (
            self.last_run is not None
            and run.timestamp == self.last_run
            and self.data is not None
        ):
            daily = self.data.daily
        else:
            try:
                # The backend downloads the small daily files (plus the
                # point-major wind and zero-degree blocks) and parses them off
                # the event loop; a future per-point backend swaps in here.
                # Pass the hourly horizon so the daily path fetches zprfr0hs
                # with a covering window when the hourly option is on, avoiding
                # a duplicate download of the same file (issue #134).
                bundle = await self._backend.fetch_daily(
                    self._point,
                    run=run,
                    hourly_horizon_days=(
                        self.hourly_refresher.horizon_days
                        if self.hourly_refresher.enabled
                        else None
                    ),
                )
            except OgdParseError as err:
                self._parse_issue.raise_issue()
                raise UpdateFailed(f"daily forecast parse failed: {err}") from err
            except OgdConnectionError as err:
                raise UpdateFailed(f"daily forecast fetch failed: {err}") from err
            daily = bundle.daily
            now = dt_util.utcnow()

            def _file_block(param: str, values: dict[datetime, float | int]) -> None:
                """File a daily-path block series, mirroring zprfr0hs handling.

                A fresh fetch passes its escalation metadata to ``put``; an empty
                ``fetch_meta`` means the daily canary confirmed the run, so the
                stored series is re-stamped with ``confirm`` instead of re-put
                (ADR-0008 section 5, issue #178 for sunshine).
                """
                meta = bundle.fetch_meta.get(param)
                if meta is not None:
                    self.store.put(
                        param,
                        values,
                        run=run.timestamp,
                        fetched_at=now,
                        source="daily",
                        level=meta[0],
                        requests=meta[1],
                        bytes_fetched=meta[2],
                        layout=meta[3],
                    )
                else:
                    self.store.confirm(param, run=run.timestamp, fetched_at=now)

            # Pass escalation-ladder metadata when the backend freshly fetched
            # the block; use confirm() when the daily canary said nothing changed
            # (fetch_meta is empty) so the store keeps the last good provenance.
            _file_block(HOURLY_ZERO_DEGREE, bundle.zero_degree_level)
            _file_block(HOURLY_SUNSHINE, bundle.sunshine_duration)
            self.last_run = run.timestamp

        self._parse_issue.clear()
        # With the hourly option on, refresh the demanded hourly series into the
        # store as part of the coordinator's own tick (ADR-0008): no card,
        # subscription or service call is needed. It swallows its own errors, so
        # an hourly fetch failure keeps the last good series and never fails the
        # daily forecast (ADR-0008 section 1).
        await self.hourly_refresher.async_refresh(run)
        # Sync escalation repair issues once per tick after all paths have
        # written to the store (ADR-0008 section 5).
        self._sync_escalation_issues(run)
        # Persist the backend's fetch hints when this tick changed them, so the
        # next restart is warm (issue #133). Debounced and no-op on no change.
        self._save_hints_if_changed()
        # Persist the forecast state when this tick changed it, so a restart
        # shows it at once (issue #295). The daily list is this tick's, not
        # ``self.data``, which still holds the previous tick's.
        self._save_snapshot_if_changed(daily)
        # Accumulate bytes and requests into the daily traffic counters so the
        # diagnostic sensors can show what today's fetches cost (issue #146).
        # pop_fetch_totals() is duck-typed: a FakeBackend without it is treated as
        # zero traffic.
        pop = getattr(self._backend, "pop_fetch_totals", None)
        if pop is not None:
            b, r = pop()
            local_today = dt_util.now().date()
            if self.traffic.record(b, r, local_today):
                self._save_traffic()
        self.last_success = dt_util.utcnow()
        return ForecastData(daily=daily)

    async def async_load_hints(self) -> None:
        """Restore the backend's fetch-ladder hints from disk.

        Called once before the first refresh so it is already warm. A missing,
        unreadable or corrupt store is treated as "no hints": the ladder starts
        cold, which is correct, never wrong. Kept off the ``ogd`` package
        (ADR-0001) — the backend only exposes plain export/import of dicts.
        """
        if self._hints_store is None:
            return
        import_hints = getattr(self._backend, "import_hints", None)
        if import_hints is None:
            return
        try:
            stored = await self._hints_store.async_load()
        except (HomeAssistantError, ValueError, OSError) as err:
            _LOGGER.debug("stored forecast hints unreadable, starting cold: %s", err)
            return
        if not stored:
            return
        count = import_hints(stored)
        self.hints_restored = count > 0
        # Snapshot what the backend now holds so a following unchanged tick does
        # not re-save the very hints just loaded.
        export = getattr(self._backend, "export_hints", None)
        self._saved_hints = export() if export is not None else None
        _LOGGER.debug("restored %d forecast fetch hint(s) from storage", count)

    def _save_hints_if_changed(self) -> None:
        """Schedule a debounced save when the backend's hints changed.

        Comparing against the last written snapshot keeps a quiet tick — most
        ticks, once positions are learned — from writing at all; only a genuine
        change (a new UTC day's offsets, a re-learned geometry) hits the disk,
        and even then the ``Store`` debounce coalesces bursts of a single run.
        """
        if self._hints_store is None:
            return
        export = getattr(self._backend, "export_hints", None)
        if export is None:
            return
        hints = export()
        if hints == self._saved_hints:
            return
        self._saved_hints = hints
        self._hints_store.async_delay_save(lambda: hints, HINTS_SAVE_DELAY)

    def _snapshot(self, daily: list[DailyForecast]) -> dict[str, Any]:
        """The forecast state to persist, as a JSON-serialisable dict (#295)."""
        export_daily = getattr(self._backend, "export_daily_state", None)
        return {
            "fingerprint": dict(self._fingerprint),
            "last_run": self.last_run.isoformat() if self.last_run else None,
            "daily": [day.to_dict() for day in daily],
            "store": self.store.to_dict(),
            "refresher": self.hourly_refresher.export_stamps(),
            "backend_daily": export_daily() if export_daily is not None else None,
        }

    @staticmethod
    def _snapshot_change_key(snapshot: dict[str, Any]) -> dict[str, Any]:
        """``snapshot`` without the series' hour values.

        Every tick prunes the hour that just passed, so comparing the values
        would write the file once an hour for nothing. A real change to a
        series always moves its provenance (``put`` and ``confirm`` stamp the
        fetch time), so the provenance stands in for the values.
        """
        store = snapshot["store"]
        return {
            **snapshot,
            "store": {
                **store,
                "series": {
                    param: series["provenance"]
                    for param, series in store["series"].items()
                },
            },
        }

    def _save_snapshot_if_changed(self, daily: list[DailyForecast]) -> None:
        """Schedule a debounced snapshot save when this tick changed it (#295)."""
        if self._forecast_store is None:
            return
        snapshot = self._snapshot(daily)
        key = self._snapshot_change_key(snapshot)
        if key == self._saved_snapshot_key:
            return
        self._saved_snapshot_key = key
        self._forecast_store.async_delay_save(lambda: snapshot, HINTS_SAVE_DELAY)

    async def async_restore_snapshot(self) -> bool:
        """Restore the persisted forecast state; return whether it was usable.

        Called once at setup, before any refresh (issue #295, ADR-0008
        amendment 2026-12-04). A snapshot is used only when it parses, was
        taken for this entry's point and hourly options, its run is younger than
        :data:`FORECAST_SNAPSHOT_MAX_AGE`, and at least one of its days is not
        over yet. Anything else is a cold start, logged at debug: a snapshot is
        only ever a head start, a bad one never shows a wrong value.

        When usable, the store (the object the refresher holds), the tier
        stamps, ``last_run`` and the backend's last daily bundle are filled, and
        the daily forecast is published so entities are available at platform
        setup. Passed days and passed hours are dropped.
        """
        if self._forecast_store is None:
            return False
        try:
            stored = await self._forecast_store.async_load()
        except (HomeAssistantError, ValueError, OSError) as err:
            _LOGGER.debug("forecast snapshot unreadable, starting cold: %s", err)
            return False
        if stored is None:
            return False
        try:
            if not isinstance(stored, Mapping):
                raise TypeError("not a mapping")
            if stored["fingerprint"] != self._fingerprint:
                _LOGGER.debug(
                    "forecast snapshot is for another point or other hourly "
                    "options, starting cold"
                )
                return False
            last_run = _aware_utc(stored["last_run"])
            if dt_util.utcnow() - last_run >= FORECAST_SNAPSHOT_MAX_AGE:
                _LOGGER.debug(
                    "forecast snapshot run %s is too old, starting cold",
                    last_run.isoformat(),
                )
                return False
            raw_daily = stored["daily"]
            if not isinstance(raw_daily, list):
                raise TypeError("daily is not a list")
            today = dt_util.now().date()
            daily = [
                day
                for day in (DailyForecast.from_dict(raw) for raw in raw_daily)
                if day.date >= today
            ]
            if not daily:
                _LOGGER.debug("forecast snapshot has only passed days, starting cold")
                return False
            store = ForecastStore.from_dict(stored["store"])
            # All-or-nothing, so the last step that can fail; nothing has been
            # changed before it.
            self.hourly_refresher.import_stamps(stored["refresher"])
        except (AttributeError, KeyError, TypeError, ValueError) as err:
            _LOGGER.debug("forecast snapshot malformed, starting cold: %s", err)
            return False

        store.prune(dt_util.utcnow().replace(minute=0, second=0, microsecond=0))
        self.store.restore_from(store)
        self.last_run = last_run
        import_daily = getattr(self._backend, "import_daily_state", None)
        if import_daily is not None:
            import_daily(stored.get("backend_daily"))
        self.forecast_restored = True
        self.async_set_updated_data(ForecastData(daily=daily))
        # What was just restored is what the file holds, less what has passed,
        # so a following tick that changes nothing does not write it again.
        self._saved_snapshot_key = self._snapshot_change_key(self._snapshot(daily))
        _LOGGER.debug(
            "restored the forecast of run %s from storage", last_run.isoformat()
        )
        return True

    async def async_load_traffic(self) -> None:
        """Restore the daily traffic totals from disk.

        Called once before the first refresh so the sensors start from the
        saved daily total rather than zero when HA restarts mid-day. A missing,
        unreadable or stale (wrong day) store is silently ignored.
        """
        if self._traffic_store is None:
            return
        try:
            stored = await self._traffic_store.async_load()
        except (HomeAssistantError, ValueError, OSError) as err:
            _LOGGER.debug(
                "stored traffic totals unreadable, starting from zero: %s", err
            )
            return
        if not stored:
            return
        self.traffic = DailyTrafficAccumulator.from_dict(stored, dt_util.now().date())
        _LOGGER.debug(
            "restored traffic totals: %d bytes, %d requests",
            self.traffic.bytes_today,
            self.traffic.requests_today,
        )

    @callback
    def async_start_daily_reset(self) -> CALLBACK_TYPE:
        """Reset, save and announce the traffic counters at local midnight.

        The coordinator owns the reset so it happens once, whichever traffic
        sensors are enabled; the sensors only read. Returns the unsubscribe.
        """
        return async_track_time_change(
            self.hass, self._handle_midnight, hour=0, minute=0, second=0
        )

    @callback
    def _handle_midnight(self, _now: datetime) -> None:
        self.traffic.record(0, 0, dt_util.now().date())
        self._save_traffic()
        self.async_update_listeners()

    def _save_traffic(self) -> None:
        """Persist the daily traffic totals immediately.

        Called after every tick that produced new fetches.  Synchronous
        (uses async_delay_save with 0 delay so the Store coalesces writes
        within the same event loop iteration).
        """
        if self._traffic_store is None:
            return
        data = self.traffic.to_dict()
        self._traffic_store.async_delay_save(lambda: data, 0)

    def _sync_escalation_issues(self, run: Run) -> None:
        """Post or clear ``forecast_fetch_escalated_<param>`` repair issues.

        A parameter whose escalation streak reaches :data:`_ESCALATION_THRESHOLD`
        consecutive L3+ fetches raises an issue naming the file and the bytes
        spent on the last fetch, so an upstream re-sort is visible within hours
        (ADR-0008 section 5). The issue is cleared as soon as the streak drops
        below the threshold (the fetch ladder found a cheap strategy again).
        """
        params_with_issue: set[str] = set()
        for param, series in self.store._series.items():
            streak = self.store.escalation_streak(param)
            issue_id = f"{_ISSUE_ESCALATED_PREFIX}{param}"
            if streak >= _ESCALATION_THRESHOLD:
                prov = series.provenance
                file_url = run.assets.get(param, param)
                async_create_issue(
                    self.hass,
                    DOMAIN,
                    issue_id,
                    is_fixable=False,
                    severity=IssueSeverity.WARNING,
                    translation_key="forecast_fetch_escalated",
                    translation_placeholders={
                        "param": param,
                        "file": file_url,
                        "bytes": str(
                            prov.bytes_fetched
                            if prov.bytes_fetched is not None
                            else "unknown"
                        ),
                    },
                )
                params_with_issue.add(param)
            elif param in self._escalation_issue_params:
                async_delete_issue(self.hass, DOMAIN, issue_id)
        # Clear issues for params that are no longer in the store at all.
        for param in self._escalation_issue_params - params_with_issue:
            if param not in self.store._series:
                async_delete_issue(
                    self.hass, DOMAIN, f"{_ISSUE_ESCALATED_PREFIX}{param}"
                )
        self._escalation_issue_params = params_with_issue

    def hourly_forecast(self) -> list[HourlyForecast] | None:
        """Rebuild the hourly forecast from the store, or ``None`` (ADR-0008).

        Reads the store — the single source the eager hourly refresh fills — and
        never triggers a download of its own. Starts at the running hour: the
        store still holds the hours every earlier refresh delivered (issue #92).
        ``None`` when the hourly option is off or nothing has been delivered yet.
        """
        if not self.hourly_refresher.enabled:
            return None
        this_hour = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        # HOURLY_SUNSHINE is always filed by the daily refresh (ADR-0010) and
        # never gates whether an hour renders; add it to the lookup so sunshine
        # minutes flow through to _as_hourly_forecast.
        params = (*self.hourly_refresher.demanded_params, HOURLY_SUNSHINE)
        hourly = hourly_from_store(self.store, params, start=this_hour)
        return hourly or None


class PollenCoordinator(_StationPollCoordinator[PollenObservation]):
    """Poll one pollen station's latest hourly observation (ADR-0005).

    Fetches ``_h_now.csv`` at most once per hour, conditional on the ETag so an
    unchanged file costs only a 304. Raises a HA repair issue on a structural
    parse failure and clears it as soon as parsing succeeds again.
    """

    _issue_key = _ISSUE_POLLEN_PARSE
    _label = "pollen"
    _kind = "pollen"
    _update_interval = POLLEN_UPDATE_INTERVAL

    async def _fetch(self) -> PollenObservation:
        return await fetch_pollen_current(
            self._session, self._station_abbr, cache=self._cache
        )


@dataclass(frozen=True, slots=True)
class ImisData:
    """The IMIS coordinator's payload (ADR-0009).

    ``measurement`` is the newest 30-minute row (measured ``HS`` snow height and
    the other fields the client keeps); ``daily_snow`` is the SNOWPACK-modelled
    daily row (``HN_1D`` new snow over 24 h). Either may be ``None``: the daily
    row is absent for some stations, and the measurement's own fields may be
    ``null`` — a WIND station reports no snow height. ``None`` surfaces as
    ``unknown``; the client never invents a value.
    """

    measurement: ImisMeasurement | None
    daily_snow: ImisDailySnow | None


class ImisCoordinator(DataUpdateCoordinator[ImisData]):
    """Poll one SLF IMIS snow station (ADR-0009, #174).

    Only created for a snow-station entry (ADR-0011), whose IMIS station is its
    mandatory data; a point entry makes no SLF request. Its first refresh is
    non-fatal so an unavailable station never blocks the entry from loading.

    Two endpoints of the pure ``slf`` client are used per the ADR cadence:

    - the station's latest measurement every 30 minutes, conditional (an
      unchanged ETag costs only a 304), keeping just the newest row;
    - the SNOWPACK daily-snow row at most once per local day (and on the first
      refresh), conditional, keeping just the configured station's row.

    A failed daily fetch keeps the last value and must never fail the
    measurement update (ADR-0009). A structural :class:`SlfParseError` posts the
    ``parse_error_imis`` repair issue, cleared as soon as parsing succeeds again;
    a measurement parse error also fails the update so the sensors go
    unavailable, while a daily parse error only keeps the last value.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        session: aiohttp.ClientSession,
        code: str,
        station_name: str,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{code} IMIS snow",
            update_interval=IMIS_UPDATE_INTERVAL,
        )
        self._session = session
        self._code = code
        self.station_name = station_name or code
        # Separate conditional-request caches: the two endpoints have their own
        # ETags, so one must not clobber the other.
        self._measurement_cache = CachedResponse(body="")
        self._daily_cache = CachedResponse(body="")
        # Local date the daily-snow row was last fetched; ``None`` forces a fetch
        # on the first refresh. Only advanced on a successful fetch so a failed
        # day is retried on the next tick (ADR-0009: at most once per day).
        self._daily_date: date | None = None
        self._daily_snow: ImisDailySnow | None = None
        # Timestamp of the last successful update; exposed for diagnostics.
        self.last_success: datetime | None = None
        # Station-outage tracking (ADR-0009 amendment, #187). ``_last_real_time``
        # is the measurement time of the last real measurement seen (``None`` =
        # none since setup); ``_no_data_warned_date`` is the local day the
        # once-a-day silent-station warning was last logged, so a silent station
        # is warned about once per day, not every poll.
        self._no_data_issue_id = f"{_ISSUE_IMIS_NO_DATA_PREFIX}{entry.entry_id}"
        self._parse_issue = ParseIssue(hass, entry, _ISSUE_IMIS_PARSE)
        self._last_real_time: datetime | None = None
        self._no_data_warned_date: date | None = None

    async def _async_update_data(self) -> ImisData:
        no_data = False
        try:
            measurement = await fetch_imis_latest(
                self._session, self._code, cache=self._measurement_cache
            )
        except ImisNoDataError:
            # The station is temporarily silent (HTTP 404 NO_DATA): never an
            # ERROR and never fatal (ADR-0009 amendment, #187). The sensors hold
            # their last value; we warn once a day and raise a repair issue.
            measurement = None
            no_data = True
            self._handle_no_data()
        except SlfParseError as err:
            self._parse_issue.raise_issue()
            raise UpdateFailed(
                f"IMIS {self._code} measurement parse failed: {err}"
            ) from err
        except SlfConnectionError as err:
            raise UpdateFailed(
                f"IMIS {self._code} measurement update failed: {err}"
            ) from err

        # A real measurement arrived: record its time and clear any outage state
        # (repair issue and the once-a-day warning gate) so a station that came
        # back is reported as recovered (ADR-0009 amendment, #187).
        if not no_data:
            self._last_real_time = measurement.time
            self._clear_no_data()

        # Daily snow: at most once per local day (and on the first refresh). A
        # failure keeps the last value and never fails the measurement update.
        daily_parse_error = False
        today = dt_util.now().date()
        if self._daily_date != today:
            try:
                self._daily_snow = await fetch_imis_daily_snow(
                    self._session, self._code, cache=self._daily_cache
                )
                self._daily_date = today
            except SlfParseError as err:
                daily_parse_error = True
                self._parse_issue.raise_issue()
                _LOGGER.warning("IMIS %s daily-snow parse failed: %s", self._code, err)
            except SlfConnectionError as err:
                _LOGGER.warning("IMIS %s daily-snow fetch failed: %s", self._code, err)

        # Clear the repair issue only when nothing failed structurally this tick;
        # a daily parse error keeps it posted without failing the measurement.
        if not daily_parse_error:
            self._parse_issue.clear()
        self.last_success = dt_util.utcnow()
        return ImisData(measurement=measurement, daily_snow=self._daily_snow)

    def _handle_no_data(self) -> None:
        """React to a silent station (HTTP 404 NO_DATA) (ADR-0009 amendment).

        Logs a warning at most once per local day while the station stays silent
        (never every poll, never at ERROR) and posts the ``imis_no_data`` repair
        issue as soon as ``NO_DATA`` is seen. Only the configured station is ever
        reported: this runs solely for this entry's own station.
        """
        last = (
            self._last_real_time.isoformat()
            if self._last_real_time is not None
            else None
        )
        today = dt_util.now().date()
        if self._no_data_warned_date != today:
            self._no_data_warned_date = today
            _LOGGER.warning(
                "SLF IMIS snow station %s (%s) has delivered no data; "
                "holding the last value (last real value: %s)",
                self.station_name,
                self._code,
                last if last is not None else "none since setup",
            )
        async_create_issue(
            self.hass,
            DOMAIN,
            self._no_data_issue_id,
            is_fixable=False,
            severity=IssueSeverity.WARNING,
            translation_key="imis_no_data",
            translation_placeholders={
                "name": self.station_name,
                "code": self._code,
                "last": last if last is not None else "never",
            },
        )

    def _clear_no_data(self) -> None:
        """Clear the silent-station state once a real value returns.

        Deletes the repair issue and resets the once-a-day warning gate so a
        later outage is reported afresh. Idempotent: safe to call every tick.
        """
        self._no_data_warned_date = None
        async_delete_issue(self.hass, DOMAIN, self._no_data_issue_id)
