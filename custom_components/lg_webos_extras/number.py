"""Custom sleep timer duration."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ExtrasConfigEntry
from .const import DOMAIN, MAX_CUSTOM_SLEEP_MINUTES
from .entity import ExtrasEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ExtrasConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([CustomSleepTimer(hass, entry)])


class CustomSleepTimer(ExtrasEntity, RestoreNumber):
    """Start a timer with a duration entered in minutes."""

    _attr_translation_key = "custom_sleep_timer"
    _attr_icon = "mdi:timer-edit-outline"
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 1
    _attr_native_max_value = MAX_CUSTOM_SLEEP_MINUTES
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(self, hass: HomeAssistant, entry: ExtrasConfigEntry) -> None:
        super().__init__(hass, entry, "custom_sleep_timer")
        self._timer = entry.runtime_data.timer

    @property
    def available(self) -> bool:
        return self.tv_on

    @property
    def native_value(self) -> int:
        return self._timer.custom_minutes

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if (
            last is not None
            and last.native_value is not None
            and 1 <= last.native_value <= MAX_CUSTOM_SLEEP_MINUTES
        ):
            self._timer.custom_minutes = int(last.native_value)

    async def async_set_native_value(self, value: float) -> None:
        if not float(value).is_integer() or not 1 <= value <= MAX_CUSTOM_SLEEP_MINUTES:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="invalid_sleep_minutes",
            )
        self._timer.start_custom(int(value))
        self.async_write_ha_state()
