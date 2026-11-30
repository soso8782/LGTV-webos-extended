"""Remind a viewer about the next programme reported by TiviMate."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from html import escape
import re

from homeassistant.components import persistent_notification
from homeassistant.const import STATE_ON
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_utc_time, async_track_state_change_event
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .controls import TvControls
from .tivimate import TiviMateBridge, is_tivimate_active

_CLOCK = r"(?:[01]?\d|2[0-3])[:.][0-5]\d"
_PROGRAM_TIME = re.compile(rf"({_CLOCK})\s*[-–—−]\s*({_CLOCK})")


def current_program_end(value: str, observed: datetime) -> datetime | None:
    """Resolve the end of the on-screen interval using its local observation date."""
    match = _PROGRAM_TIME.fullmatch(value.strip())
    if not match:
        return None

    times = (part.replace(".", ":").zfill(5) for part in match.groups())
    start, end = (time.fromisoformat(part) for part in times)
    if start == end:
        return None

    observed_utc = dt_util.as_utc(observed)
    for day in (observed.date(), observed.date() - timedelta(days=1)):
        start_at = dt_util.as_utc(datetime.combine(day, start, observed.tzinfo))
        end_day = day + timedelta(days=int(end < start))
        end_at = dt_util.as_utc(datetime.combine(end_day, end, observed.tzinfo))
        if start_at <= observed_utc < end_at:
            return end_at
    return None


@dataclass(frozen=True, slots=True)
class UpcomingProgram:
    channel: str
    title: str
    starts: datetime


class TiviMateReminder:
    """Schedule one notification for a reported programme on the current channel."""

    def __init__(
        self,
        hass: HomeAssistant,
        bridge: TiviMateBridge,
        controls: TvControls,
        entry_id: str,
        lead_minutes: int,
    ) -> None:
        self._hass = hass
        self._bridge = bridge
        self._controls = controls
        self._notification_id = f"{DOMAIN}_tivimate_{entry_id}"
        self._lead = timedelta(minutes=lead_minutes)
        self._cleanup: list[CALLBACK_TYPE] = []
        self._unsub_alarm: CALLBACK_TYPE | None = None
        self._pending: UpcomingProgram | None = None
        self._notified: set[UpcomingProgram] = set()

    @callback
    def async_setup(self) -> None:
        entities = [self._controls.tv]
        if self._controls.firetv:
            entities.append(self._controls.firetv)
        self._cleanup = [
            self._bridge.async_add_listener(self._async_update),
            async_track_state_change_event(self._hass, entities, self._on_player_state),
        ]

    @callback
    def async_shutdown(self) -> None:
        self._cancel_alarm()
        for remove in self._cleanup:
            remove()
        self._cleanup.clear()

    @callback
    def _on_player_state(self, _event) -> None:
        self._async_update()

    def _is_watching(self) -> bool:
        tv = self._hass.states.get(self._controls.tv)
        if tv is None or tv.state != STATE_ON:
            return False
        if self._controls.firetv_input and tv.attributes.get("source") != self._controls.firetv_input:
            return False
        if not self._controls.firetv:
            return True
        firetv = self._hass.states.get(self._controls.firetv)
        return firetv is not None and is_tivimate_active(firetv)

    def _upcoming_program(self) -> UpcomingProgram | None:
        if self._bridge.updated is None or not self._is_watching():
            return None

        data = self._bridge.data
        channel, title, time_range = (
            data.get(field) for field in ("channel", "next_program", "program_time")
        )
        if not all(isinstance(value, str) and value.strip() for value in (channel, title, time_range)):
            return None
        zone = dt_util.get_time_zone(self._hass.config.time_zone)
        observed = self._bridge.updated.astimezone(zone)
        start = current_program_end(time_range, observed)
        return UpcomingProgram(channel.strip(), title.strip(), start) if start else None

    @callback
    def _cancel_alarm(self) -> None:
        if self._unsub_alarm is not None:
            self._unsub_alarm()
            self._unsub_alarm = None
        self._pending = None

    @callback
    def _async_update(self) -> None:
        program = self._upcoming_program()
        if program == self._pending:
            return
        self._cancel_alarm()

        now = dt_util.utcnow()
        self._notified = {previous for previous in self._notified if previous.starts > now}
        if program is None or program.starts <= now or program in self._notified:
            return

        notify_at = program.starts - self._lead
        if notify_at <= now:
            self._notify(program)
            return

        @callback
        def fire(_when: datetime) -> None:
            if self._pending != program:
                return
            self._pending = None
            self._unsub_alarm = None
            if dt_util.utcnow() < program.starts and self._is_watching():
                self._notify(program)

        self._pending = program
        self._unsub_alarm = async_track_point_in_utc_time(self._hass, fire, notify_at)

    @callback
    def _notify(self, program: UpcomingProgram) -> None:
        self._notified.add(program)
        zone = dt_util.get_time_zone(self._hass.config.time_zone)
        local_time = program.starts.astimezone(zone).strftime("%H:%M")
        persistent_notification.async_create(
            self._hass,
            f"**{escape(program.channel)}** · {local_time}\n\n{escape(program.title)}",
            title="TiviMate",
            notification_id=self._notification_id,
        )
