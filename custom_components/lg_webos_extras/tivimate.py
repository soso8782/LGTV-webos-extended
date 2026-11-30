"""Receive the current TiviMate channel/programme from the TiviMate Channel Bridge app."""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import Any

from aiohttp import web

from homeassistant.components import webhook
from homeassistant.components.media_player.const import MediaPlayerState
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, State, callback
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# Retained for one migrated installation that used the upstream bridge default.
LEGACY_WEBHOOK_ID = "tivimate_channel"
TIVIMATE_PACKAGE = "ar.tvplayer.tv"
FIELDS = ("channel", "number", "program", "program_time", "next_program", "source", "texts")


def is_tivimate_active(state: State) -> bool:
    """Return whether the Fire TV is running TiviMate."""
    app = state.attributes.get("app_id") or state.attributes.get("source")
    return app in (TIVIMATE_PACKAGE, "TiviMate") and state.state not in (
        STATE_OFF, MediaPlayerState.STANDBY, STATE_UNAVAILABLE, STATE_UNKNOWN,
    )


class TiviMateBridge:
    """Holds the last report from the bridge and notifies sensors."""

    def __init__(self, hass: HomeAssistant, title: str) -> None:
        self.hass = hass
        self._title = f"TiviMate Channel Bridge ({title})"
        self.data: dict[str, Any] = {}
        self.updated = None
        self._registered_ids: set[str] = set()
        self._listeners: list[Callable[[], None]] = []

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(update)

        @callback
        def _remove() -> None:
            if update in self._listeners:
                self._listeners.remove(update)

        return _remove

    @callback
    def restore(self, data: dict[str, Any]) -> None:
        """Restore last known values after a restart (only if nothing newer arrived)."""
        if not self.data:
            self.data = {k: data.get(k) for k in FIELDS}

    @callback
    def update(self, payload: dict[str, Any]) -> None:
        if not payload.get("channel"):
            return
        new = {k: payload.get(k) for k in FIELDS}
        # A click in the channel list only carries the channel name: keep the programme
        # if it is still the same channel.
        if new.get("source") == "click" and self.data.get("channel") == new["channel"]:
            return
        self.data = new
        self.updated = dt_util.utcnow()
        _LOGGER.debug("TiviMate: %s", new)
        for update in list(self._listeners):
            update()

    @callback
    def async_register(self, webhook_id: str) -> None:
        """Register a local POST endpoint for this entry."""
        try:
            webhook.async_register(
                self.hass,
                DOMAIN,
                self._title,
                webhook_id,
                self._handle,
                local_only=True,
                allowed_methods=["POST"],
            )
        except ValueError:
            _LOGGER.warning("Could not register a TiviMate webhook for %s", self._title)
        else:
            self._registered_ids.add(webhook_id)

    @callback
    def async_unregister(self) -> None:
        for webhook_id in self._registered_ids:
            webhook.async_unregister(self.hass, webhook_id)
        self._registered_ids.clear()
        self._listeners.clear()

    async def _handle(self, hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
        try:
            payload = await request.json()
        except ValueError:
            return web.Response(status=400, text="invalid json")
        if not isinstance(payload, dict):
            return web.Response(status=400, text="expected object")
        self.update(payload)
        return web.Response(status=200, text="ok")
