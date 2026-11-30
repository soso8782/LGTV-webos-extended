"""Exercise the timer through the select and restore sensor."""

from datetime import timedelta

from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
    mock_restore_cache,
)

from custom_components.lg_webos_extras.const import (
    CONF_TIVIMATE_WEBHOOK_ID,
    CONF_TV_ENTITY,
    DOMAIN,
)

TV = "media_player.test_tv"
END_SENSOR = "sensor.test_tv_sleep_timer_end"
TIMER_SELECT = "select.test_tv_sleep_timer"
CUSTOM_NUMBER = "number.test_tv_custom_sleep_timer"
EXTEND_BUTTON = "button.test_tv_extend_sleep_timer"


@pytest.fixture
async def entry(hass: HomeAssistant, enable_custom_integrations) -> MockConfigEntry:
    """Create an entry and reserve entity IDs before populating the restore cache."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_TV_ENTITY: TV, CONF_TIVIMATE_WEBHOOK_ID: "test-sleep-timer"},
        minor_version=2,
    )
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor", DOMAIN, f"{entry.entry_id}_sleep_timer_end",
        suggested_object_id=END_SENSOR.split(".")[1],
    )
    registry.async_get_or_create(
        "select", DOMAIN, f"{entry.entry_id}_sleep_timer",
        suggested_object_id=TIMER_SELECT.split(".")[1],
    )
    registry.async_get_or_create(
        "number", DOMAIN, f"{entry.entry_id}_custom_sleep_timer",
        suggested_object_id=CUSTOM_NUMBER.split(".")[1],
    )
    registry.async_get_or_create(
        "button", DOMAIN, f"{entry.entry_id}_sleep_timer_extend",
        suggested_object_id=EXTEND_BUTTON.split(".")[1],
    )
    return entry


async def test_restores_timer_and_turns_off_tv(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """A future timestamp from before restart schedules the toast and power off."""
    end = dt_util.utcnow().replace(microsecond=0) + timedelta(minutes=10)
    hass.states.async_set(TV, STATE_ON)
    mock_restore_cache(hass, [State(END_SENSOR, end.isoformat(), {"preset": "15"})])

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    off = async_mock_service(hass, "media_player", "turn_off")
    toast = async_mock_service(hass, "webostv", "command")

    assert dt_util.parse_datetime(hass.states.get(END_SENSOR).state) == end
    assert hass.states.get(TIMER_SELECT).state == "15"

    async_fire_time_changed(hass, end - timedelta(seconds=60))
    await hass.async_block_till_done()
    assert len(toast) == 1
    assert toast[0].data[ATTR_ENTITY_ID] == TV
    assert not off

    async_fire_time_changed(hass, end)
    await hass.async_block_till_done()
    assert [call.data[ATTR_ENTITY_ID] for call in off] == [TV]
    assert hass.states.get(TIMER_SELECT).state == "off"


async def test_manual_power_off_cancels_timer(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """A manual power-off cancels both scheduled actions."""
    hass.states.async_set(TV, STATE_ON)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    off = async_mock_service(hass, "media_player", "turn_off")
    toast = async_mock_service(hass, "webostv", "command")

    await hass.services.async_call(
        "select", "select_option", {ATTR_ENTITY_ID: TIMER_SELECT, "option": "15"}, blocking=True,
    )
    assert hass.states.get(TIMER_SELECT).state == "15"
    end = dt_util.parse_datetime(hass.states.get(END_SENSOR).state)

    hass.states.async_set(TV, STATE_OFF)
    await hass.async_block_till_done()
    assert hass.states.get(TIMER_SELECT).state == "off"
    assert hass.states.get(END_SENSOR).state == STATE_UNKNOWN

    async_fire_time_changed(hass, end + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert not off
    assert not toast


@pytest.mark.parametrize(("tv_state", "minutes"), [(STATE_ON, -10), (STATE_OFF, 10)])
async def test_ignores_stale_timer(
    hass: HomeAssistant, entry: MockConfigEntry, tv_state: str, minutes: int,
) -> None:
    """An expired timer or an already-off TV does not schedule another shutoff."""
    end = dt_util.utcnow() + timedelta(minutes=minutes)
    hass.states.async_set(TV, tv_state)
    mock_restore_cache(hass, [State(END_SENSOR, end.isoformat(), {"preset": "15"})])

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(TIMER_SELECT).state == "off"
    assert hass.states.get(END_SENSOR).state == STATE_UNKNOWN


async def test_custom_timer_and_extend_button(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """A custom duration starts the timer, and extending cancels its original deadline."""
    hass.states.async_set(TV, STATE_ON)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    off = async_mock_service(hass, "media_player", "turn_off")
    async_mock_service(hass, "webostv", "command")

    await hass.services.async_call(
        "number", "set_value", {ATTR_ENTITY_ID: CUSTOM_NUMBER, "value": 23}, blocking=True,
    )
    assert float(hass.states.get(CUSTOM_NUMBER).state) == 23
    assert hass.states.get(TIMER_SELECT).state == "custom"
    old_end = dt_util.parse_datetime(hass.states.get(END_SENSOR).state)

    await hass.services.async_call(
        "button", "press", {ATTR_ENTITY_ID: EXTEND_BUTTON}, blocking=True,
    )
    end = dt_util.parse_datetime(hass.states.get(END_SENSOR).state)
    assert end == old_end + timedelta(minutes=15)
    assert hass.states.get(TIMER_SELECT).state == "custom"

    async_fire_time_changed(hass, old_end + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert not off

    async_fire_time_changed(hass, end + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert len(off) == 1

    await hass.services.async_call(
        "button", "press", {ATTR_ENTITY_ID: EXTEND_BUTTON}, blocking=True,
    )
    assert hass.states.get(TIMER_SELECT).state == "15"
