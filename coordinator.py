"""Data update coordinator for narodmon REST API polling."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    CONF_API_KEY,
    CONF_APP_UUID,
    CONF_FETCH_INTERVAL_SEC,
    CONF_NARODMON_SENSOR_ID,
    CONF_SUBSCRIPTIONS,
    DEFAULT_FETCH_INTERVAL_SEC,
    DOMAIN,
    MIN_FETCH_INTERVAL_SEC,
)
from .narodmon_api import fetch_sensors_values

_LOGGER = logging.getLogger(__name__)
_MAX_FETCH_INTERVAL_SEC = 3600


def _entry_options(entry: ConfigEntry) -> dict:
    raw = entry.options
    if not isinstance(raw, Mapping):
        return {}
    return dict(raw)


def _subscription_sensor_ids(entry: ConfigEntry) -> list[int]:
    subs = _entry_options(entry).get(CONF_SUBSCRIPTIONS, [])
    if not isinstance(subs, list):
        return []
    ids: list[int] = []
    for sub in subs:
        if not isinstance(sub, dict):
            continue
        sid = sub.get(CONF_NARODMON_SENSOR_ID)
        if sid is None:
            continue
        try:
            ids.append(int(sid))
        except (TypeError, ValueError):
            continue
    return ids


def _fetch_interval_sec(entry: ConfigEntry) -> int:
    raw = _entry_options(entry).get(CONF_FETCH_INTERVAL_SEC, DEFAULT_FETCH_INTERVAL_SEC)
    try:
        sec = int(raw)
    except (TypeError, ValueError):
        sec = DEFAULT_FETCH_INTERVAL_SEC
    return max(MIN_FETCH_INTERVAL_SEC, min(_MAX_FETCH_INTERVAL_SEC, sec))


class NarodmonFetchCoordinator(DataUpdateCoordinator[dict[int, dict[str, Any]]]):
    """Poll narodmon sensorsValues for configured sensor IDs."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._entry = entry
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=_fetch_interval_sec(entry)),
        )

    def _fresh_entry(self) -> ConfigEntry:
        ent = self.hass.config_entries.async_get_entry(self._entry.entry_id)
        return ent or self._entry

    async def _async_update_data(self) -> dict[int, dict[str, Any]]:
        entry = self._fresh_entry()
        opts = _entry_options(entry)
        api_key = (opts.get(CONF_API_KEY) or "").strip()
        app_uuid = (entry.data.get(CONF_APP_UUID) or "").strip()
        sensor_ids = _subscription_sensor_ids(entry)

        if not api_key or not sensor_ids:
            return {}

        session = async_get_clientsession(self.hass)
        ok, result = await fetch_sensors_values(
            session,
            api_key=api_key,
            app_uuid=app_uuid,
            sensor_ids=sensor_ids,
        )
        if not ok:
            raise RuntimeError(str(result))

        return result

    def update_interval_from_entry(self) -> None:
        """Apply fetch interval after options change."""
        self.update_interval = timedelta(seconds=_fetch_interval_sec(self._fresh_entry()))
