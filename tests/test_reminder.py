"""Check next-programme scheduling from reports sent by the bridge."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from homeassistant.components.media_player.const import MediaPlayerState
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.lg_webos_extras.const import (
    CONF_FIRETV_ENTITY,
    CONF_FIRETV_INPUT,
    CONF_TIVIMATE_REMINDER,
    CONF_TIVIMATE_REMINDER_MINUTES,
    CONF_TIVIMATE_WEBHOOK_ID,
    CONF_TV_ENTITY,
    DOMAIN,
)
from custom_components.lg_webos_extras.reminder import current_program_end
from custom_components.lg_webos_extras.tivimate import TIVIMATE_PACKAGE

TV = "media_player.test_tv"
FIRE_TV = "media_player.fire_tv"


def test_current_program_time_crosses_midnight() -> None:
    """The same midnight-spanning interval resolves on either side of midnight."""
    zone = ZoneInfo("Europe/Bratislava")
    expected = datetime(2026, 1, 23, 23, 10, tzinfo=UTC)
    for observed in (
        datetime(2026, 1, 23, 23, 58, tzinfo=zone),
        datetime(2026, 1, 24, 0, 5, tzinfo=zone),
    ):
        assert current_program_end("23:55 – 0.10", observed) == expected
        assert current_program_end("19:00 - 19:30", observed) is None
        assert current_program_end("0:10", observed) is None


async def test_reminder_tracks_channel_and_active_input(
    hass: HomeAssistant, enable_custom_integrations, freezer,
) -> None:
    """A channel change or leaving Fire TV cancels the previous notification."""
    start = datetime(2026, 1, 23, 19, 10, tzinfo=UTC)
    freezer.move_to(start)
    await hass.config.async_set_time_zone("UTC")
    hass.states.async_set(TV, STATE_ON, {"source": "HDMI 2"})
    hass.states.async_set(FIRE_TV, MediaPlayerState.PLAYING, {"app_id": TIVIMATE_PACKAGE})
    entry = MockConfigEntry(
        domain=DOMAIN, minor_version=2,
        data={CONF_TV_ENTITY: TV, CONF_TIVIMATE_WEBHOOK_ID: "test-reminders"},
        options={
            CONF_FIRETV_ENTITY: FIRE_TV,
            CONF_FIRETV_INPUT: "HDMI 2",
            CONF_TIVIMATE_REMINDER: True,
            CONF_TIVIMATE_REMINDER_MINUTES: 5,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    bridge = entry.runtime_data.tivimate

    def change_time(minute: int) -> None:
        when = start + timedelta(minutes=minute)
        freezer.move_to(when)
        async_fire_time_changed(hass, when)

    with patch("homeassistant.components.persistent_notification.async_create") as notify:
        bridge.update({"channel": "First", "program_time": "19:00 - 19:20", "next_program": "Sport"})
        next_data = {"channel": "Second", "program_time": "19:00 - 19:30", "next_program": "News"}
        bridge.update(next_data)

        change_time(5)
        await hass.async_block_till_done()
        notify.assert_not_called()

        hass.states.async_set(TV, STATE_ON, {"source": "HDMI 1"})
        await hass.async_block_till_done()
        change_time(15)
        await hass.async_block_till_done()
        notify.assert_not_called()

        hass.states.async_set(TV, STATE_ON, {"source": "HDMI 2"})
        await hass.async_block_till_done()
        notify.assert_called_once()
        message = notify.call_args.args[1]
        assert "Second" in message and "News" in message and "19:30" in message

        bridge.update(next_data)
        change_time(18)
        await hass.async_block_till_done()
        notify.assert_called_once()

        bridge.update({"channel": "Second", "program_time": "19:20 - 19:50", "next_program": "Film"})
        change_time(34)
        await hass.async_block_till_done()
        notify.assert_called_once()

        change_time(35)
        await hass.async_block_till_done()
        assert notify.call_count == 2
        assert "Film" in notify.call_args.args[1]
