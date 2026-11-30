"""Recognize HBO Max names and mirror supported playback metadata."""

from homeassistant.components.media_player.const import MediaPlayerEntityFeature, MediaPlayerState
from homeassistant.const import ATTR_ENTITY_ID, ATTR_SUPPORTED_FEATURES, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.lg_webos_extras.const import (
    CONF_APPS,
    CONF_FIRETV_ENTITY,
    CONF_FIRETV_INPUT,
    CONF_TIVIMATE_WEBHOOK_ID,
    CONF_TV_ENTITY,
    DOMAIN,
)

TV = "media_player.test_tv"
FIRE_TV = "media_player.fire_tv"


@pytest.fixture(autouse=True)
def custom_integrations(enable_custom_integrations):
    """Allow Home Assistant to load the integration under test."""


async def setup_extras(hass: HomeAssistant, options: dict) -> tuple[str, str]:
    entry = MockConfigEntry(
        domain=DOMAIN, minor_version=2,
        data={CONF_TV_ENTITY: TV, CONF_TIVIMATE_WEBHOOK_ID: "test-hbo-max"},
        options=options,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    registry = er.async_get(hass)
    select = registry.async_get_entity_id("select", DOMAIN, f"{entry.entry_id}_app")
    sensor = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_hbo_max_playback")
    assert select is not None and sensor is not None
    return select, sensor


async def test_webos_alias_preserves_the_configured_option(hass: HomeAssistant) -> None:
    """A stored 'HBO Max' favourite tracks the TV's 'Max' name and launches it."""
    hass.states.async_set(
        TV, MediaPlayerState.PLAYING, {"source": "Max", "source_list": ["Max", "Netflix"]},
    )
    select, sensor = await setup_extras(hass, {CONF_APPS: ["HBO Max", "Netflix"]})

    assert hass.states.get(select).state == "HBO Max"
    playback = hass.states.get(sensor)
    assert playback.state == "HBO Max"
    assert playback.attributes["player"] == TV
    assert "media_position" not in playback.attributes

    hass.states.async_set(TV, STATE_ON, {"source": "Netflix", "source_list": ["Max", "Netflix"]})
    await hass.async_block_till_done()
    assert hass.states.get(sensor).state == STATE_UNAVAILABLE
    calls = async_mock_service(hass, "media_player", "select_source")
    await hass.services.async_call(
        "select", "select_option", {ATTR_ENTITY_ID: select, "option": "HBO Max"}, blocking=True,
    )
    assert [dict(call.data) for call in calls] == [{ATTR_ENTITY_ID: TV, "source": "Max"}]


async def test_active_webos_app_id_is_shown_outside_favourites(hass: HomeAssistant) -> None:
    """A recognised app ID is useful even when there is no HBO Max favourite."""
    hass.states.async_set(TV, STATE_ON, {"app_id": "com.hbo.hbomax", "source_list": ["Netflix"]})
    select, sensor = await setup_extras(hass, {CONF_APPS: ["Netflix"]})
    assert hass.states.get(select).state == "HBO Max"
    assert hass.states.get(sensor).state == "HBO Max"
    assert "HBO Max" in hass.states.get(select).attributes["options"]


async def test_firetv_uses_alias_and_exposes_only_active_playback(hass: HomeAssistant) -> None:
    """A playing Fire TV provides media data only while its TV input is selected."""
    hass.states.async_set(TV, STATE_ON, {"source": "HDMI 2"})
    attrs = {
        "source": "Max (HBO)",
        "app_id": "com.hbo.hbonow",
        "media_title": "The Departed",
        "media_duration": 9060,
        "media_position": 25,
    }
    hass.states.async_set(FIRE_TV, MediaPlayerState.PLAYING, attrs)
    select, sensor = await setup_extras(
        hass, {CONF_FIRETV_ENTITY: FIRE_TV, CONF_FIRETV_INPUT: "HDMI 2"},
    )
    assert hass.states.get(select).state == "HBO Max"
    playback = hass.states.get(sensor)
    assert playback.state == "The Departed"
    assert playback.attributes["player"] == FIRE_TV
    assert playback.attributes["playback_state"] == MediaPlayerState.PLAYING
    assert playback.attributes["media_duration"] == 9060
    assert playback.attributes["media_position"] == 25

    hass.states.async_set(
        FIRE_TV, MediaPlayerState.PAUSED, {**attrs, "media_title": "Max (HBO) — no title info"},
    )
    await hass.async_block_till_done()
    assert hass.states.get(sensor).state == "HBO Max"
    assert hass.states.get(sensor).attributes["playback_state"] == MediaPlayerState.PAUSED

    hass.states.async_set(TV, STATE_ON, {"source": "HDMI 1"})
    await hass.async_block_till_done()
    assert hass.states.get(sensor).state == STATE_UNAVAILABLE
    assert hass.states.get(select).state != "HBO Max"


async def test_firetv_prefers_the_installed_hbo_source(hass: HomeAssistant) -> None:
    """Use Fire2MQTT's installed source instead of guessing its package."""
    hass.states.async_set(TV, STATE_ON, {"source": "HDMI 2"})
    select, _ = await setup_extras(hass, {CONF_FIRETV_ENTITY: FIRE_TV, CONF_FIRETV_INPUT: "HDMI 2"})
    firetv = MockConfigEntry(domain="fire2mqtt", data={"device_id": "fire1"})
    firetv.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "media_player", "fire2mqtt", "fire1", suggested_object_id="fire_tv", config_entry=firetv,
    )
    hass.states.async_set(FIRE_TV, MediaPlayerState.IDLE, {"source_list": ["Max (HBO)"]})
    wake = async_mock_service(hass, "mqtt", "publish")
    launch = async_mock_service(hass, "media_player", "select_source")
    await hass.services.async_call(
        "select", "select_option", {ATTR_ENTITY_ID: select, "option": "HBO Max"}, blocking=True,
    )
    assert [call.data["payload"] for call in wake] == ["wake"]
    assert [dict(call.data) for call in launch] == [{ATTR_ENTITY_ID: FIRE_TV, "source": "Max (HBO)"}]


