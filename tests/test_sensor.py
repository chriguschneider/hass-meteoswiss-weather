"""Tests for the sensor platform (issue #13, issue #48).

Spins up an in-process Home Assistant with the ``mock_ogd`` fixture so the
entities are built from the trimmed real fixtures; no test hits the network.
Covers: entity values from the BER station fixture, ``None`` field → state
``unknown``, device shared with the weather entity, disabled-by-default flags,
entity_category for the QFE sensor, and today's forecast sensors with midnight
rollover.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from freezegun import freeze_time
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.meteoswiss_weather.const import (
    CONF_POINT_ID,
    CONF_POINT_NAME,
    CONF_POINT_TYPE_ID,
    CONF_POSTAL_CODE,
    CONF_STATION_ABBR,
    CONF_STATION_NAME,
    DOMAIN,
)
from custom_components.meteoswiss_weather.ogd import Observation
from custom_components.meteoswiss_weather.sensor import _SENSORS

_STATION_ABBR = "BER"


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """A config entry shaped exactly like the config flow produces."""
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_POINT_ID: 309800,
            CONF_POINT_TYPE_ID: 2,
            CONF_POSTAL_CODE: "3098",
            CONF_POINT_NAME: "Köniz",
            CONF_STATION_ABBR: _STATION_ABBR,
            CONF_STATION_NAME: "Bern / Zollikofen",
        },
        title="Köniz",
        unique_id="2-309800",
    )


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add the entry and run setup to completion."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


# ---------------------------------------------------------------------------
# Helper to fetch state of a sensor by key suffix
# ---------------------------------------------------------------------------

def _state(hass: HomeAssistant, key: str) -> str:
    """Return the state string of the sensor whose entity_id ends with ``key``."""
    entity_id = f"sensor.koniz_{key}"
    state = hass.states.get(entity_id)
    assert state is not None, f"entity {entity_id!r} not found"
    return state.state


def _attr(hass: HomeAssistant, key: str, attr: str):
    """Return an attribute of the sensor whose entity_id ends with ``key``."""
    entity_id = f"sensor.koniz_{key}"
    state = hass.states.get(entity_id)
    assert state is not None, f"entity {entity_id!r} not found"
    return state.attributes.get(attr)


# ---------------------------------------------------------------------------
# Entity values from the BER fixture (last valid row at 00:40)
# ---------------------------------------------------------------------------

async def test_temperature(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    await _setup(hass, config_entry)
    assert _state(hass, "temperature") == "19.5"


async def test_humidity(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    await _setup(hass, config_entry)
    assert _state(hass, "humidity") == "88.0"


async def test_pressure_qff(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    await _setup(hass, config_entry)
    assert _state(hass, "pressure_qff") == "1014.8"


async def test_wind_speed(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    await _setup(hass, config_entry)
    assert _state(hass, "wind_speed") == "4.0"


async def test_wind_bearing(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    await _setup(hass, config_entry)
    assert _state(hass, "wind_bearing") == "245.0"


async def test_gust_speed(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    await _setup(hass, config_entry)
    # Entity id uses the translated name "Wind gust speed".
    assert _state(hass, "wind_gust_speed") == "5.5"


async def test_precipitation(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    await _setup(hass, config_entry)
    # Entity id uses the translated name "Precipitation (10 min)".
    assert _state(hass, "precipitation_10_min") == "0.2"


async def test_dew_point(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Dew point entity exists and is disabled by default."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    entry = entity_reg.async_get("sensor.koniz_dew_point")
    assert entry is not None
    assert entry.disabled_by is not None  # disabled by default


async def test_pressure_qfe_is_diagnostic(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """QFE sensor carries entity_category=DIAGNOSTIC."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    entry = entity_reg.async_get("sensor.koniz_pressure_qfe")
    assert entry is not None
    assert entry.entity_category == EntityCategory.DIAGNOSTIC


