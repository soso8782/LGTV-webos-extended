"""LG webOS Extras: sleep timer, remote buttons, apps, screen and TiviMate info for LG webOS TVs."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import (
    CONF_FIRETV_ENTITY,
    CONF_TIVIMATE_REMINDER,
    CONF_TIVIMATE_REMINDER_MINUTES,
    CONF_TIVIMATE_LEGACY_WEBHOOK,
    CONF_TIVIMATE_WEBHOOK_ID,
    CONF_TV_ENTITY,
    CONF_WARNING,
    DEFAULT_REMINDER_MINUTES,
    DOMAIN,
)
from .controls import TvControls
from .reminder import TiviMateReminder
from .sleep_timer import SleepTimer
from .tivimate import LEGACY_WEBHOOK_ID, TiviMateBridge

PLATFORMS: list[Platform] = [
    Platform.BUTTON, Platform.NUMBER, Platform.SELECT, Platform.SENSOR, Platform.SWITCH,
]


@dataclass
class ExtrasData:
    timer: SleepTimer
    tivimate: TiviMateBridge
    controls: TvControls
    reminder: TiviMateReminder | None


type ExtrasConfigEntry = ConfigEntry[ExtrasData]


async def async_migrate_entry(hass: HomeAssistant, entry: ExtrasConfigEntry) -> bool:
    """Give existing installations a stable webhook without breaking the old bridge URL."""
    if entry.version != 1:
        return False

    if entry.minor_version < 2:
        data = {**entry.data, CONF_TIVIMATE_WEBHOOK_ID: webhook.async_generate_id()}
        entries = hass.config_entries.async_entries(DOMAIN)
        if not any(item.data.get(CONF_TIVIMATE_LEGACY_WEBHOOK) for item in entries):
            candidates = [
                item for item in entries if item.minor_version < 2 and not item.disabled_by
            ]
            # Prefer a configured Fire TV where an older setup had more than one entry.
            legacy_entry = min(
                candidates,
                key=lambda item: (
                    not item.options.get(CONF_FIRETV_ENTITY),
                    item.created_at,
                    item.entry_id,
                ),
                default=None,
            )
            if entry is legacy_entry:
                data[CONF_TIVIMATE_LEGACY_WEBHOOK] = True
        hass.config_entries.async_update_entry(entry, data=data, minor_version=2)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ExtrasConfigEntry) -> bool:
    """Set up LG webOS Extras from a config entry."""
    warning = entry.options.get(CONF_WARNING, entry.data.get(CONF_WARNING, True))
    timer = SleepTimer(hass, entry.data[CONF_TV_ENTITY], warning)
    timer.async_setup()
    tivimate = TiviMateBridge(hass, entry.title)
    tivimate.async_register(entry.data[CONF_TIVIMATE_WEBHOOK_ID])
    if entry.data.get(CONF_TIVIMATE_LEGACY_WEBHOOK):
        tivimate.async_register(LEGACY_WEBHOOK_ID)
    controls = TvControls(hass, entry)
    reminder = None
    if entry.options.get(CONF_TIVIMATE_REMINDER):
        reminder = TiviMateReminder(
            hass, tivimate, controls, entry.entry_id,
            entry.options.get(CONF_TIVIMATE_REMINDER_MINUTES, DEFAULT_REMINDER_MINUTES),
        )
        reminder.async_setup()
    entry.runtime_data = ExtrasData(timer, tivimate, controls, reminder)

    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        _async_shutdown(entry.runtime_data)
        raise

    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ExtrasConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        _async_shutdown(entry.runtime_data)
    return unloaded


def _async_shutdown(data: ExtrasData) -> None:
    if data.reminder is not None:
        data.reminder.async_shutdown()
    data.tivimate.async_unregister()
    data.timer.async_shutdown()


async def _async_reload(hass: HomeAssistant, entry: ExtrasConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
