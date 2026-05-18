"""Runtime helpers to apply config changes without full integration reload."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_interval

from .const import CONF_INTERVAL_SEC, DOMAIN, MIN_INTERVAL_SEC
from .coordinator import NarodmonFetchCoordinator

_LOGGER = logging.getLogger(__name__)
_MAX_INTERVAL_SEC = 3600
_PUSH_UNSUB_KEY = "push_unsub"


def _effective_interval_sec(entry: ConfigEntry) -> int:
    raw = entry.data.get(CONF_INTERVAL_SEC, 300)
    try:
        raw_sec = int(raw)
    except (TypeError, ValueError):
        raw_sec = 300
    return max(MIN_INTERVAL_SEC, min(_MAX_INTERVAL_SEC, raw_sec))


def _runtime_bucket(hass: HomeAssistant) -> dict:
    bucket = hass.data.setdefault(DOMAIN, {})
    if not isinstance(bucket, dict):
        bucket = {}
        hass.data[DOMAIN] = bucket
    return bucket


def register_push_schedule(hass: HomeAssistant, entry: ConfigEntry, push_callback) -> None:
    """Store periodic push job so it can be rescheduled after option edits."""
    bucket = _runtime_bucket(hass)
    old_unsub = bucket.pop(f"{entry.entry_id}_{_PUSH_UNSUB_KEY}", None)
    if callable(old_unsub):
        old_unsub()

    sec = _effective_interval_sec(entry)
    unsub = async_track_time_interval(
        hass, push_callback, timedelta(seconds=sec)
    )
    bucket[f"{entry.entry_id}_{_PUSH_UNSUB_KEY}"] = unsub
    entry.async_on_unload(unsub)


async def async_reschedule_push(hass: HomeAssistant, entry: ConfigEntry, push_callback) -> None:
    """Apply a new upload interval without reloading the config entry."""
    register_push_schedule(hass, entry, push_callback)
    _LOGGER.debug("Narodmon: интервал отправки обновлён до %s с", _effective_interval_sec(entry))


async def async_apply_options_change(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Refresh coordinator polling after API/subscription option edits."""
    bucket = _runtime_bucket(hass)
    coordinator = bucket.get(entry.entry_id)
    if not isinstance(coordinator, NarodmonFetchCoordinator):
        return
    coordinator.update_interval_from_entry()
    try:
        await coordinator.async_request_refresh()
    except Exception:
        _LOGGER.debug("Narodmon: опрос API пропущен", exc_info=True)


def cleanup_runtime(hass: HomeAssistant, entry: ConfigEntry) -> None:
    bucket = _runtime_bucket(hass)
    bucket.pop(entry.entry_id, None)
    unsub = bucket.pop(f"{entry.entry_id}_{_PUSH_UNSUB_KEY}", None)
    if callable(unsub):
        unsub()
