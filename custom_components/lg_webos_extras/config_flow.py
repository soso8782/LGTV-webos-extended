"""Config flow for LG webOS Extras."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_APPS,
    CONF_FIRETV_APPS,
    CONF_FIRETV_ENTITY,
    CONF_FIRETV_INPUT,
    CONF_SCREEN_OFF_SEQ,
    CONF_TIVIMATE_WEBHOOK_ID,
    CONF_TV_ENTITY,
    CONF_WARNING,
    DEFAULT_FIRETV_APPS,
    DOMAIN,
    FIRE2MQTT_DOMAIN,
    WEBOSTV_DOMAIN,
)
from .entity import default_apps


class LgWebosExtrasConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1
    MINOR_VERSION = 2

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            tv = user_input[CONF_TV_ENTITY]
            await self.async_set_unique_id(tv)
            self._abort_if_unique_id_configured()
            state = self.hass.states.get(tv)
            title = state.name if state else tv
            data = {**user_input, CONF_TIVIMATE_WEBHOOK_ID: webhook.async_generate_id()}
            return self.async_create_entry(title=f"{title} Extras", data=data)

        schema = vol.Schema(
            {
                vol.Required(CONF_TV_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="media_player", integration=WEBOSTV_DOMAIN)
                ),
                vol.Optional(CONF_WARNING, default=True): selector.BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return LgWebosExtrasOptionsFlow(config_entry)


class LgWebosExtrasOptionsFlow(OptionsFlow):
    """Configure the timer, TV, and Fire TV options."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        entry = self._entry
        warning = entry.options.get(CONF_WARNING, entry.data.get(CONF_WARNING, True))

        state = self.hass.states.get(entry.data[CONF_TV_ENTITY])
        sources: list[str] = list(state.attributes.get("source_list") or []) if state else []
        firetv_set = bool(entry.options.get(CONF_FIRETV_ENTITY))
        apps = entry.options.get(CONF_APPS) or ([] if firetv_set else default_apps(sources))
        opt = entry.options
        choices = sorted(set(sources) | set(apps))

        schema = vol.Schema(
            {
                vol.Optional(CONF_WARNING, default=warning): selector.BooleanSelector(),
                vol.Optional(CONF_APPS, default=apps): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=choices,
                        multiple=True,
                        custom_value=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(
                    CONF_FIRETV_ENTITY,
                    description={"suggested_value": opt.get(CONF_FIRETV_ENTITY)},
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="media_player", integration=FIRE2MQTT_DOMAIN)
                ),
                vol.Optional(
                    CONF_FIRETV_INPUT,
                    description={"suggested_value": opt.get(CONF_FIRETV_INPUT)},
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=sorted(set(sources)),
                        custom_value=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(
                    CONF_FIRETV_APPS,
                    description={"suggested_value": opt.get(CONF_FIRETV_APPS, DEFAULT_FIRETV_APPS)},
                ): selector.TextSelector(),
                vol.Optional(
                    CONF_SCREEN_OFF_SEQ,
                    description={"suggested_value": entry.options.get(CONF_SCREEN_OFF_SEQ, "")},
                ): selector.TextSelector(),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            description_placeholders={
                "webhook_path": webhook.async_generate_path(entry.data[CONF_TIVIMATE_WEBHOOK_ID])
            },
        )
