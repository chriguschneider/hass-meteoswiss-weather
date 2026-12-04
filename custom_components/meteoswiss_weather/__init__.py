"""MeteoSwiss Weather: Home Assistant integration on the official Open Data platform.

Sets up the two data coordinators (ADR-0002) and stores them, together with
the resolved forecast point, station and forecast backend, on
``entry.runtime_data``. The weather and sensor platforms consume that handle.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.issue_registry import async_delete_issue
from homeassistant.helpers.selector import ConfigEntrySelector
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ENTRY_TYPE,
    CONF_HOURLY_CLOUD_LAYERS,
    CONF_HOURLY_FORECAST,
    CONF_HOURLY_HORIZON_DAYS,
    CONF_HOURLY_TEMP_PERCENTILES,
    CONF_IMIS_STATION_CODE,
    CONF_IMIS_STATION_ELEVATION,
    CONF_IMIS_STATION_NAME,
    CONF_POINT_HEIGHT,
    CONF_POINT_ID,
    CONF_POINT_NAME,
    CONF_POINT_TYPE_ID,
    CONF_POLLEN,
    CONF_POLLEN_STATION,
    CONF_POSTAL_CODE,
    CONF_PRECIP_STATION_ABBR,
    CONF_PRECIP_STATION_NAME,
    CONF_STATION_ABBR,
    DEFAULT_HOURLY_HORIZON_DAYS,
    DOMAIN,
    ENTRY_TYPE_SNOW_STATION,
    FORECAST_STORAGE_KEY,
    FORECAST_STORAGE_VERSION,
    HINTS_STORAGE_KEY,
    HINTS_STORAGE_VERSION,
    INVENTORY_CACHE_TTL,
    TRAFFIC_STORAGE_KEY,
    TRAFFIC_STORAGE_VERSION,
)
from .coordinator import (
    PARSE_ISSUE_KEYS,
    ForecastCoordinator,
    ImisCoordinator,
    PollenCoordinator,
    PrecipStationCoordinator,
    StationCoordinator,
    parse_issue_id,
)
from .history import async_import_history
from .ogd import (
    BulkCsvBackend,
    ForecastBackend,
    ForecastPoint,
    OgdError,
    fetch_datainventory,
    fetch_points,
    fetch_pollen_datainventory,
)
from .ogd.const import OGD_MAX_CONCURRENT_REQUESTS

# ``import_history`` service (B12b, ADR-0007): a one-off, user-triggered import
# of a station's official hourly history into long-term statistics. Nothing polls
# the history files — this is the only recurring-budget exception, and it only
# runs when the user calls it.
SERVICE_IMPORT_HISTORY = "import_history"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_START = "start"
ATTR_END = "end"

_IMPORT_HISTORY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): ConfigEntrySelector(
            {"integration": DOMAIN}
        ),
        vol.Optional(ATTR_START): cv.datetime,
        vol.Optional(ATTR_END): cv.datetime,
    }
)

_LOGGER = logging.getLogger(__name__)

# Seam for tests: replace with a FakeBackend to run without network I/O.
# A future OGC Features backend (announced by MeteoSwiss for end-2026) will
# land here as well, keeping the swap out of the coordinator and entities.
_backend_factory: Callable[[aiohttp.ClientSession], ForecastBackend] = BulkCsvBackend

# A point entry (postal code / mountain) carries the weather entity and the
# station sensors; a snow-station entry (ADR-0011) carries only sensors. The
# platform list is chosen per entry type at setup, unload and remove.
PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.WEATHER]
SNOW_STATION_PLATFORMS: list[Platform] = [Platform.SENSOR]


@dataclass
class MeteoSwissRuntimeData:
    """Everything a point entry's platforms need, hung off ``entry.runtime_data``."""

    station_coordinator: StationCoordinator
    forecast_coordinator: ForecastCoordinator
    point: ForecastPoint
    station_abbr: str
    backend: ForecastBackend
    # Parameter codes the chosen station actually measures, from the data
    # inventory (issue #46). ``None`` means the inventory was unavailable;
    # sensor.py falls back to creating all sensors in that case.
    station_parameters: frozenset[str] | None
    # Pollen coordinator; ``None`` when the pollen option is off (ADR-0005).
    pollen_coordinator: PollenCoordinator | None
    # Taxon codes the pollen station actually measures (from the inventory).
    # ``None`` means inventory was unavailable or pollen is off; sensor.py
    # creates all known sensors as a fallback when pollen is on.
    pollen_inventory: frozenset[str] | None
    # Optional precipitation-only station (ADR-0006, #70): ``None`` unless the
    # user picked one. When set, the precipitation sensor and the weather
    # entity's current precipitation read from it instead of the main station.
    precip_coordinator: PrecipStationCoordinator | None
    precip_station_name: str


