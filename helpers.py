"""Shared helpers for config/options flow and entities."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity import DeviceInfo

from .const import (
    CONF_API_KEY,
    CONF_ENTITY_ID,
    CONF_MAC,
    CONF_MAPPINGS,
    CONF_METRIC_ID,
    CONF_NARODMON_SENSOR_ID,
    CONF_SENSOR_NAME,
    CONF_SUBSCRIPTION_NAME,
    CONF_SUBSCRIPTIONS,
    DOMAIN,
)


def entry_options(entry: ConfigEntry) -> dict:
    raw = entry.options
    if not isinstance(raw, Mapping):
        return {}
    return dict(raw)


def normalize_options(opts: Mapping[str, Any] | None) -> dict:
    if not isinstance(opts, Mapping):
        return {CONF_MAPPINGS: [], CONF_SUBSCRIPTIONS: []}
    merged = dict(opts)
    if not isinstance(merged.get(CONF_MAPPINGS), list):
        merged[CONF_MAPPINGS] = []
    if not isinstance(merged.get(CONF_SUBSCRIPTIONS), list):
        merged[CONF_SUBSCRIPTIONS] = []
    return merged


def get_mappings(opts: Mapping[str, Any]) -> list[dict]:
    raw = opts.get(CONF_MAPPINGS, [])
    return list(raw) if isinstance(raw, list) else []


def get_subscriptions(opts: Mapping[str, Any]) -> list[dict]:
    raw = opts.get(CONF_SUBSCRIPTIONS, [])
    return list(raw) if isinstance(raw, list) else []


def format_mappings_list(mappings: list[dict]) -> str:
    if not mappings:
        return "— пока нет"
    lines: list[str] = []
    for i, m in enumerate(mappings, 1):
        entity = m.get(CONF_ENTITY_ID, "?")
        metric = m.get(CONF_METRIC_ID, "?")
        name = (m.get(CONF_SENSOR_NAME) or "").strip()
        suffix = f" ({name})" if name else ""
        lines.append(f"{i}. {entity} -> {metric}{suffix}")
    return "\n".join(lines)


def format_subscriptions_list(subs: list[dict]) -> str:
    if not subs:
        return "— пока нет"
    lines: list[str] = []
    for i, s in enumerate(subs, 1):
        sid = s.get(CONF_NARODMON_SENSOR_ID, "?")
        name = (s.get(CONF_SUBSCRIPTION_NAME) or "").strip()
        label = f"ID {sid}" + (f" — {name}" if name else "")
        lines.append(f"{i}. {label}")
    return "\n".join(lines)


def menu_description_placeholders(opts: Mapping[str, Any]) -> dict[str, str]:
    mappings = get_mappings(opts)
    subs = get_subscriptions(opts)
    api_set = bool((opts.get(CONF_API_KEY) or "").strip())
    return {
        "mappings_list": format_mappings_list(mappings),
        "subscriptions_list": format_subscriptions_list(subs),
        "api_status": "указан" if api_set else "не указан",
        "mappings_count": str(len(mappings)),
        "subscriptions_count": str(len(subs)),
    }


def build_device_info(entry: ConfigEntry) -> DeviceInfo:
    mac = str(entry.data.get(CONF_MAC, ""))
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="Narodmon",
        model=mac or "narodmon.ru",
        configuration_url="https://narodmon.ru",
    )


def mappings_for_attributes(opts: Mapping[str, Any]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for m in get_mappings(opts):
        items.append(
            {
                "entity_id": str(m.get(CONF_ENTITY_ID, "")),
                "metric_id": str(m.get(CONF_METRIC_ID, "")),
                "name": str(m.get(CONF_SENSOR_NAME, "") or ""),
            }
        )
    return items


def subscriptions_for_attributes(opts: Mapping[str, Any]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for s in get_subscriptions(opts):
        items.append(
            {
                "narodmon_sensor_id": str(s.get(CONF_NARODMON_SENSOR_ID, "")),
                "name": str(s.get(CONF_SUBSCRIPTION_NAME, "") or ""),
            }
        )
    return items
