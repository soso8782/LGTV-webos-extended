"""Configure and apply modes from the user-facing options flow and buttons."""

from homeassistant.const import ATTR_ENTITY_ID, STATE_ON
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lg_webos_extras.const import (
    CONF_FIRETV_ENTITY,
    CONF_FIRETV_INPUT,
    CONF_MODES,
    CONF_TIVIMATE_WEBHOOK_ID,
    CONF_TV_ENTITY,
    CONF_WARNING,
    DOMAIN,
)

TV = "media_player.test_tv"
FIRE_TV = "media_player.fire_tv"


async def test_configure_and_apply_night_mode(hass: HomeAssistant, enable_custom_integrations) -> None:
    """The configured button applies the TV source, output, and even a volume of zero."""
    entry = MockConfigEntry(
        domain=DOMAIN, minor_version=2,
        data={CONF_TV_ENTITY: TV, CONF_TIVIMATE_WEBHOOK_ID: "test-night-mode"},
        options={CONF_WARNING: False},
    )
    entry.add_to_hass(hass)
    hass.states.async_set(TV, STATE_ON, {"source_list": ["HDMI 1", "HDMI 2"]})
    assert await hass.config_entries.async_setup(entry.entry_id)

    menu = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(menu["flow_id"], {"next_step_id": "night"})
    assert form["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"source": "HDMI 2", "sound_output": "tv_speaker", "volume": 0},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_WARNING] is False

    calls = []

    @callback
    def track(call: ServiceCall) -> None:
        calls.append((call.service, dict(call.data)))

    hass.services.async_register("media_player", "select_source", track)
    hass.services.async_register("webostv", "select_sound_output", track)
    hass.services.async_register("media_player", "volume_set", track)

    entity_id = er.async_get(hass).async_get_entity_id("button", DOMAIN, f"{entry.entry_id}_mode_night")
    assert entity_id is not None
    await hass.services.async_call("button", "press", {ATTR_ENTITY_ID: entity_id}, blocking=True)
    assert calls == [
        ("select_source", {ATTR_ENTITY_ID: TV, "source": "HDMI 2"}),
        ("select_sound_output", {ATTR_ENTITY_ID: TV, "sound_output": "tv_speaker"}),
        ("volume_set", {ATTR_ENTITY_ID: TV, "volume_level": 0.0}),
    ]


async def test_firetv_mode_uses_existing_launch_actions(
    hass: HomeAssistant, enable_custom_integrations,
) -> None:
    """The movie mode switches to the Fire TV's HDMI and launches its configured app."""
    entry = MockConfigEntry(
        domain=DOMAIN, minor_version=2,
        data={CONF_TV_ENTITY: TV, CONF_TIVIMATE_WEBHOOK_ID: "test-movie-mode"},
        options={
            CONF_FIRETV_ENTITY: FIRE_TV,
            CONF_FIRETV_INPUT: "HDMI 2",
            CONF_MODES: {"movie": {"firetv_app": "Netflix"}},
        },
    )
    entry.add_to_hass(hass)
    hass.states.async_set(TV, STATE_ON, {"source": "HDMI 1"})
    assert await hass.config_entries.async_setup(entry.entry_id)

    firetv = MockConfigEntry(
        domain="fire2mqtt", data={"device_id": "fire1", "topic_prefix": "test-fire"},
    )
    firetv.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "media_player", "fire2mqtt", "fire1", suggested_object_id="fire_tv", config_entry=firetv,
    )
    calls = []

    @callback
    def track(call: ServiceCall) -> None:
        calls.append((call.service, dict(call.data)))

    hass.services.async_register("media_player", "select_source", track)
    hass.services.async_register("mqtt", "publish", track)
    mode = registry.async_get_entity_id("button", DOMAIN, f"{entry.entry_id}_mode_movie")
    await hass.services.async_call("button", "press", {ATTR_ENTITY_ID: mode}, blocking=True)

    assert calls == [
        ("select_source", {ATTR_ENTITY_ID: TV, "source": "HDMI 2"}),
        ("publish", {"topic": "test-fire/fire1/cmd/power", "payload": "wake"}),
        ("publish", {"topic": "test-fire/fire1/cmd/launch", "payload": "com.netflix.ninja"}),
    ]
