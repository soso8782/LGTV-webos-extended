"""Identify streaming apps across LG webOS and Fire TV."""

from __future__ import annotations

from homeassistant.core import State

HBO_MAX = "HBO Max"
_HBO_MAX_NAMES = {"hbo max", "hbomax", "max", "max (hbo)", "max (hbo max)"}
HBO_MAX_APP_IDS = {"com.hbo.hbomax", "com.hbo.hbonow", "com.wbd.stream"}


def normalize_app(value: str | None) -> str:
    """Compare player labels without case or whitespace differences."""
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""


def is_hbo_max(value: str | None) -> bool:
    """Recognize the service's known names and package IDs."""
    name = normalize_app(value)
    return name in _HBO_MAX_NAMES or name in HBO_MAX_APP_IDS


def is_hbo_max_player(state: State) -> bool:
    """Recognize HBO Max from the foreground app attributes."""
    return any(is_hbo_max(state.attributes.get(key)) for key in ("app_id", "app_name", "source"))
