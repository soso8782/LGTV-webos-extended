"""Shared actions for LG webOS and an optional Fire2MQTT player."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_FIRETV_APPS,
    CONF_FIRETV_ENTITY,
    CONF_FIRETV_INPUT,
    CONF_MODE_FIRETV_APP,
    CONF_MODE_SOUND_OUTPUT,
    CONF_MODE_SOURCE,
    CONF_MODE_VOLUME,
    CONF_TV_ENTITY,
    DEFAULT_FIRETV_APPS,
    DOMAIN,
    FIRE2MQTT_DEFAULT_PREFIX,
    WEBOSTV_DOMAIN,
)


def parse_firetv_apps(text: str) -> dict[str, str]:
    """Parse "Netflix=com.netflix.ninja, TiviMate=ar.tvplayer.tv" into {name: package}."""
    apps: dict[str, str] = {}
    for item in text.replace(";", ",").replace("\n", ",").split(","):
        name, sep, package = item.partition("=")
        if sep and name.strip() and package.strip():
            apps[name.strip()] = package.strip()
    return apps



def configured_firetv_apps(options: Mapping[str, Any]) -> dict[str, str]:
    """Get the named Fire TV apps for an entry."""
    if not options.get(CONF_FIRETV_ENTITY):
        return {}
    return parse_firetv_apps(options.get(CONF_FIRETV_APPS, DEFAULT_FIRETV_APPS) or "")


class TvControls:
    """Run TV actions from the selectors and the mode buttons."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.tv = entry.data[CONF_TV_ENTITY]
        self.firetv: str | None = entry.options.get(CONF_FIRETV_ENTITY) or None
        self.firetv_input: str | None = entry.options.get(CONF_FIRETV_INPUT) or None
        self.firetv_apps = configured_firetv_apps(entry.options)
        self._mode_lock = asyncio.Lock()

    def state_attribute(self, entity_id: str | None, name: str) -> Any:
        state = self.hass.states.get(entity_id) if entity_id else None
        return state.attributes.get(name) if state else None

    async def async_select_source(self, source: str) -> None:
        await self.hass.services.async_call(
            "media_player", "select_source",
            {ATTR_ENTITY_ID: self.tv, "source": source}, blocking=True,
        )

    async def async_select_sound_output(self, output: str) -> None:
        await self.hass.services.async_call(
            WEBOSTV_DOMAIN, "select_sound_output",
            {ATTR_ENTITY_ID: self.tv, "sound_output": output}, blocking=True,
        )

    async def async_launch_firetv(self, name: str) -> None:
        if (package := self.firetv_apps.get(name)) is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="firetv_app_missing",
                translation_placeholders={"app": name},
            )
        ent = er.async_get(self.hass).async_get(self.firetv) if self.firetv else None
        cfg = (
            self.hass.config_entries.async_get_entry(ent.config_entry_id)
            if ent and ent.config_entry_id else None
        )
        if cfg is None or "device_id" not in cfg.data:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="firetv_device_missing",
            )

        if self.firetv_input and self.state_attribute(self.tv, "source") != self.firetv_input:
            await self.async_select_source(self.firetv_input)
        prefix = cfg.data.get("topic_prefix", FIRE2MQTT_DEFAULT_PREFIX)
        topic = f"{prefix}/{cfg.data['device_id']}/cmd"
        await self.hass.services.async_call(
            "mqtt", "publish", {"topic": f"{topic}/power", "payload": "wake"}, blocking=True,
        )
        await self.hass.services.async_call(
            "mqtt", "publish", {"topic": f"{topic}/launch", "payload": package}, blocking=True,
        )

    async def async_apply_mode(self, settings: Mapping[str, Any]) -> None:
        """Apply one mode at a time, in input, sound output, and volume order."""
        async with self._mode_lock:
            if app := settings.get(CONF_MODE_FIRETV_APP):
                await self.async_launch_firetv(app)
            elif source := settings.get(CONF_MODE_SOURCE):
                await self.async_select_source(source)
            if output := settings.get(CONF_MODE_SOUND_OUTPUT):
                await self.async_select_sound_output(output)
            if (volume := settings.get(CONF_MODE_VOLUME)) is not None:
                await self.hass.services.async_call(
                    "media_player", "volume_set",
                    {ATTR_ENTITY_ID: self.tv, "volume_level": volume / 100}, blocking=True,
                )
