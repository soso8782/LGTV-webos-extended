"""Select entities: sleep timer and sound output."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from . import ExtrasConfigEntry
from .apps import HBO_MAX, is_hbo_max, is_hbo_max_player, normalize_app
from .const import CONF_APPS, SLEEP_CUSTOM, SLEEP_OFF, SLEEP_OPTIONS, SOUND_OUTPUTS
from .entity import ExtrasEntity, default_apps
from .sleep_timer import SleepTimer


async def async_setup_entry(
    hass: HomeAssistant, entry: ExtrasConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities(
        [
            SleepTimerSelect(hass, entry, entry.runtime_data.timer),
            SoundOutputSelect(hass, entry),
            AppSelect(hass, entry),
        ]
    )


class SleepTimerSelect(ExtrasEntity, SelectEntity):
    """Choose sleep timer length: off / 15 / 30 / ... minutes."""

    _attr_translation_key = "sleep_timer"
    _attr_icon = "mdi:timer-outline"
    _attr_options = SLEEP_OPTIONS

    def __init__(self, hass: HomeAssistant, entry: ExtrasConfigEntry, timer: SleepTimer) -> None:
        super().__init__(hass, entry, "sleep_timer")
        self._timer = timer

    @property
    def available(self) -> bool:
        return self.tv_reachable

    @property
    def current_option(self) -> str:
        if not self._timer.active:
            return SLEEP_OFF
        return self._timer.preset if self._timer.preset in SLEEP_OPTIONS else SLEEP_CUSTOM

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._timer.async_add_listener(self.async_write_ha_state))

    async def async_select_option(self, option: str) -> None:
        if option == SLEEP_OFF:
            self._timer.cancel()
        elif option == SLEEP_CUSTOM:
            self._timer.start_custom(self._timer.custom_minutes)
        else:
            self._timer.start(int(option), preset=option)


class SoundOutputSelect(ExtrasEntity, SelectEntity):
    """Switch between TV speakers, soundbar, headphones..."""

    _attr_translation_key = "sound_output"
    _attr_icon = "mdi:speaker"

    def __init__(self, hass: HomeAssistant, entry: ExtrasConfigEntry) -> None:
        super().__init__(hass, entry, "sound_output")
        self._controls = entry.runtime_data.controls

    @property
    def available(self) -> bool:
        return self.tv_on

    @property
    def current_option(self) -> str | None:
        state = self.hass.states.get(self._tv)
        return state.attributes.get("sound_output") if state else None

    @property
    def options(self) -> list[str]:
        current = self.current_option
        if current and current not in SOUND_OUTPUTS:
            return [*SOUND_OUTPUTS, current]
        return list(SOUND_OUTPUTS)

    async def async_select_option(self, option: str) -> None:
        await self._controls.async_select_sound_output(option)


class AppSelect(ExtrasEntity, SelectEntity):
    """Launch a favourite app on the TV itself or on a Fire TV (via Fire2MQTT)."""

    _attr_translation_key = "app"
    _attr_icon = "mdi:apps"

    def __init__(self, hass: HomeAssistant, entry: ExtrasConfigEntry) -> None:
        super().__init__(hass, entry, "app")
        self._configured: list[str] = list(entry.options.get(CONF_APPS) or [])
        self._controls = entry.runtime_data.controls

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._controls.firetv:
            self.async_on_remove(
                async_track_state_change_event(self.hass, [self._controls.firetv], self._tv_changed)
            )

    @property
    def _tv_apps(self) -> list[str]:
        if not self._configured and not self._controls.firetv:
            return default_apps(list(self._controls.state_attribute(self._tv, "source_list") or []))
        return self._configured

    @property
    def options(self) -> list[str]:
        # Fire TV apps take priority when both players use the same label.
        choices = list(dict.fromkeys([*self._controls.firetv_apps, *self._tv_apps]))
        if self._controls.hbo_max_player is not None and not any(map(is_hbo_max, choices)):
            choices.append(HBO_MAX)
        return choices

    @property
    def available(self) -> bool:
        return self._controls.active_tv is not None and bool(self.options)

    @property
    def current_option(self) -> str | None:
        if player := self._controls.active_firetv:
            app_id = normalize_app(player.attributes.get("app_id"))
            names = {
                normalize_app(player.attributes.get("source")),
                normalize_app(player.attributes.get("app_name")),
            }
            apps = self._controls.firetv_apps
            for name, package in apps.items():
                if app_id == normalize_app(package):
                    return name
            for name in apps:
                if normalize_app(name) in names:
                    return name
            if is_hbo_max_player(player):
                return next((name for name in self.options if is_hbo_max(name)), HBO_MAX)
            return None

        tv_source = self._controls.state_attribute(self._tv, "source")
        choices = self.options
        if self._controls.hbo_max_player is not None:
            if tv_source in choices and is_hbo_max(tv_source):
                return tv_source
            return next((name for name in [*self._tv_apps, *choices] if is_hbo_max(name)), HBO_MAX)
        return tv_source if tv_source in choices else None

    async def async_select_option(self, option: str) -> None:
        if option in self._controls.firetv_apps:
            await self._controls.async_launch_firetv(option)
            return
        if is_hbo_max(option) and self._controls.active_firetv and self.current_option == option:
            return
        await self._controls.async_select_source(option)
