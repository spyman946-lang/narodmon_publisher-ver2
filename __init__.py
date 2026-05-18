"""Publish Home Assistant states to narodmon.ru and fetch public sensor data."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Mapping
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import ServiceCall
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_ALT,
    CONF_API_KEY,
    CONF_APP_UUID,
    CONF_DEVICE_NAME,
    CONF_ENTITY_ID,
    CONF_INTERVAL_SEC,
    CONF_LAT,
    CONF_LON,
    CONF_MAC,
    CONF_MAPPINGS,
    CONF_METRIC_ID,
    CONF_OWNER,
    CONF_SENSOR_NAME,
    CONF_SUBSCRIPTIONS,
    DEFAULT_INTERVAL_SEC,
    DOMAIN,
    MIN_INTERVAL_SEC,
    SERVICE_PUSH,
)
from .coordinator import NarodmonFetchCoordinator
from .helpers import entry_options, normalize_options
from .narodmon_api import build_payload, push_json
from .runtime import (
    async_apply_options_change,
    async_reschedule_push,
    cleanup_runtime,
    register_push_schedule,
)

_MAX_INTERVAL_SEC = 3600

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR]

SERVICE_PUSH_SCHEMA = vol.Schema(
    {vol.Optional("config_entry_id"): str},
)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register domain services (config from configuration.yaml is ignored)."""

    async def handle_push(call: ServiceCall) -> None:
        target_id = call.data.get("config_entry_id")
        entries = hass.config_entries.async_entries(DOMAIN)
        if target_id:
            entry = hass.config_entries.async_get_entry(target_id)
            if entry is None or entry.domain != DOMAIN:
                _LOGGER.error("Narodmon: запись %s не найдена", target_id)
                return
            await async_push(hass, entry)
            return
        for entry in entries:
            if entry.state is ConfigEntryState.LOADED:
                await async_push(hass, entry)

    hass.services.async_register(
        DOMAIN,
        SERVICE_PUSH,
        handle_push,
        schema=SERVICE_PUSH_SCHEMA,
    )
    _LOGGER.info("Интеграция Narodmon (%s) загружена", DOMAIN)
    return True


async def async_unload(hass: HomeAssistant) -> bool:
    hass.services.async_remove(DOMAIN, SERVICE_PUSH)
    return True


def _app_uuid_for_entry(entry: ConfigEntry) -> str:
    stored = entry.data.get(CONF_APP_UUID)
    if isinstance(stored, str) and stored.strip():
        return stored.strip().lower()
    return hashlib.md5(f"ha-narodmon-{entry.entry_id}".encode()).hexdigest()


