"""Tests for diagnostics (issue #15).

Covers the config-entry diagnostics payload and the availability/resilience
contracts. Sensor entities flip to ``unavailable`` after a coordinator
failure and recover on the next successful update (standard
``CoordinatorEntity`` behaviour). The weather entity uses a data-presence
check (issue #108) so it stays available across transient failures as long
as it has previously fetched data. Also covers repair-issue creation on
:class:`~ogd.OgdParseError` and deletion on the subsequent successful parse.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry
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
from custom_components.meteoswiss_weather.coordinator import parse_issue_id
from custom_components.meteoswiss_weather.ogd import OgdConnectionError, OgdParseError
from custom_components.meteoswiss_weather.ogd.const import station_now_url

_STATION_ABBR = "BER"
_WEATHER_ENTITY = "weather.koniz"
_TEMP_SENSOR = "sensor.koniz_temperature"


@pytest.fixture
def config_entry() -> MockConfigEntry:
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
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


# ---------------------------------------------------------------------------
# Diagnostics payload
# ---------------------------------------------------------------------------


async def test_diagnostics_payload(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """async_get_config_entry_diagnostics returns the expected structure."""
    from custom_components.meteoswiss_weather.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    await _setup(hass, config_entry)

    diag = await async_get_config_entry_diagnostics(hass, config_entry)

    # Entry section — postal_code is redacted.
    assert diag["entry"]["data"]["postal_code"] == "**REDACTED**"
    assert diag["entry"]["data"]["point_id"] == 309800
    assert diag["entry"]["options"] == {}

    # Point section — location fields are redacted.
    point = diag["point"]
    assert point["point_id"] == 309800
    assert point["postal_code"] == "**REDACTED**"
    assert point["lat"] == "**REDACTED**"
    assert point["lon"] == "**REDACTED**"

    assert diag["station_abbr"] == _STATION_ABBR

    # Station coordinator populated after a successful setup.
    sc = diag["station_coordinator"]
    assert sc["last_update_success"] is True
    assert sc["last_success"] is not None
    assert sc["last_exception"] is None

    # Forecast coordinator populated after a successful setup.
    fc = diag["forecast_coordinator"]
    assert fc["last_update_success"] is True
    assert fc["last_success"] is not None
    assert fc["last_run"] is not None
    assert fc["last_exception"] is None
    # The store reports which run and path delivered each series (ADR-0008).
    zero_degree = fc["store"]["zprfr0hs"]
    assert zero_degree["source"] == "daily"
    assert zero_degree["run"] == fc["last_run"]
    assert zero_degree["hours"] == 24
    assert zero_degree["stale"] is False
    # Provenance also carries the fetch ladder level and layout (ADR-0008 §5).
    assert "level" in zero_degree
    assert "layout" in zero_degree
    # A cold start: nothing was restored from the forecast snapshot (#295).
    assert fc["forecast_restored"] is False


async def test_diagnostics_report_forecast_restore_without_dumping_it(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """After a restart from the snapshot the dump says so, and only that (#295).

    The snapshot carries the point id and the forecast values; neither the
    snapshot nor any of its parts appear in the dump, and the location fields
    stay redacted.
    """
    import json
    from datetime import UTC, datetime

    from freezegun import freeze_time
    from pytest_homeassistant_custom_component.common import flush_store

    from custom_components.meteoswiss_weather.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    # At the fixture run, so the snapshot is younger than its 24 h limit.
    with freeze_time(datetime(2026, 8, 27, 2, 0, tzinfo=UTC)):
        await _setup(hass, config_entry)
        fc_store = config_entry.runtime_data.forecast_coordinator._forecast_store
        await flush_store(fc_store)
        assert await hass.config_entries.async_unload(config_entry.entry_id)
        await hass.async_block_till_done()
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)

        diag = await async_get_config_entry_diagnostics(hass, config_entry)
    fc = diag["forecast_coordinator"]
    assert fc["forecast_restored"] is True
    dump = json.dumps(diag)
    for snapshot_key in ("fingerprint", "refresher", "backend_daily", "snapshot"):
        assert f'"{snapshot_key}"' not in dump
    assert "3098" not in dump.replace("309800", "")
    assert diag["point"]["lat"] == "**REDACTED**"


async def test_diagnostics_after_station_failure(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """After a station error, last_update_success is False and last_exception is set."""
    from custom_components.meteoswiss_weather.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.station_coordinator
    mock_ogd.clear_requests()
    mock_ogd.get(station_now_url(_STATION_ABBR), status=500)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    diag = await async_get_config_entry_diagnostics(hass, config_entry)
    sc = diag["station_coordinator"]
    assert sc["last_update_success"] is False
    assert sc["last_exception"] is not None


async def test_diagnostics_snow_station_imis_block_only(
    hass: HomeAssistant,
    mock_slf: AiohttpClientMocker,
) -> None:
    """A snow-station entry's diagnostics carry only the IMIS block (ADR-0011)."""
    from custom_components.meteoswiss_weather.const import (
        CONF_ENTRY_TYPE,
        CONF_IMIS_STATION_CODE,
        CONF_IMIS_STATION_ELEVATION,
        CONF_IMIS_STATION_NAME,
        ENTRY_TYPE_SNOW_STATION,
    )
    from custom_components.meteoswiss_weather.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="imis-STH2",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_SNOW_STATION,
            CONF_IMIS_STATION_CODE: "STH2",
            CONF_IMIS_STATION_NAME: "Vorderstocken",
            CONF_IMIS_STATION_ELEVATION: 1791.0,
        },
        title="Vorderstocken",
    )
    await _setup(hass, entry)

    diag = await async_get_config_entry_diagnostics(hass, entry)

    # Only the entry section and the IMIS block are present — no point entry
    # coordinators (station/forecast/precip) for a snow-station entry.
    assert set(diag) == {"entry", "imis_coordinator"}
    ic = diag["imis_coordinator"]
    assert ic["station_code"] == "STH2"
    assert ic["station_name"] == "Vorderstocken"
    assert ic["elevation"] == 1791.0
    assert ic["last_update_success"] is True


