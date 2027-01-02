"""Persisting the forecast across restarts (issue #295, ADR-0008 amendment).

The forecast coordinator saves its state (the store, the daily forecast, the
hourly tiers' stamps and the backend's last daily bundle) per config entry and
restores it at setup, so a restart shows the forecast at once and refreshes it
in the background. These tests exercise the wiring: a real first start writes
the snapshot from the fixtures, the entry is unloaded, and the second start
reads it back — what a Home Assistant restart does. Upstream is replayed from
the fixtures; the snapshot is edited in ``hass_storage`` for the other cases.
"""

from __future__ import annotations

import asyncio
import copy
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from freezegun import freeze_time
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    flush_store,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.meteoswiss_weather import coordinator as coordinator_module
from custom_components.meteoswiss_weather.const import (
    CONF_HOURLY_FORECAST,
    CONF_HOURLY_HORIZON_DAYS,
    CONF_POINT_ID,
    CONF_POINT_NAME,
    CONF_POINT_TYPE_ID,
    CONF_POSTAL_CODE,
    CONF_STATION_ABBR,
    CONF_STATION_NAME,
    DOMAIN,
    FORECAST_STORAGE_KEY,
)
from custom_components.meteoswiss_weather.ogd import OgdConnectionError
from custom_components.meteoswiss_weather.ogd.const import (
    DAILY_TEMP_MAX,
    HOURLY_SYMBOL,
    HOURLY_TEMPERATURE,
    HOURLY_WIND_SPEED,
)

_ENTITY_ID = "weather.koniz"
# The fixture run (202608270200), and the time the first start runs at.
_T0 = datetime(2026, 8, 27, 2, 0, tzinfo=UTC)
# Forecast data files of the fixture run (the STAC day item is not one).
_FORECAST_CSV = "ogd-local-forecasting/20260827-ch/vnut12.lssw."
_DISCOVERY = "latest_run_from_day_item"


def _entry(options: dict[str, Any] | None = None) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_POINT_ID: 309800,
            CONF_POINT_TYPE_ID: 2,
            CONF_POSTAL_CODE: "3098",
            CONF_POINT_NAME: "Köniz",
            CONF_STATION_ABBR: "BER",
            CONF_STATION_NAME: "Bern / Zollikofen",
        },
        options=options or {},
        title="Köniz",
        unique_id="2-309800",
    )


@pytest.fixture
def config_entry() -> MockConfigEntry:
    return _entry()


@pytest.fixture
def hourly_config_entry() -> MockConfigEntry:
    return _entry({CONF_HOURLY_FORECAST: True})


def _key(entry: MockConfigEntry) -> str:
    return f"{FORECAST_STORAGE_KEY}.{entry.entry_id}"