def _state_to_float(state) -> float | None:
    if state is None:
        return None
    value = state.state
    if value in (STATE_UNKNOWN, STATE_UNAVAILABLE, None):
        return None
    if value in (STATE_ON, "on"):
        return 1.0
    if value in (STATE_OFF, "off"):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _effective_interval_sec(entry: ConfigEntry) -> int:
    """Clamp interval to UI-allowed range; tolerate bad storage values."""
    raw = entry.data.get(CONF_INTERVAL_SEC, DEFAULT_INTERVAL_SEC)
    try:
        raw_sec = int(raw)
    except (TypeError, ValueError):
        _LOGGER.warning(
            "Narodmon: некорректный interval_sec %r, используется %s с",
            raw,
            DEFAULT_INTERVAL_SEC,
        )
        raw_sec = DEFAULT_INTERVAL_SEC
    sec = max(MIN_INTERVAL_SEC, min(_MAX_INTERVAL_SEC, raw_sec))
    if sec != raw_sec:
        _LOGGER.warning(
            "Narodmon: interval_sec %s вне диапазона [%s, %s], применено %s с",
            raw_sec,
            MIN_INTERVAL_SEC,
            _MAX_INTERVAL_SEC,
            sec,
        )
    return sec


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Register periodic push job and optional fetch coordinator."""

    data = dict(entry.data)
    if CONF_APP_UUID not in data:
        data[CONF_APP_UUID] = _app_uuid_for_entry(entry)
        hass.config_entries.async_update_entry(entry, data=data)

    opts = normalize_options(entry.options)
    if dict(entry.options or {}) != opts:
        hass.config_entries.async_update_entry(entry, options=opts)

    mac = str(entry.data.get(CONF_MAC, ""))
    device_registry = dr.async_get(hass)
    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="Narodmon",
        model=mac or "narodmon.ru",
        configuration_url="https://narodmon.ru",
    )

    hass.data.setdefault(DOMAIN, {})
    coordinator = NarodmonFetchCoordinator(hass, entry)
    hass.data[DOMAIN][entry.entry_id] = coordinator

    opts = entry_options(entry)
    subs = opts.get(CONF_SUBSCRIPTIONS, [])
    api_key = (opts.get(CONF_API_KEY) or "").strip()
    if api_key and isinstance(subs, list) and subs:
        try:
            await coordinator.async_config_entry_first_refresh()
        except Exception:
            _LOGGER.warning("Narodmon: первый опрос API не удался", exc_info=True)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    sec = _effective_interval_sec(entry)
    _LOGGER.info("Narodmon: интервал отправки %s с", sec)

    async def _push_now(_now=None) -> None:
        ent = hass.config_entries.async_get_entry(entry.entry_id)
        if ent is not None:
            await async_push(hass, ent)

    register_push_schedule(hass, entry, _push_now)

    try:
        await _push_now()
    except Exception:
        _LOGGER.exception(
            "Narodmon: ошибка при первой отправке после загрузки — интеграция всё равно активна"
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload platforms and remove coordinator."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        cleanup_runtime(hass, entry)
    return unload_ok


async def async_push(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Collect mapped entities and POST one JSON packet."""
    opts = entry.options
    if not isinstance(opts, Mapping):
        opts = {}
    mappings = opts.get(CONF_MAPPINGS, [])
    if not isinstance(mappings, list):
        _LOGGER.warning(
            "Narodmon: options[%r] не список (%r), отправка пропущена",
            CONF_MAPPINGS,
            type(mappings).__name__,
        )
        return
    if not mappings:
        return

    sensors_payload: list[dict] = []
    for m in mappings:
        entity_id = m.get(CONF_ENTITY_ID)
        metric_id = (m.get(CONF_METRIC_ID) or "").strip()
        if not entity_id or not metric_id:
            continue
        st = hass.states.get(entity_id)
        num = _state_to_float(st)
        if num is None:
            continue
        item: dict = {"id": metric_id, "value": num}
        name = (m.get(CONF_SENSOR_NAME) or "").strip()
        if name:
            item["name"] = name
        elif st and st.attributes.get("friendly_name"):
            item["name"] = st.attributes["friendly_name"]
        unit = st.attributes.get("unit_of_measurement") if st else None
        if unit:
            item["unit"] = str(unit)
        sensors_payload.append(item)

    if not sensors_payload:
        _LOGGER.debug("Narodmon: нет числовых состояний для отправки")
        return

    mac = entry.data.get(CONF_MAC)
    if not mac:
        _LOGGER.error("Narodmon: в конфигурации нет MAC, отправка пропущена")
        return

    payload = build_payload(
        mac=mac,
        device_name=(entry.data.get(CONF_DEVICE_NAME) or None) or None,
        owner=(entry.data.get(CONF_OWNER) or None) or None,
        lat=entry.data.get(CONF_LAT),
        lon=entry.data.get(CONF_LON),
        alt=entry.data.get(CONF_ALT),
        sensors=sensors_payload,
    )

    session = async_get_clientsession(hass)
    ok, msg = await push_json(session, payload)
    if ok:
        _LOGGER.debug("Narodmon push OK: %s", msg)
    else:
        _LOGGER.warning("Narodmon push failed: %s", msg)


# Re-export for config_flow
__all__ = [
    "async_apply_options_change",
    "async_push",
    "async_reschedule_push",
]