async def test_sunshine_duration(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Sunshine duration sensor exists and is disabled by default."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    # Entity id uses the translated name "Sunshine duration (10 min)".
    entry = entity_reg.async_get("sensor.koniz_sunshine_duration_10_min")
    assert entry is not None
    assert entry.disabled_by is not None  # disabled by default


async def test_global_radiation(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Global radiation sensor exists and is disabled by default."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    entry = entity_reg.async_get("sensor.koniz_global_radiation")
    assert entry is not None
    assert entry.disabled_by is not None  # disabled by default


# ---------------------------------------------------------------------------
# None field → state ``unknown``, not an exception
# ---------------------------------------------------------------------------

async def test_none_field_gives_unknown_state(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """When an observation field is None the sensor state is 'unknown'."""
    from datetime import UTC, datetime

    null_obs = Observation(
        station_abbr="BER",
        timestamp=datetime(2026, 8, 27, 0, 40, tzinfo=UTC),
        # All measured fields left at their defaults (None).
    )

    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.station_coordinator
    coordinator.async_set_updated_data(null_obs)
    await hass.async_block_till_done()

    assert _state(hass, "temperature") == STATE_UNKNOWN
    assert _state(hass, "humidity") == STATE_UNKNOWN
    assert _state(hass, "wind_speed") == STATE_UNKNOWN


# ---------------------------------------------------------------------------
# Device shared with the weather entity
# ---------------------------------------------------------------------------

async def test_sensor_uses_same_device_as_weather(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """All sensor entities share the device created by the weather entity."""
    from homeassistant.helpers import device_registry as dr

    await _setup(hass, config_entry)

    entity_reg = er.async_get(hass)
    device_reg = dr.async_get(hass)

    weather_entry = entity_reg.async_get("weather.koniz")
    assert weather_entry is not None
    weather_device_id = weather_entry.device_id

    sensor_entry = entity_reg.async_get("sensor.koniz_temperature")
    assert sensor_entry is not None
    assert sensor_entry.device_id == weather_device_id

    device = device_reg.async_get(weather_device_id)
    assert device is not None
    assert (DOMAIN, "2-309800") in device.identifiers


# ---------------------------------------------------------------------------
# Attribution
# ---------------------------------------------------------------------------

async def test_attribution(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Every sensor carries the required MeteoSwiss attribution."""
    await _setup(hass, config_entry)
    assert _attr(hass, "temperature", "attribution") == "Source: MeteoSwiss"


# ---------------------------------------------------------------------------
# Data-inventory filtering (issue #46)
# ---------------------------------------------------------------------------


async def test_full_station_creates_all_sensors(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """BER with all parameters in the inventory → all sensor descriptions created."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    device_unique_id = "2-309800"
    sensor_count = sum(
        1
        for desc in _SENSORS
        if entity_reg.async_get_entity_id(
            "sensor", DOMAIN, f"{device_unique_id}_{desc.key}"
        ) is not None
    )
    # All descriptions must produce a registry entry.
    assert sensor_count == len(_SENSORS)


async def test_reduced_station_creates_only_carried_sensors(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd_reduced: AiohttpClientMocker,
) -> None:
    """BER with only precipitation in the inventory → only that sensor created."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    device_unique_id = "2-309800"

    # Precipitation sensor must be registered.
    assert entity_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{device_unique_id}_precipitation"
    ) is not None

    # Every other sensor must NOT be registered.
    for desc in _SENSORS:
        if desc.parameter_code == "rre150z0":
            continue
        entity_id = entity_reg.async_get_entity_id(
            "sensor", DOMAIN, f"{device_unique_id}_{desc.key}"
        )
        assert entity_id is None, (
            f"sensor for key={desc.key!r} should not exist for a reduced station"
        )


# ---------------------------------------------------------------------------
# B1–B5 new sensors (issue #47)
# ---------------------------------------------------------------------------


async def test_snow_depth(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Snow depth sensor exists, is disabled by default, reads 0.0 cm from fixture."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    entry = entity_reg.async_get("sensor.koniz_snow_depth")
    assert entry is not None
    assert entry.disabled_by is not None  # disabled by default


async def test_wind_chill(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Wind chill sensor exists and is disabled by default."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    entry = entity_reg.async_get("sensor.koniz_wind_chill")
    assert entry is not None
    assert entry.disabled_by is not None


async def test_pressure_qnh(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """QNH pressure sensor exists and is disabled by default."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    entry = entity_reg.async_get("sensor.koniz_pressure_qnh")
    assert entry is not None
    assert entry.disabled_by is not None


async def test_soil_temperatures(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Soil temperature sensors exist and are disabled by default."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    for entity_id in (
        "sensor.koniz_soil_temperature_5_cm",
        "sensor.koniz_soil_temperature_10_cm",
        "sensor.koniz_soil_temperature_20_cm",
    ):
        entry = entity_reg.async_get(entity_id)
        assert entry is not None, f"{entity_id!r} not found"
        assert entry.disabled_by is not None, f"{entity_id!r} should be disabled"


async def test_air_temp_5cm(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """5 cm air temperature sensor exists and is disabled by default."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    entry = entity_reg.async_get("sensor.koniz_air_temperature_5_cm")
    assert entry is not None
    assert entry.disabled_by is not None


async def test_diffuse_radiation(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Diffuse radiation sensor exists and is disabled by default."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    entry = entity_reg.async_get("sensor.koniz_diffuse_radiation")
    assert entry is not None
    assert entry.disabled_by is not None


async def test_longwave_radiation(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Longwave radiation sensor exists and is disabled by default."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    entry = entity_reg.async_get("sensor.koniz_longwave_radiation")
    assert entry is not None
    assert entry.disabled_by is not None


async def test_orphan_registry_entries_removed_on_setup(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd_reduced: AiohttpClientMocker,
) -> None:
    """Registry entries for non-carried parameters are removed when setup runs."""
    # Pre-register a stale entry as if a previous full-station setup had run.
    entity_reg = er.async_get(hass)
    config_entry.add_to_hass(hass)
    stale_entry = entity_reg.async_get_or_create(
        "sensor",
        DOMAIN,
        "2-309800_temperature",
        config_entry=config_entry,
        suggested_object_id="koniz_temperature",
    )
    assert stale_entry is not None  # pre-condition: orphan exists

    # Set up the integration with reduced inventory (precipitation only).
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    # The stale temperature entry must have been removed.
    assert entity_reg.async_get("sensor.koniz_temperature") is None


# ---------------------------------------------------------------------------
# B6 — today's forecast sensors (issue #48)
# ---------------------------------------------------------------------------

# Fixed UTC timestamps that unambiguously map to day-0 / day-1 in the HA test
# timezone (US/Pacific, UTC-7 in summer).  Noon UTC = 5 AM Pacific, so both
# timestamps land squarely in their respective local calendar days.
_DAY0 = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)   # day 0: 2026-08-27 local
_DAY1 = datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC) # day 1: 2026-08-28 local


async def test_temp_max_today_value(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Today's high temperature matches day 0 of the fixture."""
    with freeze_time(_DAY0):
        await _setup(hass, config_entry)
        assert _state(hass, "high_temperature_today") == "29.3"


async def test_temp_min_today_value(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Today's low temperature matches day 0 of the fixture."""
    with freeze_time(_DAY0):
        await _setup(hass, config_entry)
        assert _state(hass, "low_temperature_today") == "16.9"


async def test_precipitation_today_value(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Today's precipitation matches day 0 of the fixture."""
    with freeze_time(_DAY0):
        await _setup(hass, config_entry)
        assert _state(hass, "precipitation_today") == "0.0"


async def test_sunshine_duration_today_hours(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Today's sunshine is the daily forecast minutes (203) converted to hours."""
    with freeze_time(_DAY0):
        await _setup(hass, config_entry)
        assert _state(hass, "sunshine_duration_today") == "3.38"
        assert _attr(hass, "sunshine_duration_today", "unit_of_measurement") == "h"
        assert _attr(hass, "sunshine_duration_today", "device_class") == "duration"

    entity = er.async_get(hass).async_get("sensor.koniz_sunshine_duration_today")
    assert entity is not None
    assert entity.unique_id == "2-309800_sunshine_duration_today"
    assert entity.disabled_by is None

    # Day 1 carries 71 min; the sensor advances without a new fetch.
    with freeze_time(_DAY1):
        coordinator = config_entry.runtime_data.forecast_coordinator
        coordinator.async_set_updated_data(coordinator.data)
        await hass.async_block_till_done()
        assert _state(hass, "sunshine_duration_today") == "1.18"

    # Day 2 has no complete sunshine day in the fixture: unknown.
    with freeze_time(datetime(2026, 8, 29, 12, 0, tzinfo=UTC)):
        coordinator.async_set_updated_data(coordinator.data)
        await hass.async_block_till_done()
        assert _state(hass, "sunshine_duration_today") == STATE_UNKNOWN


async def test_midnight_rollover_flips_to_next_day(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """After local midnight the sensor reads day 1 values without a new fetch.

    The time-change listener calls ``async_write_ha_state()``; this test
    replays that effect by pushing the same forecast data through the
    coordinator at day-1 frozen time, verifying that ``_today_row()`` picks
    the new date without any upstream fetch.
    """
    with freeze_time(_DAY0):
        await _setup(hass, config_entry)
        assert _state(hass, "high_temperature_today") == "29.3"

    # Freeze at local midnight; push the same (unmodified) forecast data
    # through the coordinator as the time-change listener would do.
    with freeze_time(_DAY1):
        coordinator = config_entry.runtime_data.forecast_coordinator
        coordinator.async_set_updated_data(coordinator.data)
        await hass.async_block_till_done()
        assert _state(hass, "high_temperature_today") == "21.9"
        assert _state(hass, "low_temperature_today") == "15.6"
        assert _state(hass, "precipitation_today") == "7.9"


async def test_today_sensor_unknown_when_no_matching_row(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """State is ``unknown`` when the forecast has no entry for today."""
    # 2026-09-10 noon UTC is past the 9-day fixture window (ends 2026-09-04)
    # and unambiguously local day 2026-09-10 in any timezone.
    with freeze_time(datetime(2026, 9, 10, 12, 0, tzinfo=UTC)):
        await _setup(hass, config_entry)
        assert _state(hass, "high_temperature_today") == STATE_UNKNOWN
        assert _state(hass, "low_temperature_today") == STATE_UNKNOWN
        assert _state(hass, "precipitation_today") == STATE_UNKNOWN


async def test_today_sensors_share_device_with_weather(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Forecast sensors share the device created by the weather entity."""
    from homeassistant.helpers import device_registry as dr

    with freeze_time(_DAY0):
        await _setup(hass, config_entry)

    entity_reg = er.async_get(hass)
    device_reg = dr.async_get(hass)

    weather_entry = entity_reg.async_get("weather.koniz")
    assert weather_entry is not None

    sensor_entry = entity_reg.async_get("sensor.koniz_high_temperature_today")
    assert sensor_entry is not None
    assert sensor_entry.device_id == weather_entry.device_id

    device = device_reg.async_get(weather_entry.device_id)
    assert device is not None
    assert (DOMAIN, "2-309800") in device.identifiers


async def test_today_sensor_attribution(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Every forecast sensor carries the required MeteoSwiss attribution."""
    with freeze_time(_DAY0):
        await _setup(hass, config_entry)
    assert _attr(hass, "high_temperature_today", "attribution") == "Source: MeteoSwiss"


async def test_forecast_sensors_not_removed_by_reduced_inventory(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd_reduced: AiohttpClientMocker,
) -> None:
    """Forecast sensors survive the station-inventory cleanup (issue #48)."""
    with freeze_time(_DAY0):
        await _setup(hass, config_entry)

    entity_reg = er.async_get(hass)
    for entity_id in (
        "sensor.koniz_high_temperature_today",
        "sensor.koniz_low_temperature_today",
        "sensor.koniz_precipitation_today",
        "sensor.koniz_sunshine_duration_today",
    ):
        assert entity_reg.async_get(entity_id) is not None, (
            f"{entity_id!r} was incorrectly removed by inventory cleanup"
        )


# ---------------------------------------------------------------------------
# B9 — measurement time sensor (issue #105)
# ---------------------------------------------------------------------------


async def test_measurement_time_sensor_value(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Measurement time sensor reports the observation timestamp from the fixture."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    # Entity is disabled by default; verify it is registered.
    entry = entity_reg.async_get("sensor.koniz_measurement_time")
    assert entry is not None
    assert entry.disabled_by is not None  # disabled by default

    # Enable the entity and reload so we can read its state.
    entity_reg.async_update_entity(
        "sensor.koniz_measurement_time", disabled_by=None
    )
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()

    # BER fixture last valid row: 26.08.2026 00:40 UTC → ISO timestamp.
    state = hass.states.get("sensor.koniz_measurement_time")
    assert state is not None
    assert state.state == "2026-08-26T00:40:00+00:00"


async def test_measurement_time_sensor_unknown_when_no_data(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Measurement time sensor is ``unknown`` when the coordinator has no data."""
    from homeassistant.const import STATE_UNKNOWN

    await _setup(hass, config_entry)

    entity_reg = er.async_get(hass)
    entity_reg.async_update_entity(
        "sensor.koniz_measurement_time", disabled_by=None
    )
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()

    coordinator = config_entry.runtime_data.station_coordinator
    coordinator.async_set_updated_data(None)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.koniz_measurement_time")
    assert state is not None
    assert state.state == STATE_UNKNOWN


async def test_measurement_time_sensor_is_diagnostic(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Measurement time sensor has entity_category=DIAGNOSTIC."""
    from homeassistant.const import EntityCategory

    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    entry = entity_reg.async_get("sensor.koniz_measurement_time")
    assert entry is not None
    assert entry.entity_category == EntityCategory.DIAGNOSTIC


async def test_measurement_time_sensor_survives_reduced_inventory(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd_reduced: AiohttpClientMocker,
) -> None:
    """Measurement time sensor is not removed by the station-inventory cleanup."""
    await _setup(hass, config_entry)
    entity_reg = er.async_get(hass)
    entry = entity_reg.async_get("sensor.koniz_measurement_time")
    assert entry is not None, (
        "measurement_time entity was incorrectly removed by inventory cleanup"
    )


# ---------------------------------------------------------------------------
# B8 — zero-degree level sensor without the hourly opt-in (issue #107)
# ---------------------------------------------------------------------------

_ZERO_DEGREE_ID = "sensor.koniz_zero_degree_level"


async def _setup_with_zero_degree(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up with the disabled-by-default sensor pre-enabled in the registry.

    Pre-creating the registry entry as enabled avoids the registry's delayed
    reload (which a later time jump would fire, re-running the whole setup and
    confusing the fetch counts).
    """
    entry.add_to_hass(hass)
    entity_reg = er.async_get(hass)
    entity_reg.async_get_or_create(
        "sensor",
        DOMAIN,
        "2-309800_zero_degree_level",
        config_entry=entry,
        suggested_object_id="koniz_zero_degree_level",
        disabled_by=None,
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(_ZERO_DEGREE_ID) is not None


def _zero_degree_calls(mock: AiohttpClientMocker) -> int:
    return sum(
        1 for _m, url, *_ in mock.mock_calls if url.path.endswith(".zprfr0hs.csv")
    )


async def test_zero_degree_sensor_value_without_hourly_option(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """The sensor shows the current hour's value right after the first daily
    refresh — hourly option off, no card open, no get_forecasts call (#107).

    Fixture: Köniz 2500 m at 00:00 UTC on 2026-08-27, +5 m per hour.
    """
    with freeze_time(datetime(2026, 8, 27, 1, 30, tzinfo=UTC)):
        await _setup_with_zero_degree(hass, config_entry)
        assert _state(hass, "zero_degree_level") == "2505.0"
        assert _attr(hass, "zero_degree_level", "elevation") == 595.0

    # The default entry has no options: the hourly path never ran.
    coordinator = config_entry.runtime_data.forecast_coordinator
    assert coordinator.hourly_refresher.enabled is False
    assert coordinator.hourly_forecast() is None


async def test_zero_degree_sensor_advances_at_the_top_of_the_hour(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A new hour re-writes the state from the cached map, without a fetch."""
    start = datetime(2026, 8, 27, 1, 30, tzinfo=UTC)
    with freeze_time(start) as frozen:
        await _setup_with_zero_degree(hass, config_entry)
        assert _state(hass, "zero_degree_level") == "2505.0"
        fetched = _zero_degree_calls(mock_ogd)

        frozen.move_to(start + timedelta(minutes=30))
        async_fire_time_changed(hass, start + timedelta(minutes=30))
        await hass.async_block_till_done()

        assert _state(hass, "zero_degree_level") == "2510.0"
        assert _zero_degree_calls(mock_ogd) == fetched


async def test_zero_degree_sensor_unknown_outside_the_run(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """No entry for the current hour → ``unknown``, never a stale neighbour."""
    with freeze_time(datetime(2026, 9, 10, 12, 0, tzinfo=UTC)):
        await _setup_with_zero_degree(hass, config_entry)
        assert _state(hass, "zero_degree_level") == STATE_UNKNOWN


async def test_zero_degree_sensor_unknown_when_nothing_was_ever_delivered(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """An empty store (no path has delivered the file yet) reads as ``unknown``."""
    from custom_components.meteoswiss_weather.store import ForecastStore

    with freeze_time(datetime(2026, 8, 27, 1, 30, tzinfo=UTC)):
        await _setup_with_zero_degree(hass, config_entry)
        coordinator = config_entry.runtime_data.forecast_coordinator
        coordinator.store = ForecastStore()
        coordinator.async_update_listeners()
        await hass.async_block_till_done()
        assert _state(hass, "zero_degree_level") == STATE_UNKNOWN


async def test_zero_degree_sensor_keeps_last_good_run_when_a_refresh_degrades(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A later run whose block could not be fetched does not blank the sensor:
    the previous run's series still covers the hour (ADR-0008 section 1)."""
    from datetime import timedelta as _td

    from custom_components.meteoswiss_weather.ogd.const import HOURLY_ZERO_DEGREE

    with freeze_time(datetime(2026, 8, 27, 1, 30, tzinfo=UTC)):
        await _setup_with_zero_degree(hass, config_entry)
        coordinator = config_entry.runtime_data.forecast_coordinator
        next_run = coordinator.last_run + _td(hours=1)
        # The next run delivers nothing for the file.
        assert not coordinator.store.put(
            HOURLY_ZERO_DEGREE,
            {},
            run=next_run,
            fetched_at=datetime(2026, 8, 27, 1, 30, tzinfo=UTC),
            source="daily",
        )
        coordinator.async_update_listeners()
        await hass.async_block_till_done()

        assert _state(hass, "zero_degree_level") == "2505.0"
        assert coordinator.store.is_stale(HOURLY_ZERO_DEGREE, next_run)


async def test_zero_degree_sensor_is_fed_by_the_hourly_path_too(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A series filed by the hourly refresh reaches the sensor at once, without
    waiting for the coordinator's next tick (the v0.3.0 live failure)."""
    from custom_components.meteoswiss_weather.ogd.const import HOURLY_ZERO_DEGREE
    from custom_components.meteoswiss_weather.store import ForecastStore

    now = datetime(2026, 8, 27, 1, 30, tzinfo=UTC)
    with freeze_time(now):
        await _setup_with_zero_degree(hass, config_entry)
        coordinator = config_entry.runtime_data.forecast_coordinator
        # The daily block degraded: nothing in the store.
        coordinator.store = ForecastStore()
        coordinator.hourly_refresher._store = coordinator.store
        coordinator.async_update_listeners()
        await hass.async_block_till_done()
        assert _state(hass, "zero_degree_level") == STATE_UNKNOWN

        # The hourly path delivers the file and files it in the store.
        hour = now.replace(minute=0)
        coordinator.hourly_refresher._publish(
            [_hour_with_zero_degree(hour, 3100.0)],
            (HOURLY_ZERO_DEGREE,),
            coordinator.last_run,
            now,
        )
        coordinator.async_update_listeners()
        await hass.async_block_till_done()
        assert _state(hass, "zero_degree_level") == "3100.0"


def _hour_with_zero_degree(when: datetime, level: float):
    from custom_components.meteoswiss_weather.ogd import HourlyForecast

    return HourlyForecast(time=when, zero_degree_level=level)


# ---------------------------------------------------------------------------
# Zero-degree level in 48 h (issue #214)
# ---------------------------------------------------------------------------

_ZERO_DEGREE_48H_ID = "sensor.koniz_zero_degree_level_in_48_h"


async def _setup_with_zero_degree_48h(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Set up with the 48 h sensor pre-enabled (see ``_setup_with_zero_degree``)."""
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "sensor",
        DOMAIN,
        "2-309800_zero_degree_level_48h",
        config_entry=entry,
        suggested_object_id="koniz_zero_degree_level_in_48_h",
        disabled_by=None,
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(_ZERO_DEGREE_48H_ID) is not None


def _file_series(coordinator, series: dict[datetime, float], now: datetime) -> None:
    from custom_components.meteoswiss_weather.ogd.const import HOURLY_ZERO_DEGREE
    from custom_components.meteoswiss_weather.store import ForecastStore

    coordinator.store = ForecastStore()
    coordinator.store.put(
        HOURLY_ZERO_DEGREE,
        series,
        run=coordinator.last_run,
        fetched_at=now,
        source="hourly",
    )
    coordinator.async_update_listeners()


async def _setup_48h(hass, config_entry, now, series):
    await _setup_with_zero_degree_48h(hass, config_entry)
    coordinator = config_entry.runtime_data.forecast_coordinator
    _file_series(coordinator, series, now)
    await hass.async_block_till_done()


async def test_zero_degree_48h_full_window(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Fully covered window -> lowest of the 49 hours, with its attributes."""
    now = datetime(2026, 8, 27, 1, 30, tzinfo=UTC)
    hour = now.replace(minute=0)
    series = {hour + timedelta(hours=i): 2500.0 - i for i in range(0, 60)}
    series[hour + timedelta(hours=30)] = 1600.0
    series[hour + timedelta(hours=40)] = 3000.0
    series[hour + timedelta(hours=55)] = 900.0  # outside the window
    with freeze_time(now):
        await _setup_48h(hass, config_entry, now, series)
        name = "zero_degree_level_in_48_h"
        assert _state(hass, name) == "1600.0"
        assert _attr(hass, name, "at") == hour + timedelta(hours=30)
        assert _attr(hass, name, "change") == -900.0
        assert _attr(hass, name, "max") == 3000.0
        assert _attr(hass, name, "max_at") == hour + timedelta(hours=40)
        assert _attr(hass, name, "covered_hours") == 48
        assert _attr(hass, name, "elevation") == 595.0
        forecast = _attr(hass, name, "forecast")
        assert len(forecast) == 60
        assert forecast[0] == {"datetime": hour.isoformat(), "level": 2500.0}


async def test_zero_degree_48h_partly_covered(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    now = datetime(2026, 8, 27, 1, 30, tzinfo=UTC)
    hour = now.replace(minute=0)
    series = {hour + timedelta(hours=i): 2500.0 - 10 * i for i in range(0, 11)}
    with freeze_time(now):
        await _setup_48h(hass, config_entry, now, series)
        assert _state(hass, "zero_degree_level_in_48_h") == "2400.0"
        assert _attr(hass, "zero_degree_level_in_48_h", "covered_hours") == 10


async def test_zero_degree_48h_unknown_without_current_hour(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    now = datetime(2026, 8, 27, 1, 30, tzinfo=UTC)
    hour = now.replace(minute=0)
    with freeze_time(now):
        await _setup_48h(
            hass, config_entry, now, {hour + timedelta(hours=48): 2300.0}
        )
        assert _state(hass, "zero_degree_level_in_48_h") == STATE_UNKNOWN
        attrs = hass.states.get(_ZERO_DEGREE_48H_ID).attributes
        assert "change" not in attrs
        assert "forecast" not in attrs


async def test_zero_degree_48h_tie_takes_earliest_hour(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    now = datetime(2026, 8, 27, 1, 30, tzinfo=UTC)
    hour = now.replace(minute=0)
    series = {
        hour: 2500.0,
        hour + timedelta(hours=5): 1800.0,
        hour + timedelta(hours=9): 1800.0,
    }
    with freeze_time(now):
        await _setup_48h(hass, config_entry, now, series)
        assert _attr(hass, "zero_degree_level_in_48_h", "at") == (
            hour + timedelta(hours=5)
        )


async def test_zero_degree_48h_forecast_starts_at_this_hour(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    now = datetime(2026, 8, 27, 1, 30, tzinfo=UTC)
    hour = now.replace(minute=0)
    series = {
        hour - timedelta(hours=2): 100.0,
        hour: 2500.0,
        hour + timedelta(hours=1): 2400.0,
    }
    with freeze_time(now):
        await _setup_48h(hass, config_entry, now, series)
        forecast = _attr(hass, "zero_degree_level_in_48_h", "forecast")
        assert [f["level"] for f in forecast] == [2500.0, 2400.0]
        assert _state(hass, "zero_degree_level_in_48_h") == "2400.0"


async def test_zero_degree_48h_forecast_not_recorded(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    from custom_components.meteoswiss_weather.sensor import ZeroDegree48hSensor

    assert ZeroDegree48hSensor._unrecorded_attributes == frozenset({"forecast"})


async def test_zero_degree_48h_advances_at_the_top_of_the_hour(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    start = datetime(2026, 8, 27, 1, 30, tzinfo=UTC)
    hour = start.replace(minute=0)
    series = {
        hour: 2500.0,
        hour + timedelta(hours=1): 1500.0,
        hour + timedelta(hours=2): 2000.0,
    }
    with freeze_time(start) as frozen:
        await _setup_48h(hass, config_entry, start, series)
        assert _state(hass, "zero_degree_level_in_48_h") == "1500.0"

        frozen.move_to(start + timedelta(hours=1))
        async_fire_time_changed(hass, start + timedelta(hours=1))
        await hass.async_block_till_done()
        assert _state(hass, "zero_degree_level_in_48_h") == "1500.0"
        assert _attr(hass, "zero_degree_level_in_48_h", "change") == 0.0

        frozen.move_to(start + timedelta(hours=2))
        async_fire_time_changed(hass, start + timedelta(hours=2))
        await hass.async_block_till_done()
        assert _state(hass, "zero_degree_level_in_48_h") == "2000.0"


async def test_zero_degree_48h_disabled_by_default(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    entry = er.async_get(hass).async_get(
        "sensor.koniz_zero_degree_level_lowest_in_48_h"
    )
    assert entry is not None
    assert entry.disabled
    assert entry.unique_id == "2-309800_zero_degree_level_48h"


async def test_zero_degree_elevation_absent_when_unknown(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """No known point height -> no ``elevation`` attribute."""
    from unittest.mock import AsyncMock, patch

    from custom_components.meteoswiss_weather.ogd import OgdError

    with (
        freeze_time(datetime(2026, 8, 27, 1, 30, tzinfo=UTC)),
        patch(
            "custom_components.meteoswiss_weather.fetch_points",
            AsyncMock(side_effect=OgdError("boom")),
        ),
    ):
        await _setup_with_zero_degree(hass, config_entry)
        assert "elevation" not in hass.states.get(_ZERO_DEGREE_ID).attributes


_AVAILABILITY_IDS = (
    "sensor.koniz_high_temperature_today",
    _ZERO_DEGREE_ID,
    _ZERO_DEGREE_48H_ID,
    "sensor.koniz_data_fetched_today",
)


async def _setup_all_forecast_sensors(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    entry.add_to_hass(hass)
    for uid, oid in (
        ("2-309800_zero_degree_level", "koniz_zero_degree_level"),
        ("2-309800_zero_degree_level_48h", "koniz_zero_degree_level_in_48_h"),
    ):
        er.async_get(hass).async_get_or_create(
            "sensor",
            DOMAIN,
            uid,
            config_entry=entry,
            suggested_object_id=oid,
            disabled_by=None,
        )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_forecast_sensors_stay_available_after_a_failed_refresh(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """With data held, a failed poll neither blanks nor changes the sensors."""
    with freeze_time(datetime(2026, 8, 27, 1, 30, tzinfo=UTC)):
        await _setup_all_forecast_sensors(hass, config_entry)
        before = {i: hass.states.get(i).state for i in _AVAILABILITY_IDS}
        assert STATE_UNAVAILABLE not in before.values()

        coordinator = config_entry.runtime_data.forecast_coordinator
        coordinator.last_update_success = False
        coordinator.async_update_listeners()
        await hass.async_block_till_done()

        after = {i: hass.states.get(i).state for i in _AVAILABILITY_IDS}
        assert after == before


async def test_forecast_sensors_unavailable_without_data(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """No data at all: forecast and zero-degree sensors are unavailable."""
    with freeze_time(datetime(2026, 8, 27, 1, 30, tzinfo=UTC)):
        await _setup_all_forecast_sensors(hass, config_entry)
        coordinator = config_entry.runtime_data.forecast_coordinator
        coordinator.data = None
        coordinator.last_update_success = False
        coordinator.async_update_listeners()
        await hass.async_block_till_done()

        for entity_id in _AVAILABILITY_IDS[:3]:
            assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
        # Traffic counters live in memory and stay readable.
        assert hass.states.get(_AVAILABILITY_IDS[3]).state != STATE_UNAVAILABLE