async def test_next_button_tracks_hbo_and_next_feature(hass: HomeAssistant) -> None:
    """Only direct a supported next-track command to the active HBO Max Fire TV."""
    hass.states.async_set(TV, STATE_ON, {"source": "HDMI 2"})
    attrs = {"app_id": "com.hbo.hbonow", ATTR_SUPPORTED_FEATURES: 0}
    hass.states.async_set(FIRE_TV, MediaPlayerState.PLAYING, attrs)
    _, sensor = await setup_extras(
        hass, {CONF_FIRETV_ENTITY: FIRE_TV, CONF_FIRETV_INPUT: "HDMI 2"},
    )
    registry = er.async_get(hass)
    entry_id = registry.async_get(sensor).config_entry_id
    button = registry.async_get_entity_id("button", DOMAIN, f"{entry_id}_hbo_max_next")
    assert button is not None
    assert hass.states.get(button).state == STATE_UNAVAILABLE

    attrs[ATTR_SUPPORTED_FEATURES] = MediaPlayerEntityFeature.NEXT_TRACK
    hass.states.async_set(FIRE_TV, MediaPlayerState.PAUSED, attrs)
    await hass.async_block_till_done()
    next_calls = async_mock_service(hass, "media_player", "media_next_track")
    await hass.services.async_call("button", "press", {ATTR_ENTITY_ID: button}, blocking=True)
    assert [dict(call.data) for call in next_calls] == [{ATTR_ENTITY_ID: FIRE_TV}]

    hass.states.async_set(FIRE_TV, MediaPlayerState.PLAYING, {**attrs, "app_id": "com.netflix.ninja"})
    await hass.async_block_till_done()
    assert hass.states.get(button).state == STATE_UNAVAILABLE

    hass.states.async_set(FIRE_TV, MediaPlayerState.PLAYING, attrs)
    hass.states.async_set(TV, STATE_ON, {"source": "HDMI 1"})
    await hass.async_block_till_done()
    assert hass.states.get(button).state == STATE_UNAVAILABLE
