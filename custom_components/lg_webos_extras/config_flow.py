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
    CONF_MODES,
    CONF_MODE_FIRETV_APP,
    CONF_MODE_SOUND_OUTPUT,
    CONF_MODE_SOURCE,
    CONF_MODE_VOLUME,
    CONF_SCREEN_OFF_SEQ,
    CONF_TIVIMATE_REMINDER,
    CONF_TIVIMATE_REMINDER_MINUTES,
    CONF_TIVIMATE_WEBHOOK_ID,
    CONF_TV_ENTITY,
    CONF_WARNING,
    DEFAULT_FIRETV_APPS,
    DEFAULT_REMINDER_MINUTES,
    DOMAIN,
    FIRE2MQTT_DOMAIN,
    SOUND_OUTPUTS,
    TV_MODES,
    WEBOSTV_DOMAIN,
)
from .controls import configured_firetv_apps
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


GENERAL_OPTIONS = (
    CONF_WARNING, CONF_APPS, CONF_FIRETV_ENTITY, CONF_FIRETV_INPUT,
    CONF_FIRETV_APPS, CONF_SCREEN_OFF_SEQ,
)


class LgWebosExtrasOptionsFlow(OptionsFlow):
    """Configure the timer, TV, and Fire TV options."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=["general", *TV_MODES, "reminders"],
            description_placeholders={
                "webhook_path": webhook.async_generate_path(self._entry.data[CONF_TIVIMATE_WEBHOOK_ID])
            },
        )

    async def async_step_general(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            saved = {
                key: value for key, value in self._entry.options.items() if key not in GENERAL_OPTIONS
            }
            return self.async_create_entry(data={**saved, **user_input})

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
        return self.async_show_form(step_id="general", data_schema=schema)

    async def async_step_movie(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self._show_mode("movie", user_input)

    async def async_step_gaming(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self._show_mode("gaming", user_input)

    async def async_step_night(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self._show_mode("night", user_input)

    def _show_mode(self, mode: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        modes = dict(self._entry.options.get(CONF_MODES, {}))
        existing = modes.get(mode, {})
        firetv_apps = configured_firetv_apps(self._entry.options)
        errors: dict[str, str] = {}

        if user_input is not None:
            settings = {
                key: value.strip() if isinstance(value, str) else value
                for key, value in user_input.items()
            }
            settings = {key: value for key, value in settings.items() if value is not None and value != ""}
            app = settings.get(CONF_MODE_FIRETV_APP)
            if app and settings.get(CONF_MODE_SOURCE):
                errors[CONF_MODE_FIRETV_APP] = "mode_input_conflict"
            elif app and app not in firetv_apps:
                errors[CONF_MODE_FIRETV_APP] = "mode_app_missing"
            else:
                if settings:
                    modes[mode] = settings
                else:
                    modes.pop(mode, None)
                return self.async_create_entry(data={**self._entry.options, CONF_MODES: modes})

        defaults = existing if user_input is None else user_input
        tv = self.hass.states.get(self._entry.data[CONF_TV_ENTITY])
        sources = set(tv.attributes.get("source_list") or []) if tv else set()
        if configured_source := existing.get(CONF_MODE_SOURCE):
            sources.add(configured_source)
        app_names = set(firetv_apps)
        if configured_app := existing.get(CONF_MODE_FIRETV_APP):
            app_names.add(configured_app)

        schema = self.add_suggested_values_to_schema(
            vol.Schema({
                vol.Optional(CONF_MODE_SOURCE): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=sorted(sources), custom_value=True, mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_MODE_FIRETV_APP): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=sorted(app_names), mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_MODE_SOUND_OUTPUT): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=SOUND_OUTPUTS, mode=selector.SelectSelectorMode.DROPDOWN,
                        translation_key="mode_sound_output",
                    )
                ),
                vol.Optional(CONF_MODE_VOLUME): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=100, step=1, mode=selector.NumberSelectorMode.SLIDER,
                        unit_of_measurement="%",
                    )
                ),
            }),
            defaults,
        )
        return self.async_show_form(step_id=mode, data_schema=schema, errors=errors)

    async def async_step_reminders(
        self, user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data={**self._entry.options, **user_input})

        options = self._entry.options
        schema = vol.Schema({
            vol.Required(
                CONF_TIVIMATE_REMINDER, default=options.get(CONF_TIVIMATE_REMINDER, False),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_TIVIMATE_REMINDER_MINUTES,
                default=options.get(CONF_TIVIMATE_REMINDER_MINUTES, DEFAULT_REMINDER_MINUTES),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1, max=30, step=1, mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="min",
                )
            ),
        })
        return self.async_show_form(step_id="reminders", data_schema=schema)
