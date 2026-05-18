"""Narodmon sensors: status overview, remote fetch, publish summary."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CONF_API_KEY,
    CONF_MAC,
    CONF_NARODMON_SENSOR_ID,
    CONF_SUBSCRIPTION_NAME,
    DOMAIN,
)
from .coordinator import NarodmonFetchCoordinator
from .helpers import (
    build_device_info,
    entry_options,
    format_mappings_list,
    format_subscriptions_list,
    get_mappings,
    get_subscriptions,
    mappings_for_attributes,
    subscriptions_for_attributes,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create status, remote fetch, and configuration overview entities."""
    coordinator: NarodmonFetchCoordinator = hass.data[DOMAIN][entry.entry_id]
    device_info = build_device_info(entry)

    entities: list[SensorEntity] = [
        NarodmonPublishStatusSensor(hass, entry, device_info),
        NarodmonFetchStatusSensor(hass, entry, device_info),
    ]

    subs = get_subscriptions(entry_options(entry))
    for sub in subs:
        if not isinstance(sub, dict):
            continue
        sid = sub.get(CONF_NARODMON_SENSOR_ID)
        if sid is None:
            continue
        try:
            sensor_id = int(sid)
        except (TypeError, ValueError):
            continue
        entities.append(NarodmonRemoteSensor(coordinator, entry, sensor_id, sub, device_info))

    async_add_entities(entities)


class _NarodmonConfigEntity(SensorEntity):
    """Base entity that refreshes when config entry options change."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device_info: DeviceInfo,
    ) -> None:
        self.hass = hass
        self._entry_id = entry.entry_id
        self._attr_device_info = device_info

    def _fresh_entry(self) -> ConfigEntry | None:
        return self.hass.config_entries.async_get_entry(self._entry_id)

    def _opts(self) -> dict:
        entry = self._fresh_entry()
        if entry is None:
            return {}
        return entry_options(entry)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        entry = self._fresh_entry()
        if entry is None:
            return

        @callback
        def _options_updated(hass: HomeAssistant, updated: ConfigEntry) -> None:
            if updated.entry_id == self._entry_id:
                self.async_write_ha_state()

        self.async_on_remove(entry.add_update_listener(_options_updated))


class NarodmonPublishStatusSensor(_NarodmonConfigEntity):
    """How many HA entities are published to narodmon."""

    _attr_icon = "mdi:upload"
    _attr_name = "Публикация на narodmon"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device_info: DeviceInfo,
    ) -> None:
        super().__init__(hass, entry, device_info)
        self._attr_unique_id = f"{entry.entry_id}_publish_status"

    @property
    def native_value(self) -> int:
        return len(get_mappings(self._opts()))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        opts = self._opts()
        entry = self._fresh_entry()
        mappings = get_mappings(opts)
        return {
            "mac": entry.data.get(CONF_MAC) if entry else None,
            "count": len(mappings),
            "mappings": mappings_for_attributes(opts),
            "summary": format_mappings_list(mappings),
            "hint": "Настройки → Устройства и службы → Интеграции → Narodmon → Настроить",
        }


class NarodmonFetchStatusSensor(_NarodmonConfigEntity):
    """Configured narodmon.ru sensors to fetch via API."""

    _attr_icon = "mdi:download"
    _attr_name = "Получение с narodmon"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device_info: DeviceInfo,
    ) -> None:
        super().__init__(hass, entry, device_info)
        self._attr_unique_id = f"{entry.entry_id}_fetch_status"

    @property
    def native_value(self) -> str:
        opts = self._opts()
        api_ok = bool((opts.get(CONF_API_KEY) or "").strip())
        count = len(get_subscriptions(opts))
        if not api_ok and count == 0:
            return "не настроено"
        if not api_ok:
            return "нет API-ключа"
        if count == 0:
            return "нет датчиков"
        return str(count)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        opts = self._opts()
        subs = get_subscriptions(opts)
        api_ok = bool((opts.get(CONF_API_KEY) or "").strip())
        return {
            "api_key_set": api_ok,
            "count": len(subs),
            "subscriptions": subscriptions_for_attributes(opts),
            "summary": format_subscriptions_list(subs),
            "hint": "Настройки → Устройства и службы → Интеграции → Narodmon → Настроить",
        }


class NarodmonRemoteSensor(CoordinatorEntity[NarodmonFetchCoordinator], SensorEntity):
    """A narodmon.ru sensor reading fetched via REST API."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: NarodmonFetchCoordinator,
        entry: ConfigEntry,
        sensor_id: int,
        sub: dict[str, Any],
        device_info: DeviceInfo,
    ) -> None:
        super().__init__(coordinator)
        self._sensor_id = sensor_id
        custom = (sub.get(CONF_SUBSCRIPTION_NAME) or "").strip()
        self._attr_name = custom or f"Датчик {sensor_id}"
        self._attr_unique_id = f"{entry.entry_id}_nm_{sensor_id}"
        self._attr_device_info = device_info
        self._attr_icon = "mdi:gauge"

    @property
    def native_value(self) -> float | None:
        item = self.coordinator.data.get(self._sensor_id)
        if not item:
            return None
        value = item.get("value")
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        item = self.coordinator.data.get(self._sensor_id) or {}
        attrs: dict[str, Any] = {"narodmon_sensor_id": self._sensor_id}
        if (sensor_type := item.get("type")) is not None:
            attrs["narodmon_type"] = sensor_type
        if (trend := item.get("trend")) is not None:
            attrs["trend"] = trend
        ts = item.get("time")
        if ts is not None:
            try:
                attrs["last_updated"] = datetime.fromtimestamp(int(ts)).isoformat()
            except (TypeError, ValueError, OSError):
                pass
        return attrs
