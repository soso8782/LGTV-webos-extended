"""Sensors for the sleep timer, TiviMate, and HBO Max."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.media_player.const import MediaPlayerState
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from . import ExtrasConfigEntry
from .apps import HBO_MAX, normalize_app
from .const import CONF_FIRETV_ENTITY
from .entity import ExtrasEntity
from .sleep_timer import SleepTimer
from .tivimate import FIELDS, TiviMateBridge, is_tivimate_active

ATTR_PRESET = "preset"


async def async_setup_entry(
    hass: HomeAssistant, entry: ExtrasConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    data = entry.runtime_data
    firetv = entry.options.get(CONF_FIRETV_ENTITY) or None
    async_add_entities(
        [
            SleepTimerEndSensor(hass, entry, data.timer),
            HBOPlaybackSensor(hass, entry),
            TiviMateChannelSensor(hass, entry, data.tivimate, firetv),
            TiviMateProgramSensor(hass, entry, data.tivimate, firetv),
        ]
    )


class SleepTimerEndSensor(ExtrasEntity, RestoreEntity, SensorEntity):
    """Timestamp at which the TV will be turned off (empty if no timer)."""

    _attr_translation_key = "sleep_timer_end"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:timer-sand"

    def __init__(self, hass: HomeAssistant, entry: ExtrasConfigEntry, timer: SleepTimer) -> None:
        super().__init__(hass, entry, "sleep_timer_end")
        self._timer = timer

    @property
    def native_value(self) -> datetime | None:
        return self._timer.end

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        return {ATTR_PRESET: self._timer.preset}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._timer.async_add_listener(self.async_write_ha_state))

        if self._timer.active:
            return
        last = await self.async_get_last_state()
        if last is None:
            return
        end = dt_util.parse_datetime(last.state)
        if end is not None:
            self._timer.restore(dt_util.as_utc(end), last.attributes.get(ATTR_PRESET))


_PLAYBACK_ATTRS = (
    "media_series_title", "media_artist", "media_duration", "media_position",
    "media_position_updated_at",
)


class HBOPlaybackSensor(ExtrasEntity, SensorEntity):
    """Expose the HBO Max title and playback details provided by the active player."""

    _attr_translation_key = "hbo_max_playback"
    _attr_icon = "mdi:movie-play-outline"
    _unrecorded_attributes = frozenset({"media_position", "media_position_updated_at"})

    def __init__(self, hass: HomeAssistant, entry: ExtrasConfigEntry) -> None:
        super().__init__(hass, entry, "hbo_max_playback")
        self._controls = entry.runtime_data.controls

    @property
    def available(self) -> bool:
        return self._controls.hbo_max_player is not None

    @staticmethod
    def _media_title(player: State) -> str | None:
        if player.state not in (MediaPlayerState.PLAYING, MediaPlayerState.PAUSED):
            return None
        title = player.attributes.get("media_title")
        normalized = normalize_app(title)
        if normalized and normalized != "unknown" and not normalized.endswith(" — no title info"):
            return title.strip()[:255]
        return None

    @property
    def native_value(self) -> str | None:
        if (player := self._controls.hbo_max_player) is None:
            return None
        return self._media_title(player) or HBO_MAX

    @property
    def extra_state_attributes(self) -> dict | None:
        if (player := self._controls.hbo_max_player) is None:
            return None
        attributes = {"player": player.entity_id, "playback_state": player.state}
        if player.state in (MediaPlayerState.PLAYING, MediaPlayerState.PAUSED):
            attributes.update({
                key: value
                for key in _PLAYBACK_ATTRS
                if (value := player.attributes.get(key)) is not None
            })
        return attributes

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._controls.firetv:
            self.async_on_remove(
                async_track_state_change_event(self.hass, [self._controls.firetv], self._tv_changed)
            )


class _TiviMateSensor(ExtrasEntity, RestoreEntity, SensorEntity):
    """Base for values reported by the TiviMate Channel Bridge app on the Fire TV."""

    _field = "channel"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ExtrasConfigEntry,
        bridge: TiviMateBridge,
        firetv: str | None,
        key: str,
    ) -> None:
        super().__init__(hass, entry, key)
        self._bridge = bridge
        self._firetv = firetv
        # Only useful for people with TiviMate: enabled by default once a Fire TV is set.
        self._attr_entity_registry_enabled_default = firetv is not None

    @property
    def available(self) -> bool:
        return True

    @property
    def tivimate_active(self) -> bool:
        """True if the Fire TV currently runs TiviMate (or we cannot tell)."""
        if not self._firetv:
            return True
        state = self.hass.states.get(self._firetv)
        return state is None or is_tivimate_active(state)

    @property
    def native_value(self) -> str | None:
        if not self.tivimate_active:
            return None
        value = self._bridge.data.get(self._field)
        return str(value)[:255] if value else None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._bridge.async_add_listener(self.async_write_ha_state))
        if self._firetv:
            self.async_on_remove(
                async_track_state_change_event(self.hass, [self._firetv], self._tv_changed)
            )
        last = await self.async_get_last_state()
        if last is not None and last.state not in ("unknown", "unavailable"):
            restored = {k: last.attributes.get(k) for k in FIELDS}
            restored[self._field] = last.state
            self._bridge.restore(restored)


class TiviMateChannelSensor(_TiviMateSensor):
    _attr_translation_key = "tivimate_channel"
    _attr_icon = "mdi:television-classic"
    _field = "channel"

    def __init__(self, hass, entry, bridge, firetv) -> None:
        super().__init__(hass, entry, bridge, firetv, "tivimate_channel")

    @property
    def extra_state_attributes(self) -> dict:
        d = self._bridge.data
        return {"number": d.get("number"), "program": d.get("program"), "source": d.get("source")}


class TiviMateProgramSensor(_TiviMateSensor):
    _attr_translation_key = "tivimate_program"
    _attr_icon = "mdi:television-guide"
    _field = "program"

    def __init__(self, hass, entry, bridge, firetv) -> None:
        super().__init__(hass, entry, bridge, firetv, "tivimate_program")

    @property
    def extra_state_attributes(self) -> dict:
        d = self._bridge.data
        return {
            "channel": d.get("channel"),
            "program_time": d.get("program_time"),
            "next_program": d.get("next_program"),
            "texts": d.get("texts"),
        }