@dataclass
class SnowStationRuntimeData:
    """Runtime handle for a snow-station entry (ADR-0011).

    A snow-station entry sets up only the IMIS coordinator and the sensor
    platform: no weather entity and no MeteoSwiss request of any kind. The
    sensors live on a device of the station itself (``imis-<code>``), carrying
    its name and elevation.
    """

    imis_coordinator: ImisCoordinator
    imis_station_code: str
    imis_station_name: str
    imis_station_elevation: float | None


type MeteoSwissConfigEntry = ConfigEntry[
    MeteoSwissRuntimeData | SnowStationRuntimeData
]


def _platforms_for(entry: ConfigEntry) -> list[Platform]:
    """The platform list for an entry, by its type (ADR-0011)."""
    if entry.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_SNOW_STATION:
        return SNOW_STATION_PLATFORMS
    return PLATFORMS


def _hints_store(hass: HomeAssistant, entry: ConfigEntry) -> Store:
    """The per-entry store for the backend's persisted fetch hints.

    Keyed by entry id so two entries never share offsets, and versioned so a
    future hint-shape change can migrate cleanly. Lives under ``.storage/`` and
    is removed with the entry (:func:`async_remove_entry`).
    """
    return Store(hass, HINTS_STORAGE_VERSION, f"{HINTS_STORAGE_KEY}.{entry.entry_id}")


def _traffic_store(hass: HomeAssistant, entry: ConfigEntry) -> Store:
    """The per-entry store for the daily traffic totals.

    Persists today's bytes and requests so the diagnostic sensors survive a
    restart within the day without resetting to zero.  Keyed by entry id and
    removed with the entry.
    """
    key = f"{TRAFFIC_STORAGE_KEY}.{entry.entry_id}"
    return Store(hass, TRAFFIC_STORAGE_VERSION, key)


def _forecast_store(hass: HomeAssistant, entry: ConfigEntry) -> Store:
    """The per-entry store for the forecast snapshot (issue #295, ADR-0008).

    Holds the last forecast so a restart shows it at once and refreshes it in
    the background. Keyed by entry id and removed with the entry.
    """
    key = f"{FORECAST_STORAGE_KEY}.{entry.entry_id}"
    return Store(hass, FORECAST_STORAGE_VERSION, key)


def _point_from_entry(entry: ConfigEntry) -> ForecastPoint:
    """Rebuild the forecast point from the entry (no network at startup).

    The config flow already resolved the point; the daily parser keys on
    ``(point_id, point_type_id)`` only (docs/ogd.md §E4), so the coordinates
    are not needed at runtime and are not stored in the entry. Rebuilding
    here keeps setup independent of upstream availability.
    """
    data = entry.data
    return ForecastPoint(
        point_id=int(data[CONF_POINT_ID]),
        point_type_id=int(data[CONF_POINT_TYPE_ID]),
        postal_code=str(data.get(CONF_POSTAL_CODE, "")),
        name=str(data.get(CONF_POINT_NAME, "")),
        lat=0.0,
        lon=0.0,
        height_masl=data.get(CONF_POINT_HEIGHT),
    )


