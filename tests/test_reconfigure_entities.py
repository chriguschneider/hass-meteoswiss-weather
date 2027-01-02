"""Reconfigure keeps the entities on a point change (issue #330, part A).

The unique ids and the device identifier start with ``{point_type_id}-{point_id}``.
Moving the forecast point re-keys them in place, so entity ids, customised names
and the recorded history survive, and nothing is ever removed. These tests run
a real entry setup and a real reload (no mocked ``async_reload``); the upstream
files are replayed from ``tests/fixtures`` via ``mock_ogd``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.meteoswiss_weather.const import (
    CONF_HISTORY_ACTION,
    CONF_POINT_ID,
    CONF_POINT_NAME,
    CONF_POINT_TYPE_ID,
    CONF_POSTAL_CODE,
    CONF_STATION_ABBR,
    CONF_STATION_NAME,
    DOMAIN,
    HISTORY_BACKFILL,
    HISTORY_KEEP,
)
from custom_components.meteoswiss_weather.history import async_move_entities
from custom_components.meteoswiss_weather.ogd import ForecastPoint, Station

_FLOW = "custom_components.meteoswiss_weather.config_flow"
_CONF_MODE = "forecast_mode"
_MODE_POSTAL_CODE = "postal_code"

_POINTS = [
    ForecastPoint(309800, 2, "3098", "Köniz", 46.9245, 7.4147, 595.0),
    ForecastPoint(309801, 2, "3098", "Schliern b. Köniz", 46.91, 7.4, 620.0),
]
_STATIONS = [
    Station("BER", "Bern / Zollikofen", "BE", 46.990765, 7.464061, 552.0),
    Station("ABO", "Adelboden", "BE", 46.491703, 7.560703, 1321.0),
    Station("PAY", "Payerne", "VD", 46.811798, 6.942381, 490.0),
]

_OLD = "2-309800"
_NEW = "2-309801"


async def _mock_load_ok(self) -> bool:
    self._all_points = _POINTS
    self._all_stations = _STATIONS
    return True


@pytest.fixture(autouse=True)
def _flow_metadata():
    with patch(f"{_FLOW}.MeteoSwissWeatherConfigFlow._load_metadata", _mock_load_ok):
        yield


def _entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=_OLD,
        data={
            CONF_POINT_ID: 309800,
            CONF_POINT_TYPE_ID: 2,
            CONF_POSTAL_CODE: "3098",
            CONF_POINT_NAME: "Köniz",
            CONF_STATION_ABBR: "BER",
            CONF_STATION_NAME: "Bern / Zollikofen",
        },
        title="Köniz",
    )


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


def _snapshot(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, str]:
    """``entity_id -> unique_id`` of every registry entry of the config entry."""
    registry = er.async_get(hass)
    return {
        e.entity_id: e.unique_id
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }


async def _reconfigure_to_new_point(
    hass: HomeAssistant, entry: MockConfigEntry, station: str = "BER"
) -> dict:
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={_CONF_MODE: _MODE_POSTAL_CODE}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_POSTAL_CODE: 3098}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_POINT_ID: 309801}
    )
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_STATION_ABBR: station}
    )


def _assert_moved(
    hass: HomeAssistant, entry: MockConfigEntry, before: dict[str, str]
) -> None:
    after = _snapshot(hass, entry)
    # Same entity ids, same count, every unique id re-keyed to the new point.
    assert set(after) == set(before)
    for entity_id, uid in before.items():
        assert after[entity_id] == _NEW + uid[len(_OLD):]
    dev_reg = dr.async_get(hass)
    assert dev_reg.async_get_device(identifiers={(DOMAIN, _OLD)}) is None
    assert dev_reg.async_get_device(identifiers={(DOMAIN, _NEW)}) is not None
    assert len(dr.async_entries_for_config_entry(dev_reg, entry.entry_id)) == 1


async def test_point_change_keeps_entities_and_device(
    hass: HomeAssistant, mock_ogd
) -> None:
    """A point change re-keys entities in place; a customised name survives."""
    entry = _entry()
    await _setup(hass, entry)
    registry = er.async_get(hass)
    before = _snapshot(hass, entry)
    assert before and all(uid.startswith(_OLD) for uid in before.values())
    weather_id = next(e for e, uid in before.items() if uid == _OLD)
    registry.async_update_entity(weather_id, name="My weather")

    result = await _reconfigure_to_new_point(hass, entry)
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    assert entry.unique_id == _NEW
    assert entry.state is ConfigEntryState.LOADED
    _assert_moved(hass, entry, before)
    assert registry.async_get(weather_id).name == "My weather"
    assert hass.states.get(weather_id) is not None


async def test_station_change_keep_moves_entities(
    hass: HomeAssistant, mock_ogd
) -> None:
    """Point and station change together with ``keep``: entities move too."""
    entry = _entry()
    await _setup(hass, entry)
    before = _snapshot(hass, entry)

    result = await _reconfigure_to_new_point(hass, entry, station="PAY")
    assert result["step_id"] == "history"
    with patch.object(hass.config_entries, "async_reload", AsyncMock()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={CONF_HISTORY_ACTION: HISTORY_KEEP}
        )
    assert result["reason"] == "reconfigure_successful"
    _assert_moved(hass, entry, before)


async def test_station_change_backfill_uses_live_entity_ids(
    hass: HomeAssistant, mock_ogd
) -> None:
    """The statistic ids passed to the import belong to the moved entities."""
    entry = _entry()
    await _setup(hass, entry)
    before = _snapshot(hass, entry)
    temperature = next(e for e, uid in before.items() if uid == f"{_OLD}_temperature")

    result = await _reconfigure_to_new_point(hass, entry, station="PAY")
    plan = ({"temperature": temperature}, datetime(2026, 1, 1, tzinfo=UTC))
    with (
        patch(f"{_FLOW}.async_backfill_plan", AsyncMock(return_value=plan)),
        patch(
            f"{_FLOW}.async_backfill_station_change", new=AsyncMock()
        ) as backfill,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={CONF_HISTORY_ACTION: HISTORY_BACKFILL}
        )
        await hass.async_block_till_done()

    backfill.assert_awaited_once()
    ids = backfill.await_args.args[5]
    registry = er.async_get(hass)
    entity = registry.async_get(ids["temperature"])
    assert entity is not None
    assert entity.unique_id == f"{_NEW}_temperature"
    assert entity.config_entry_id == entry.entry_id


async def test_move_back_with_leftovers_removes_nothing(hass: HomeAssistant) -> None:
    """Leftovers of the old point block the move; nothing raises or is removed."""
    entry = _entry()
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    dev_reg = dr.async_get(hass)

    # State after an old-version A -> B move: entry on B, leftovers of A.
    a_sensor = registry.async_get_or_create(
        "sensor", DOMAIN, f"{_OLD}_temperature", config_entry=entry
    )
    a_weather = registry.async_get_or_create(
        "weather", DOMAIN, _OLD, config_entry=entry
    )
    b_sensor = registry.async_get_or_create(
        "sensor", DOMAIN, f"{_NEW}_temperature", config_entry=entry
    )
    b_only = registry.async_get_or_create(
        "sensor", DOMAIN, f"{_NEW}_humidity", config_entry=entry
    )
    dev_a = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, _OLD)}
    )
    dev_b = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, _NEW)}
    )
    before = _snapshot(hass, entry)

    # Moving back to A: B's temperature would collide with A's; humidity is free.
    async_move_entities(hass, entry, _NEW, _OLD)

    after = _snapshot(hass, entry)
    assert set(after) == set(before)  # nothing removed, nothing added
    assert len(set(after.values())) == len(after)  # no duplicate unique id
    assert after[a_sensor.entity_id] == f"{_OLD}_temperature"
    assert after[a_weather.entity_id] == _OLD
    assert after[b_sensor.entity_id] == f"{_NEW}_temperature"  # stayed
    assert after[b_only.entity_id] == f"{_OLD}_humidity"  # moved
    assert dev_reg.async_get(dev_a.id).identifiers == {(DOMAIN, _OLD)}
    assert dev_reg.async_get(dev_b.id).identifiers == {(DOMAIN, _NEW)}


async def test_move_ignores_foreign_entries_and_prefix_lookalikes(
    hass: HomeAssistant,
) -> None:
    """Only ``<old>`` and ``<old>_...`` of this entry move."""
    entry = _entry()
    entry.add_to_hass(hass)
    other = MockConfigEntry(domain=DOMAIN, unique_id="2-1", data={}, title="x")
    other.add_to_hass(hass)
    registry = er.async_get(hass)
    lookalike = registry.async_get_or_create(
        "sensor", DOMAIN, f"{_OLD}0_temperature", config_entry=entry
    )
    foreign = registry.async_get_or_create(
        "sensor", DOMAIN, f"{_OLD}_temperature", config_entry=other
    )

    async_move_entities(hass, entry, _OLD, _NEW)

    assert registry.async_get(lookalike.entity_id).unique_id == f"{_OLD}0_temperature"
    assert registry.async_get(foreign.entity_id).unique_id == f"{_OLD}_temperature"


async def test_device_target_held_by_another_entry(hass: HomeAssistant) -> None:
    """A leftover device of another entry on the target id: no exception, kept."""
    entry = _entry()
    entry.add_to_hass(hass)
    other = MockConfigEntry(domain=DOMAIN, unique_id="2-1", data={}, title="x")
    other.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    own = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, _OLD)}
    )
    foreign = dev_reg.async_get_or_create(
        config_entry_id=other.entry_id, identifiers={(DOMAIN, _NEW)}
    )

    async_move_entities(hass, entry, _OLD, _NEW)

    assert dev_reg.async_get(own.id) is not None
    assert dev_reg.async_get(foreign.id).identifiers == {(DOMAIN, _NEW)}
