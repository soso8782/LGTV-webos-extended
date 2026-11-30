"""Check migration, webhook routing, and the options form."""

from http import HTTPStatus
from unittest.mock import AsyncMock, Mock

from homeassistant.components import webhook
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lg_webos_extras.const import (
    CONF_FIRETV_ENTITY,
    CONF_TIVIMATE_WEBHOOK_ID,
    CONF_TV_ENTITY,
    DOMAIN,
)
from custom_components.lg_webos_extras.tivimate import LEGACY_WEBHOOK_ID


@pytest.fixture(autouse=True)
def custom_integrations(enable_custom_integrations):
    """Allow Home Assistant to load the integration under test."""


async def post_channel(hass: HomeAssistant, webhook_id: str, channel: str) -> str | None:
    """Send a local report through Home Assistant's webhook dispatcher."""
    request = Mock(
        remote="127.0.0.1",
        method="POST",
        content=AsyncMock(),
        json=AsyncMock(return_value={"channel": channel, "program": "News"}),
    )
    request.content.read.return_value = b""
    response = await webhook.async_handle_webhook(hass, webhook_id, request)
    assert response.status == HTTPStatus.OK
    return response.text


async def test_migrated_entries_keep_separate_webhooks(hass: HomeAssistant) -> None:
    """Only the chosen migrated entry accepts the legacy ID, even when it loads second."""
    living_room = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_TV_ENTITY: "media_player.living_room"},
        options={CONF_FIRETV_ENTITY: "media_player.living_room_fire_tv"},
    )
    bedroom = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_TV_ENTITY: "media_player.bedroom"},
    )
    bedroom.add_to_hass(hass)
    living_room.add_to_hass(hass)

    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    living_id = living_room.data[CONF_TIVIMATE_WEBHOOK_ID]
    bedroom_id = bedroom.data[CONF_TIVIMATE_WEBHOOK_ID]
    assert living_id != bedroom_id
    assert living_room.minor_version == bedroom.minor_version == 2

    assert await post_channel(hass, LEGACY_WEBHOOK_ID, "Legacy") == "ok"
    assert living_room.runtime_data.tivimate.data["channel"] == "Legacy"
    assert not bedroom.runtime_data.tivimate.data.get("channel")

    assert await post_channel(hass, bedroom_id, "Bedroom") == "ok"
    assert await post_channel(hass, living_id, "Living room") == "ok"
    assert bedroom.runtime_data.tivimate.data["channel"] == "Bedroom"
    assert living_room.runtime_data.tivimate.data["channel"] == "Living room"

    assert await hass.config_entries.async_unload(living_room.entry_id)
    assert not await post_channel(hass, living_id, "Unloaded")
    assert not await post_channel(hass, LEGACY_WEBHOOK_ID, "Unloaded")
    assert await post_channel(hass, bedroom_id, "Bedroom still connected") == "ok"

    assert await hass.config_entries.async_setup(living_room.entry_id)
    assert living_room.data[CONF_TIVIMATE_WEBHOOK_ID] == living_id
    assert await post_channel(hass, living_id, "Reconnected") == "ok"
    assert await post_channel(hass, LEGACY_WEBHOOK_ID, "Legacy reconnected") == "ok"


async def test_new_entry_displays_webhook_path(hass: HomeAssistant) -> None:
    """A new TV gets an independent webhook visible in the options form."""
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert form["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {CONF_TV_ENTITY: "media_player.new_tv"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    webhook_id = entry.data[CONF_TIVIMATE_WEBHOOK_ID]
    assert len(webhook_id) == 64
    options = await hass.config_entries.options.async_init(entry.entry_id)
    assert options["type"] is FlowResultType.MENU
    assert options["description_placeholders"]["webhook_path"] == webhook.async_generate_path(webhook_id)
    general = await hass.config_entries.options.async_configure(
        options["flow_id"], {"next_step_id": "general"},
    )
    assert general["step_id"] == "general"
    assert general["type"] is FlowResultType.FORM
    assert await post_channel(hass, webhook_id, "New TV") == "ok"
    assert not await post_channel(hass, LEGACY_WEBHOOK_ID, "Legacy")