async def _async_migrate_point_height(
    hass: HomeAssistant, entry: ConfigEntry, session: aiohttp.ClientSession
) -> None:
    """Persist the point height for entries created before it was stored.

    One ``fetch_points`` lookup per entry: the key is written (even as ``None``
    when the CSV has no height) only after a successful fetch, so a failed
    fetch is retried on the next start and a successful one never repeats.
    """
    if CONF_POINT_HEIGHT in entry.data:
        return
    key = (int(entry.data[CONF_POINT_ID]), int(entry.data[CONF_POINT_TYPE_ID]))
    try:
        points = await fetch_points(session)
    except OgdError as err:
        _LOGGER.debug("Could not look up the height of point %s: %s", key, err)
        return
    height = next(
        (
            p.height_masl
            for p in points
            if (p.point_id, p.point_type_id) == key
        ),
        None,
    )
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_POINT_HEIGHT: height}
    )


@dataclass
class _InventorySlot:
    """One shared data inventory: the last good result and any in-flight fetch."""

    fetched_at: datetime | None = None
    value: dict[str, frozenset[str]] | None = None
    task: asyncio.Task[dict[str, frozenset[str]]] | None = None


def _build_backend(
    hass: HomeAssistant, session: aiohttp.ClientSession
) -> ForecastBackend:
    """Build the forecast backend for one entry.

    Every ``BulkCsvBackend`` of the instance shares one request limiter, so the
    cap of ``OGD_MAX_CONCURRENT_REQUESTS`` in flight holds across all config
    entries and not per entry (issue #296, ADR-0008). The semaphore is created
    lazily, lives in ``hass.data`` across reloads and holds no state to clear.
    A replaced factory (tests, a future backend) is called with the session only
    and gets no shared limiter, so a future backend must enforce
    ``OGD_MAX_CONCURRENT_REQUESTS`` across entries itself.
    """
    if _backend_factory is not BulkCsvBackend:
        return _backend_factory(session)
    domain_data = hass.data.setdefault(DOMAIN, {})
    limiter = domain_data.get("request_limiter")
    if limiter is None:
        limiter = domain_data["request_limiter"] = asyncio.Semaphore(
            OGD_MAX_CONCURRENT_REQUESTS
        )
    return BulkCsvBackend(session, limiter=limiter)


async def _async_shared_inventory(
    hass: HomeAssistant,
    name: str,
    fetch: Callable[[], Awaitable[dict[str, frozenset[str]]]],
) -> dict[str, frozenset[str]]:
    """Fetch a data inventory once per instance, shared between config entries.

    Entries setting up at the same time await one in-flight fetch; a successful
    result is reused for ``INVENTORY_CACHE_TTL``. A failure is not cached and
    propagates to every waiter, so the next entry or reload tries again.
    """
    slots: dict[str, _InventorySlot] = hass.data.setdefault(DOMAIN, {}).setdefault(
        "inventories", {}
    )
    slot = slots.setdefault(name, _InventorySlot())
    now = dt_util.utcnow()
    if (
        slot.value is not None
        and slot.fetched_at is not None
        and now - slot.fetched_at < INVENTORY_CACHE_TTL
    ):
        return slot.value

    if slot.task is None:

        async def _run() -> dict[str, frozenset[str]]:
            result = await fetch()
            slot.value = result
            slot.fetched_at = dt_util.utcnow()
            return result

        slot.task = hass.async_create_task(_run(), f"meteoswiss {name} inventory")
    task = slot.task
    try:
        # Shield so one entry's cancellation does not cancel the others' fetch.
        return await asyncio.shield(task)
    finally:
        # Cleared here, not inside the task: Home Assistant starts tasks eagerly,
        # so a fetch that fails without suspending finishes before ``slot.task``
        # is assigned and would otherwise leave a finished task behind.
        if task.done() and slot.task is task:
            slot.task = None