# ---------------------------------------------------------------------------
# Availability: weather entity
# ---------------------------------------------------------------------------


async def test_weather_stays_available_after_transient_station_failure(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Weather entity stays available on a transient station failure (issue #108).

    The coordinator retains last-good data so the entity reports its previous
    state; only ``last_update_success`` flips to ``False``.
    """
    await _setup(hass, config_entry)
    assert hass.states.get(_WEATHER_ENTITY).state != "unavailable"

    coordinator = config_entry.runtime_data.station_coordinator
    mock_ogd.clear_requests()
    mock_ogd.get(station_now_url(_STATION_ABBR), status=503)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # The coordinator data is intact even though last_update_success is False.
    assert coordinator.last_update_success is False
    assert coordinator.data is not None
    assert hass.states.get(_WEATHER_ENTITY).state != "unavailable"


async def test_weather_still_available_after_station_failure_and_recovery(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Weather entity stays available through failure and on recovery."""
    from datetime import UTC, datetime

    from custom_components.meteoswiss_weather.ogd import Observation

    await _setup(hass, config_entry)
    initial_state = hass.states.get(_WEATHER_ENTITY).state
    assert initial_state != "unavailable"

    coordinator = config_entry.runtime_data.station_coordinator
    mock_ogd.clear_requests()
    mock_ogd.get(station_now_url(_STATION_ABBR), status=503)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    # Still not unavailable during the failure window.
    assert hass.states.get(_WEATHER_ENTITY).state != "unavailable"

    # Inject a new successful observation to confirm the entity refreshes.
    obs = Observation(
        station_abbr=_STATION_ABBR,
        timestamp=datetime(2026, 8, 27, 0, 40, tzinfo=UTC),
        temperature=19.5,
    )
    coordinator.async_set_updated_data(obs)
    await hass.async_block_till_done()

    assert hass.states.get(_WEATHER_ENTITY).state != "unavailable"


# ---------------------------------------------------------------------------
# Availability: sensor entity
# ---------------------------------------------------------------------------


async def test_sensor_unavailable_after_station_failure(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Sensor entities become ``unavailable`` when the station coordinator fails."""
    await _setup(hass, config_entry)
    assert hass.states.get(_TEMP_SENSOR).state != "unavailable"

    coordinator = config_entry.runtime_data.station_coordinator
    mock_ogd.clear_requests()
    mock_ogd.get(station_now_url(_STATION_ABBR), status=503)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(_TEMP_SENSOR).state == "unavailable"


async def test_sensor_recovers_after_station_failure(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """Sensor entities recover once the station coordinator succeeds again."""
    from datetime import UTC, datetime

    from custom_components.meteoswiss_weather.ogd import Observation

    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.station_coordinator
    mock_ogd.clear_requests()
    mock_ogd.get(station_now_url(_STATION_ABBR), status=503)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(_TEMP_SENSOR).state == "unavailable"

    # Inject a successful observation directly to confirm recovery.
    obs = Observation(
        station_abbr=_STATION_ABBR,
        timestamp=datetime(2026, 8, 27, 0, 40, tzinfo=UTC),
        temperature=19.5,
    )
    coordinator.async_set_updated_data(obs)
    await hass.async_block_till_done()

    assert hass.states.get(_TEMP_SENSOR).state != "unavailable"


# ---------------------------------------------------------------------------
# Repair issues for OgdParseError
# ---------------------------------------------------------------------------


def _has_parse_issue(hass: HomeAssistant, key: str, entry: MockConfigEntry) -> bool:
    """Whether ``entry``'s parse-error repair issue ``key`` is posted (#251)."""
    issue_id = parse_issue_id(key, entry.entry_id)
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None


async def test_station_parse_error_creates_repair_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A station OgdParseError creates a HA repair issue."""
    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.station_coordinator

    with patch(
        "custom_components.meteoswiss_weather.coordinator.fetch_current",
        side_effect=OgdParseError("bad format"),
    ):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    assert _has_parse_issue(hass, "parse_error_station", config_entry)


async def test_station_parse_error_repair_issue_cleared_on_success(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """The station parse-error repair issue is deleted when parsing succeeds again."""
    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.station_coordinator

    # Trigger the repair issue.
    with patch(
        "custom_components.meteoswiss_weather.coordinator.fetch_current",
        side_effect=OgdParseError("bad format"),
    ):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    assert _has_parse_issue(hass, "parse_error_station", config_entry)

    # A successful refresh clears it.
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert not _has_parse_issue(hass, "parse_error_station", config_entry)


async def test_forecast_parse_error_creates_repair_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A forecast OgdParseError creates a HA repair issue."""
    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.forecast_coordinator

    with patch(
        "custom_components.meteoswiss_weather.coordinator.latest_run_from_day_item",
        side_effect=OgdParseError("stac broken"),
    ):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    assert _has_parse_issue(hass, "parse_error_forecast", config_entry)


async def test_forecast_parse_error_repair_issue_cleared_on_success(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """The forecast parse-error repair issue is deleted when parsing succeeds again."""
    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.forecast_coordinator

    with patch(
        "custom_components.meteoswiss_weather.coordinator.latest_run_from_day_item",
        side_effect=OgdParseError("stac broken"),
    ):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    assert _has_parse_issue(hass, "parse_error_forecast", config_entry)

    # A successful refresh clears it.
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert not _has_parse_issue(hass, "parse_error_forecast", config_entry)


async def test_forecast_connection_error_creates_no_repair_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A forecast OgdConnectionError fails the update without a repair issue.

    Transient connection errors rely on the coordinator's built-in back-off;
    only structural parse errors post a repair issue (see coordinator.py).
    """
    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.forecast_coordinator

    with patch(
        "custom_components.meteoswiss_weather.coordinator.latest_run_from_day_item",
        side_effect=OgdConnectionError("stac unreachable"),
    ):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    assert coordinator.last_update_success is False
    assert not _has_parse_issue(hass, "parse_error_forecast", config_entry)


async def test_forecast_daily_parse_error_creates_repair_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A parse error while fetching the daily files creates the repair issue."""
    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.forecast_coordinator
    # Clear the cached run so the daily-download branch runs again.
    coordinator.last_run = None

    with patch.object(
        coordinator._backend, "fetch_daily", side_effect=OgdParseError("bad daily")
    ):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    assert _has_parse_issue(hass, "parse_error_forecast", config_entry)


async def test_forecast_daily_connection_error_creates_no_repair_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A connection error while fetching the daily files posts no repair issue."""
    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.forecast_coordinator
    coordinator.last_run = None

    with patch.object(
        coordinator._backend,
        "fetch_daily",
        side_effect=OgdConnectionError("daily unreachable"),
    ):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    assert coordinator.last_update_success is False
    assert not _has_parse_issue(hass, "parse_error_forecast", config_entry)


async def test_forecast_hourly_parse_error_creates_repair_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A parse error in the eager hourly refresh creates the repair issue (#124)."""
    from datetime import UTC, datetime

    from custom_components.meteoswiss_weather.demand import hourly_demand
    from custom_components.meteoswiss_weather.ogd import Run

    await _setup(hass, config_entry)

    # The refresher is where hourly I/O happens now; enable its demand and drive
    # it with a discovered run (the entry was set up with the option off).
    refresher = config_entry.runtime_data.forecast_coordinator.hourly_refresher
    refresher._enabled = True
    refresher._demand = hourly_demand(enabled=True)
    run = Run(timestamp=datetime(2026, 8, 27, 2, 0, tzinfo=UTC), assets={})

    with patch.object(
        refresher._backend, "fetch_hourly", side_effect=OgdParseError("bad hourly")
    ):
        assert await refresher.async_refresh(run) is False
        await hass.async_block_till_done()

    assert _has_parse_issue(hass, "parse_error_forecast", config_entry)


async def test_forecast_hourly_connection_error_creates_no_repair_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """A connection error in the eager hourly refresh posts no repair issue (#124)."""
    from datetime import UTC, datetime

    from custom_components.meteoswiss_weather.demand import hourly_demand
    from custom_components.meteoswiss_weather.ogd import Run

    await _setup(hass, config_entry)

    refresher = config_entry.runtime_data.forecast_coordinator.hourly_refresher
    refresher._enabled = True
    refresher._demand = hourly_demand(enabled=True)
    run = Run(timestamp=datetime(2026, 8, 27, 2, 0, tzinfo=UTC), assets={})

    with patch.object(
        refresher._backend,
        "fetch_hourly",
        side_effect=OgdConnectionError("hourly unreachable"),
    ):
        # The refresher swallows the transient error, keeping last-good series.
        assert await refresher.async_refresh(run) is False
        await hass.async_block_till_done()

    assert not _has_parse_issue(hass, "parse_error_forecast", config_entry)


# ---------------------------------------------------------------------------
# Escalated-fetch repair issue (ADR-0008 section 5)
# ---------------------------------------------------------------------------


async def test_escalated_fetch_repair_issue_raised_after_threshold(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """forecast_fetch_escalated_<param> is raised after 3 consecutive L3+ fetches."""
    from datetime import UTC, datetime

    from custom_components.meteoswiss_weather.ogd import Run
    from custom_components.meteoswiss_weather.ogd.const import HOURLY_ZERO_DEGREE

    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.forecast_coordinator
    store = coordinator.store

    run_base = datetime(2026, 9, 18, 5, 0, tzinfo=UTC)
    fake_run = Run(
        timestamp=run_base,
        assets={HOURLY_ZERO_DEGREE: "http://example.com/zprfr0hs.csv"},
    )
    for i in range(3):
        store.put(
            HOURLY_ZERO_DEGREE,
            {run_base.replace(hour=i): float(i)},
            run=run_base.replace(hour=i),
            fetched_at=run_base,
            source="daily",
            level=3,
            bytes_fetched=10_000_000,
        )

    coordinator._sync_escalation_issues(fake_run)
    await hass.async_block_till_done()

    issue_reg = ir.async_get(hass)
    issue_id = f"forecast_fetch_escalated_{HOURLY_ZERO_DEGREE}"
    assert issue_reg.async_get_issue(DOMAIN, issue_id) is not None


async def test_escalated_fetch_repair_issue_clears_when_streak_drops(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_ogd: AiohttpClientMocker,
) -> None:
    """The repair issue is deleted when the escalation streak drops below threshold."""
    from datetime import UTC, datetime

    from custom_components.meteoswiss_weather.ogd import Run
    from custom_components.meteoswiss_weather.ogd.const import HOURLY_ZERO_DEGREE

    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.forecast_coordinator
    store = coordinator.store

    run_base = datetime(2026, 9, 18, 5, 0, tzinfo=UTC)
    fake_run = Run(
        timestamp=run_base,
        assets={HOURLY_ZERO_DEGREE: "http://example.com/zprfr0hs.csv"},
    )
    for i in range(3):
        store.put(
            HOURLY_ZERO_DEGREE,
            {run_base.replace(hour=i): float(i)},
            run=run_base.replace(hour=i),
            fetched_at=run_base,
            source="daily",
            level=3,
            bytes_fetched=10_000_000,
        )
    coordinator._sync_escalation_issues(fake_run)
    await hass.async_block_till_done()

    issue_reg = ir.async_get(hass)
    issue_id = f"forecast_fetch_escalated_{HOURLY_ZERO_DEGREE}"
    assert issue_reg.async_get_issue(DOMAIN, issue_id) is not None

    # A non-escalated fetch resets the streak.
    store.put(
        HOURLY_ZERO_DEGREE,
        {run_base.replace(hour=4): 4.0},
        run=run_base.replace(hour=4),
        fetched_at=run_base,
        source="daily",
        level=1,
    )
    coordinator._sync_escalation_issues(fake_run)
    await hass.async_block_till_done()

    assert issue_reg.async_get_issue(DOMAIN, issue_id) is None
