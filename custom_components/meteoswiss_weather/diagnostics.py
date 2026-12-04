"""Diagnostics support for MeteoSwiss Weather.

Exposes config entry data, coordinator state and the cached HTTP validators.
The postal code is location-identifying, so the ``TO_REDACT`` set removes it
via :func:`~homeassistant.components.diagnostics.async_redact_data`.

Exponential back-off for transient connection errors is handled by
:class:`~homeassistant.helpers.update_coordinator.DataUpdateCoordinator`
automatically (see coordinator.py); no separate diagnostics entry is needed.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import MeteoSwissConfigEntry, SnowStationRuntimeData

# Keys whose values reveal the user's location and must not appear in reports.
_TO_REDACT = {"postal_code", "lat", "lon"}


def _imis_block(runtime: SnowStationRuntimeData) -> dict[str, Any]:
    """The IMIS coordinator diagnostics block, shared by both entry types."""
    ic = runtime.imis_coordinator
    return {
        "station_code": ic._code,
        "station_name": runtime.imis_station_name,
        "elevation": runtime.imis_station_elevation,
        "last_update_success": ic.last_update_success,
        "last_success": (
            ic.last_success.isoformat() if ic.last_success else None
        ),
        "last_exception": (str(ic.last_exception) if ic.last_exception else None),
        "measurement_etag": ic._measurement_cache.etag,
        "daily_etag": ic._daily_cache.etag,
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MeteoSwissConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry.

    A snow-station entry (ADR-0011) has only an IMIS coordinator, so its report
    carries the entry data plus the IMIS block and nothing else.
    """
    runtime = entry.runtime_data
    if isinstance(runtime, SnowStationRuntimeData):
        return async_redact_data(
            {
                "entry": {
                    "data": dict(entry.data),
                    "options": dict(entry.options),
                },
                "imis_coordinator": _imis_block(runtime),
            },
            _TO_REDACT,
        )

    sc = runtime.station_coordinator
    fc = runtime.forecast_coordinator
    pc = runtime.precip_coordinator

    return async_redact_data(
        {
            "entry": {
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            "point": {
                "point_id": runtime.point.point_id,
                "point_type_id": runtime.point.point_type_id,
                "postal_code": runtime.point.postal_code,
                "name": runtime.point.name,
                "lat": runtime.point.lat,
                "lon": runtime.point.lon,
                "height_masl": runtime.point.height_masl,
            },
            "station_abbr": runtime.station_abbr,
            "station_coordinator": {
                "last_update_success": sc.last_update_success,
                "last_success": (
                    sc.last_success.isoformat() if sc.last_success else None
                ),
                "last_exception": (
                    str(sc.last_exception) if sc.last_exception else None
                ),
                "cache_etag": sc._cache.etag,
                "cache_last_modified": sc._cache.last_modified,
            },
            "forecast_coordinator": {
                "last_update_success": fc.last_update_success,
                "last_success": (
                    fc.last_success.isoformat() if fc.last_success else None
                ),
                "last_exception": (
                    str(fc.last_exception) if fc.last_exception else None
                ),
                "last_run": fc.last_run.isoformat() if fc.last_run else None,
                # Per-parameter series of the point and which path delivered
                # them (ADR-0008).
                "store": fc.store.as_diagnostics(fc.last_run),
                # Whether the backend's fetch hints were restored from storage at
                # setup (issue #133). The raw hints are deliberately not dumped —
                # they are kept small; this only reports that a warm start
                # happened.
                "hints_restored": fc.hints_restored,
                # Whether the forecast was restored from the snapshot at setup
                # (issue #295); the snapshot itself is not dumped.
                "forecast_restored": fc.forecast_restored,
                "hourly": {
                    "enabled": fc.hourly_refresher.enabled,
                    "last_fetch": (
                        fc.hourly_refresher.last_fetch.isoformat()
                        if fc.hourly_refresher.last_fetch
                        else None
                    ),
                },
            },
            # Optional precipitation station (ADR-0006): only present when set.
            "precip_coordinator": (
                {
                    "station_abbr": pc._station_abbr,
                    "station_name": runtime.precip_station_name,
                    "last_update_success": pc.last_update_success,
                    "last_success": (
                        pc.last_success.isoformat() if pc.last_success else None
                    ),
                    "last_exception": (
                        str(pc.last_exception) if pc.last_exception else None
                    ),
                    "cache_etag": pc._cache.etag,
                    "cache_last_modified": pc._cache.last_modified,
                }
                if pc is not None
                else None
            ),
        },
        _TO_REDACT,
    )