async def _first_start(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set the entry up cold, write every store to disk, unload it."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    fc = entry.runtime_data.forecast_coordinator
    assert fc.forecast_restored is False
    for store in (fc._hints_store, fc._traffic_store, fc._forecast_store):
        await flush_store(store)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def _restart(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _edit(
    hass_storage: dict, entry: MockConfigEntry, edit: Callable[[Any], Any]
) -> None:
    """Replace the stored snapshot by ``edit(copy_of_it)``."""
    data = copy.deepcopy(hass_storage[_key(entry)]["data"])
    hass_storage[_key(entry)]["data"] = edit(data)


def _shift(raw: str | None, delta: timedelta) -> str | None:
    if raw is None:
        return None
    return (datetime.fromisoformat(raw) + delta).isoformat()


def _older_run(data: dict, delta: timedelta = timedelta(hours=-3)) -> dict:
    """Make the snapshot look taken from a run ``delta`` before the fixture's."""
    data["last_run"] = _shift(data["last_run"], delta)
    for series in data["store"]["series"].values():
        series["provenance"]["run"] = _shift(series["provenance"]["run"], delta)
    for name in ("date_major_run", "point_major_run"):
        data["refresher"][name] = _shift(data["refresher"][name], delta)
    return data


def _forecast_csvs(mock: AiohttpClientMocker, since: int) -> list[str]:
    """Parameters of the forecast CSVs requested after call number ``since``."""
    return [
        str(url).rsplit(".", 2)[-2]
        for _method, url, *_ in mock.mock_calls[since:]
        if _FORECAST_CSV in str(url)
    ]


def _discoveries(mock: AiohttpClientMocker, since: int) -> int:
    return sum(
        1
        for _method, url, *_ in mock.mock_calls[since:]
        if "/collections/ch.meteoschweiz.ogd-local-forecasting/items/" in str(url)
    )


async def _forecasts(hass: HomeAssistant, kind: str) -> list[dict[str, Any]]:
    response = await hass.services.async_call(
        "weather",
        "get_forecasts",
        {"entity_id": _ENTITY_ID, "type": kind},
        blocking=True,
        return_response=True,
    )
    return response[_ENTITY_ID]["forecast"]


class _HeldDiscovery:
    """Hold the run discovery open until :meth:`release`, then run it."""

    def __init__(self) -> None:
        self._gate = asyncio.Event()
        self._real = getattr(coordinator_module, _DISCOVERY)
        self.entered = False

    async def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.entered = True
        await self._gate.wait()
        return await self._real(*args, **kwargs)

    def release(self) -> None:
        self._gate.set()


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------


async def test_same_run_restores_and_fetches_no_csv(
    hass: HomeAssistant,
    hourly_config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A restart on the snapshot's run serves it and fetches the discovery only."""
    entry = hourly_config_entry
    with freeze_time(_T0):
        await _first_start(hass, entry)
        since = len(mock_ogd.mock_calls)

        await _restart(hass, entry)
        fc = entry.runtime_data.forecast_coordinator
        assert fc.forecast_restored is True
        assert hass.states.get(_ENTITY_ID).state != STATE_UNAVAILABLE

        await hass.async_block_till_done(wait_background_tasks=True)
        assert fc.last_update_success is True
        assert _forecast_csvs(mock_ogd, since) == []
        assert _discoveries(mock_ogd, since) == 1

        daily = await _forecasts(hass, "daily")
        assert len(daily) == 9
        assert daily[0]["datetime"] == "2026-08-27"
        assert daily[0]["temperature"] == 29.3
        hourly = await _forecasts(hass, "hourly")
        assert hourly
        assert hourly[0]["datetime"] == _T0.isoformat()


async def test_older_run_unchanged_canaries_fetch_the_canaries_only(
    hass: HomeAssistant,
    hourly_config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
    hass_storage: dict,
) -> None:
    """A new run whose canaries match re-stamps the restored series, nothing more."""
    entry = hourly_config_entry
    with freeze_time(_T0):
        await _first_start(hass, entry)
        _edit(hass_storage, entry, _older_run)
        since = len(mock_ogd.mock_calls)

        await _restart(hass, entry)
        fc = entry.runtime_data.forecast_coordinator
        assert fc.forecast_restored is True
        await hass.async_block_till_done(wait_background_tasks=True)

        fetched = set(_forecast_csvs(mock_ogd, since))
        assert fetched
        assert fetched <= {DAILY_TEMP_MAX, HOURLY_TEMPERATURE, HOURLY_WIND_SPEED}
        assert fc.last_run == _T0
        for param in (HOURLY_TEMPERATURE, HOURLY_SYMBOL):
            series = fc.store.get(param)
            assert series is not None
            assert series.provenance.run == _T0
            assert series.provenance.confirmed is True


async def test_older_run_changed_canary_serves_snapshot_then_new_values(
    hass: HomeAssistant,
    hourly_config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
    hass_storage: dict,
) -> None:
    """The snapshot is shown until the refresh lands, then the new run's values."""
    entry = hourly_config_entry

    def _changed(data: dict) -> dict:
        data = _older_run(data)
        for day in data["daily"]:
            day["temp_max"] += 10
        for day in data["backend_daily"]["daily"]:
            day["temp_max"] += 10
        for param in (HOURLY_TEMPERATURE, HOURLY_WIND_SPEED):
            values = data["store"]["series"][param]["values"]
            for hour in values:
                values[hour] += 10
        return data

    with freeze_time(_T0):
        await _first_start(hass, entry)
        _edit(hass_storage, entry, _changed)

        held = _HeldDiscovery()
        with patch.object(coordinator_module, _DISCOVERY, held):
            await _restart(hass, entry)
            fc = entry.runtime_data.forecast_coordinator
            assert held.entered
            daily = await _forecasts(hass, "daily")
            assert daily[0]["temperature"] == 39.3
            restored_temp = fc.store.value_at(HOURLY_TEMPERATURE, _T0)

            held.release()
            await hass.async_block_till_done(wait_background_tasks=True)

        daily = await _forecasts(hass, "daily")
        assert daily[0]["temperature"] == 29.3
        assert fc.store.value_at(HOURLY_TEMPERATURE, _T0) == restored_temp - 10
        assert fc.store.get(HOURLY_TEMPERATURE).provenance.confirmed is False


async def test_setup_returns_before_the_forecast_refresh(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """With a usable snapshot setup does not wait for the forecast tick."""
    with freeze_time(_T0):
        await _first_start(hass, config_entry)
        held = _HeldDiscovery()
        with patch.object(coordinator_module, _DISCOVERY, held):
            await _restart(hass, config_entry)
            assert held.entered
            assert config_entry.state is ConfigEntryState.LOADED
            fc = config_entry.runtime_data.forecast_coordinator
            assert fc.run is None  # the tick has not got past the discovery
            assert hass.states.get(_ENTITY_ID).state != STATE_UNAVAILABLE
            assert len(await _forecasts(hass, "daily")) == 9

            held.release()
            await hass.async_block_till_done(wait_background_tasks=True)
        assert fc.run is not None


async def test_background_refresh_failure_keeps_the_restored_forecast(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A failing background tick leaves the entry loaded and entities available."""
    with freeze_time(_T0):
        await _first_start(hass, config_entry)
        with patch.object(
            coordinator_module, _DISCOVERY, side_effect=OgdConnectionError("down")
        ):
            await _restart(hass, config_entry)
            await hass.async_block_till_done(wait_background_tasks=True)

        assert config_entry.state is ConfigEntryState.LOADED
        fc = config_entry.runtime_data.forecast_coordinator
        assert fc.last_update_success is False
        assert hass.states.get(_ENTITY_ID).state != STATE_UNAVAILABLE
        assert len(await _forecasts(hass, "daily")) == 9
        for entity_id in (
            "sensor.koniz_high_temperature_today",
            "sensor.koniz_data_fetched_today",
        ):
            assert hass.states.get(entity_id).state != STATE_UNAVAILABLE


async def test_no_snapshot_still_blocks_and_retries(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Without a snapshot an upstream failure keeps giving SETUP_RETRY."""
    config_entry.add_to_hass(hass)
    with patch.object(
        coordinator_module, _DISCOVERY, side_effect=OgdConnectionError("down")
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


def _set_point(hass, entry, data):
    data["fingerprint"]["point_id"] = 123456
    return data


def _change_horizon(hass, entry, data):
    hass.config_entries.async_update_entry(
        entry, options={CONF_HOURLY_FORECAST: True, CONF_HOURLY_HORIZON_DAYS: 5}
    )
    return data


def _too_old(hass, entry, data):
    return _older_run(data, timedelta(hours=-25))


def _days_passed(hass, entry, data):
    for i, day in enumerate(data["daily"]):
        day["date"] = date(2026, 8, 1 + i).isoformat()
    return data


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(lambda hass, entry, data: ["not", "a", "mapping"], id="list"),
        pytest.param(lambda hass, entry, data: {**data, "daily": "x"}, id="daily"),
        pytest.param(
            lambda hass, entry, data: {**data, "refresher": {"near_fetch": 3}},
            id="stamps",
        ),
        pytest.param(lambda hass, entry, data: {**data, "last_run": None}, id="run"),
        pytest.param(_set_point, id="other_point"),
        pytest.param(_change_horizon, id="other_horizon"),
        pytest.param(_too_old, id="too_old"),
        pytest.param(_days_passed, id="days_passed"),
    ],
)
async def test_unusable_snapshot_is_a_cold_start(
    hass: HomeAssistant,
    hourly_config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
    hass_storage: dict,
    caplog: pytest.LogCaptureFixture,
    edit: Callable[[HomeAssistant, MockConfigEntry, Any], Any],
) -> None:
    """An unusable snapshot is ignored with a debug log, never an error."""
    entry = hourly_config_entry
    caplog.set_level(logging.DEBUG, logger="custom_components.meteoswiss_weather")
    with freeze_time(_T0):
        await _first_start(hass, entry)
        _edit(hass_storage, entry, lambda data: edit(hass, entry, data))
        caplog.clear()
        since = len(mock_ogd.mock_calls)

        await _restart(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    fc = entry.runtime_data.forecast_coordinator
    assert fc.forecast_restored is False
    # The first refresh ran before setup returned: the daily files were fetched.
    assert DAILY_TEMP_MAX in _forecast_csvs(mock_ogd, since)
    assert "starting cold" in caplog.text
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


async def test_passed_days_and_hours_are_dropped(
    hass: HomeAssistant,
    hourly_config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A restart the next day restores today on, and the running hour on."""
    entry = hourly_config_entry
    await hass.config.async_set_time_zone("Europe/Zurich")
    with freeze_time(_T0) as frozen:
        await _first_start(hass, entry)
        # 2026-08-27 22:00 UTC is midnight of the 28th in Zurich: the 27th has
        # passed, and the trimmed fixtures still hold a few later hours.
        later = _T0 + timedelta(hours=20)
        frozen.move_to(later)

        held = _HeldDiscovery()
        with patch.object(coordinator_module, _DISCOVERY, held):
            await _restart(hass, entry)
            fc = entry.runtime_data.forecast_coordinator
            assert fc.forecast_restored is True
            assert fc.data.daily[0].date == date(2026, 8, 28)
            assert fc.data.daily[-1].date == date(2026, 9, 4)
            kept = [
                hour
                for param in fc.store.as_diagnostics(None)
                for hour in fc.store.get(param).values
            ]
            assert kept
            assert min(kept) == later
            assert await hass.config_entries.async_unload(entry.entry_id)
            await hass.async_block_till_done()


# ---------------------------------------------------------------------------
# Save and remove
# ---------------------------------------------------------------------------


async def test_snapshot_written_on_change_only(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
    hass_storage: dict,
) -> None:
    """A tick that changed the forecast writes it; an unchanged tick does not."""
    with freeze_time(_T0):
        config_entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        fc = config_entry.runtime_data.forecast_coordinator
        await flush_store(fc._forecast_store)

        stored = hass_storage[_key(config_entry)]["data"]
        assert stored["fingerprint"]["point_id"] == 309800
        assert stored["last_run"] == _T0.isoformat()
        assert len(stored["daily"]) == 9
        assert stored["store"]["series"]
        assert stored["backend_daily"] is not None

        store = fc._forecast_store
        with patch.object(
            store, "async_delay_save", wraps=store.async_delay_save
        ) as save:
            await fc.async_refresh()
            await hass.async_block_till_done()
            assert save.call_count == 0

            # The hour passing prunes an hour but is not a change worth a write.
            with freeze_time(_T0 + timedelta(hours=1)):
                await fc.async_refresh()
                await hass.async_block_till_done()
            assert save.call_count == 0


async def test_snapshot_removed_with_the_entry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
    hass_storage: dict,
) -> None:
    with freeze_time(_T0):
        await _first_start(hass, config_entry)
        assert _key(config_entry) in hass_storage
        assert await hass.config_entries.async_remove(config_entry.entry_id)
        await hass.async_block_till_done()
    assert _key(config_entry) not in hass_storage