async def _async_station_parameters(
    hass: HomeAssistant, session: aiohttp.ClientSession, station_abbr: str
) -> frozenset[str] | None:
    """Parameters the station measures; ``None`` when the inventory is unavailable."""
    try:
        inventory = await _async_shared_inventory(
            hass, "smn", lambda: fetch_datainventory(session)
        )
    except OgdError:
        return None
    return inventory.get(station_abbr.upper())


async def _async_pollen_setup(
    hass: HomeAssistant,
    session: aiohttp.ClientSession,
    pollen_coordinator: PollenCoordinator,
    pollen_abbr: str,
) -> frozenset[str] | None:
    """Refresh the pollen coordinator and look up the station's taxa (non-fatal)."""

    async def _inventory() -> frozenset[str] | None:
        try:
            inventory = await _async_shared_inventory(
                hass, "pollen", lambda: fetch_pollen_datainventory(session)
            )
        except OgdError:
            return None
        return inventory.get(pollen_abbr.upper())

    _, taxa = await asyncio.gather(pollen_coordinator.async_refresh(), _inventory())
    return taxa


async def async_setup_entry(
    hass: HomeAssistant, entry: MeteoSwissConfigEntry
) -> bool:
    """Set up a config entry: build the coordinators and do the first refresh.

    A snow-station entry (ADR-0011) takes a separate, SLF-only path: no
    MeteoSwiss coordinator is built and no ``data.geo.admin.ch`` request is
    made. A point entry (postal code / mountain) is set up as before, and
    ignores any ``imis_station_*`` keys left in its data by v0.5.0–v0.6.2.
    """
    # Parse-error issues are per entry (``f"{key}_{entry_id}"``, issue #251); ids
    # from versions up to v0.10.1 were the bare key, delete them so no orphan
    # survives an update. Idempotent, so running it per entry is harmless.
    for key in PARSE_ISSUE_KEYS:
        async_delete_issue(hass, DOMAIN, key)

    if entry.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_SNOW_STATION:
        return await _async_setup_snow_station_entry(hass, entry)

    session = async_get_clientsession(hass)
    await _async_migrate_point_height(hass, entry, session)
    point = _point_from_entry(entry)
    station_abbr = str(entry.data[CONF_STATION_ABBR])
    backend = _build_backend(hass, session)
    hourly_enabled = bool(entry.options.get(CONF_HOURLY_FORECAST, False))
    hourly_horizon_days = int(
        entry.options.get(CONF_HOURLY_HORIZON_DAYS, DEFAULT_HOURLY_HORIZON_DAYS)
    )
    # B9/B11 gated date-major additions (issue #69). Only meaningful with the
    # hourly opt-in on; each turns on extra expensive files, so both default off.
    hourly_cloud_layers = hourly_enabled and bool(
        entry.options.get(CONF_HOURLY_CLOUD_LAYERS, False)
    )
    hourly_temp_percentiles = hourly_enabled and bool(
        entry.options.get(CONF_HOURLY_TEMP_PERCENTILES, False)
    )

    station_coordinator = StationCoordinator(hass, entry, session, station_abbr)
    forecast_coordinator = ForecastCoordinator(
        hass,
        entry,
        session,
        backend,
        point,
        hourly_enabled=hourly_enabled,
        hourly_horizon_days=hourly_horizon_days,
        hourly_cloud_layers=hourly_cloud_layers,
        hourly_temp_percentiles=hourly_temp_percentiles,
        hints_store=_hints_store(hass, entry),
        traffic_store=_traffic_store(hass, entry),
        forecast_store=_forecast_store(hass, entry),
    )

    # Restore the backend's fetch-ladder hints before the first refresh so it is
    # warm (issue #133): a cold refresh re-discovers positions known a minute
    # before the restart. A missing or corrupt store just starts cold.
    await forecast_coordinator.async_load_hints()
    # Restore today's traffic totals so the diagnostic sensors survive a restart
    # within the day without resetting to zero (issue #146).
    await forecast_coordinator.async_load_traffic()
    # Restore the last forecast (issue #295, ADR-0008 amendment 2026-12-04).
    forecast_restored = await forecast_coordinator.async_restore_snapshot()
    entry.async_on_unload(forecast_coordinator.async_start_daily_reset())

    # A first-refresh failure raises ConfigEntryNotReady so HA retries setup.
    # This holds for the station and for a cold-start forecast; a background
    # refresh after a restore raises nothing and keeps the restored data.
    # The station observation always blocks: a measurement from before the
    # restart must not be shown as current.
    await station_coordinator.async_config_entry_first_refresh()
    if forecast_restored:
        # The entities already have the restored forecast, so the normal tick
        # runs in the background: it never delays setup or Home Assistant's
        # start, is cancelled on unload, and a failure keeps the restored data.
        entry.async_create_background_task(
            hass,
            forecast_coordinator.async_refresh(),
            f"{DOMAIN} forecast refresh {entry.entry_id}",
        )
    else:
        await forecast_coordinator.async_config_entry_first_refresh()

    # The remaining fetches are all non-fatal, so they run concurrently:
    # - the data inventory tells which parameters the station measures; if it is
    #   unavailable, sensor.py creates all sensors as a safe fallback;
    # - pollen (ADR-0005) is opt-in, an unavailable pollen station must not block
    #   the entry;
    # - the optional precipitation-only station (ADR-0006, #70) is a second
    #   10-minute conditional poll, non-fatal for the same reason.
    pollen_coordinator: PollenCoordinator | None = None
    pollen_abbr = ""
    if entry.options.get(CONF_POLLEN):
        pollen_abbr = str(entry.options.get(CONF_POLLEN_STATION, ""))
        if pollen_abbr:
            pollen_coordinator = PollenCoordinator(hass, entry, session, pollen_abbr)

    precip_coordinator: PrecipStationCoordinator | None = None
    precip_abbr = str(entry.data.get(CONF_PRECIP_STATION_ABBR, ""))
    precip_name = str(entry.data.get(CONF_PRECIP_STATION_NAME, ""))
    if precip_abbr:
        precip_coordinator = PrecipStationCoordinator(
            hass, entry, session, precip_abbr
        )

    async def _no_pollen() -> None:
        return None

    async def _no_precip() -> None:
        return None

    station_parameters, pollen_inventory, _ = await asyncio.gather(
        _async_station_parameters(hass, session, station_abbr),
        (
            _async_pollen_setup(hass, session, pollen_coordinator, pollen_abbr)
            if pollen_coordinator is not None
            else _no_pollen()
        ),
        (
            precip_coordinator.async_refresh()
            if precip_coordinator is not None
            else _no_precip()
        ),
    )

    entry.runtime_data = MeteoSwissRuntimeData(
        station_coordinator=station_coordinator,
        forecast_coordinator=forecast_coordinator,
        point=point,
        station_abbr=station_abbr,
        backend=backend,
        station_parameters=station_parameters,
        pollen_coordinator=pollen_coordinator,
        pollen_inventory=pollen_inventory,
        precip_coordinator=precip_coordinator,
        precip_station_name=precip_name or precip_abbr,
    )

    # An options change (the hourly-forecast toggle) reloads the entry so the
    # coordinator and the weather entity pick up the new feature set (ADR-0002).
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_setup_snow_station_entry(
    hass: HomeAssistant, entry: MeteoSwissConfigEntry
) -> bool:
    """Set up a snow-station entry (ADR-0011): IMIS coordinator and sensors only.

    No MeteoSwiss coordinator is created and no ``data.geo.admin.ch`` request is
    made — the only upstream is ``measurement-api.slf.ch`` (ADR-0009). The first
    refresh is non-fatal: an
    unavailable station must not block the entry from loading, and the snow
    sensors hold a placeholder until a real value arrives (ADR-0009 amendment).
    """
    session = async_get_clientsession(hass)
    imis_code = str(entry.data[CONF_IMIS_STATION_CODE])
    imis_name = str(entry.data.get(CONF_IMIS_STATION_NAME, "")) or imis_code
    imis_elevation_raw = entry.data.get(CONF_IMIS_STATION_ELEVATION)
    imis_elevation = (
        float(imis_elevation_raw) if imis_elevation_raw is not None else None
    )

    imis_coordinator = ImisCoordinator(hass, entry, session, imis_code, imis_name)
    await imis_coordinator.async_refresh()

    entry.runtime_data = SnowStationRuntimeData(
        imis_coordinator=imis_coordinator,
        imis_station_code=imis_code,
        imis_station_name=imis_name,
        imis_station_elevation=imis_elevation,
    )

    await hass.config_entries.async_forward_entry_setups(
        entry, SNOW_STATION_PLATFORMS
    )
    return True


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the domain-level services once, independent of any entry."""
    _async_register_services(hass)
    return True


@callback
def _async_register_services(hass: HomeAssistant) -> None:
    """Register the domain-level ``import_history`` service."""
    async def _async_import_history(call: ServiceCall) -> None:
        """Import a station's official hourly history into long-term statistics.

        Defaults to the current year when no range is given (ADR-0007). Reports
        the outcome as a persistent notification; a fetch/parse error names the
        offending file. A one-off traffic exception outside the ADR-0002 budget.
        """
        entry_id = call.data[ATTR_CONFIG_ENTRY_ID]
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entry_not_found",
                translation_placeholders={"entry_id": str(entry_id)},
            )
        if entry.state is not ConfigEntryState.LOADED:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entry_not_loaded",
                translation_placeholders={"title": entry.title},
            )
        if CONF_STATION_ABBR not in entry.data:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entry_without_station",
                translation_placeholders={"title": entry.title},
            )

        now = dt_util.utcnow()
        # Default range is the current year; a naive user input is read as local
        # time (Home Assistant's convention) and converted to UTC to match the
        # history timestamps.
        start_in = call.data.get(ATTR_START)
        end_in = call.data.get(ATTR_END)
        start = (
            dt_util.as_utc(start_in)
            if start_in
            else datetime(now.year, 1, 1, tzinfo=UTC)
        )
        end = dt_util.as_utc(end_in) if end_in else now
        if end < start:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="end_before_start",
            )

        station_abbr = str(entry.data[CONF_STATION_ABBR])
        try:
            await async_import_history(hass, entry, station_abbr, start, end)
        except OgdError as err:
            # The shared layer already posted the failure notification.
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="import_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT_HISTORY,
        _async_import_history,
        schema=_IMPORT_HISTORY_SCHEMA,
    )


async def _async_reload_entry(
    hass: HomeAssistant, entry: MeteoSwissConfigEntry
) -> None:
    """Reload the entry when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(
    hass: HomeAssistant, entry: MeteoSwissConfigEntry
) -> bool:
    """Unload a config entry.

    The entry's parse-error repair issues go with it: nothing polls for it any
    more, so nothing would clear them. A reload re-raises them on the next poll
    if the file is still unparsable.
    """
    unloaded = await hass.config_entries.async_unload_platforms(
        entry, _platforms_for(entry)
    )
    if unloaded:
        for key in PARSE_ISSUE_KEYS:
            async_delete_issue(hass, DOMAIN, parse_issue_id(key, entry.entry_id))
    return unloaded


async def async_remove_entry(
    hass: HomeAssistant, entry: MeteoSwissConfigEntry
) -> None:
    """Drop the entry's persisted stores when the entry is removed.

    The hints (issue #133), the traffic totals (issue #146) and the forecast
    snapshot (issue #295) are per-entry caches that are meaningless once the
    entry is gone, so the store files are removed rather than left behind under
    ``.storage/``.
    """
    await _hints_store(hass, entry).async_remove()
    await _traffic_store(hass, entry).async_remove()
    await _forecast_store(hass, entry).async_remove()
