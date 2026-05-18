"""Config flow: UI setup in Home Assistant Settings."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Mapping

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import (
    SOURCE_IGNORE,
    SOURCE_USER,
    ConfigEntryState,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_ALT,
    CONF_API_KEY,
    CONF_DEVICE_NAME,
    CONF_ENTITY_ID,
    CONF_FETCH_INTERVAL_SEC,
    CONF_INTERVAL_SEC,
    CONF_LAT,
    CONF_LON,
    CONF_MAC,
    CONF_MAPPINGS,
    CONF_METRIC_ID,
    CONF_NARODMON_SENSOR_ID,
    CONF_OWNER,
    CONF_SENSOR_NAME,
    CONF_SUBSCRIPTION_NAME,
    CONF_SUBSCRIPTIONS,
    DEFAULT_FETCH_INTERVAL_SEC,
    DEFAULT_INTERVAL_SEC,
    DOMAIN,
    MIN_FETCH_INTERVAL_SEC,
    MIN_INTERVAL_SEC,
)
from .helpers import (
    entry_options,
    get_mappings,
    get_subscriptions,
    menu_description_placeholders,
    normalize_options,
)

_LOGGER = logging.getLogger(__name__)


def _normalize_mac(mac: str) -> str:
    cleaned = re.sub(r"[^a-fA-F0-9]", "", mac.strip())
    return cleaned.upper()


def _coord_str(value: float | None) -> str:
    if value is None:
        return ""
    return str(value)


def _parse_optional_float(raw: object) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    return float(s.replace(",", "."))


def _entry_state_ru(state: ConfigEntryState) -> str:
    return {
        ConfigEntryState.LOADED: "работает",
        ConfigEntryState.NOT_LOADED: "ещё не загружена",
        ConfigEntryState.SETUP_IN_PROGRESS: "настраивается",
        ConfigEntryState.SETUP_ERROR: "ошибка настройки",
        ConfigEntryState.SETUP_RETRY: "повторная попытка настройки",
        ConfigEntryState.MIGRATION_ERROR: "ошибка миграции",
        ConfigEntryState.FAILED_UNLOAD: "ошибка при отключении",
        ConfigEntryState.UNLOAD_IN_PROGRESS: "отключается",
    }.get(state, str(state))


def _find_existing_entry_for_mac(
    hass: HomeAssistant, mac: str
) -> config_entries.ConfigEntry | None:
    """Resolve config entry by unique_id or by normalized data[mac] (legacy rows)."""
    ce = hass.config_entries
    lookup = getattr(ce, "async_entry_for_domain_unique_id", None)
    if lookup is not None:
        found = lookup(DOMAIN, mac)
        if found is not None:
            return found
    entries = ce.async_entries(DOMAIN)
    for e in entries:
        if e.unique_id == mac:
            return e
    for e in entries:
        raw = e.data.get(CONF_MAC)
        if isinstance(raw, str) and _normalize_mac(raw) == mac:
            return e
    return None


def _coerce_entry_options_with_mappings(
    entry: config_entries.ConfigEntry,
) -> dict:
    """Ensure options is a dict and mappings is a list (stale/migrated entries)."""
    raw = entry.options
    if not isinstance(raw, Mapping):
        merged: dict = {}
    else:
        merged = dict(raw)
    if not isinstance(merged.get(CONF_MAPPINGS), list):
        merged[CONF_MAPPINGS] = []
    if not isinstance(merged.get(CONF_SUBSCRIPTIONS), list):
        merged[CONF_SUBSCRIPTIONS] = []
    return merged


def _existing_entry_placeholders(
    entry: config_entries.ConfigEntry, *, saved_title: str, mac: str
) -> dict[str, str]:
    """Текст для сообщений о уже существующей записи (русские подстановки)."""
    return {
        "title": entry.title,
        "saved_title": saved_title,
        "entry_id": entry.entry_id,
        "state_ru": _entry_state_ru(entry.state),
        "mac": mac,
        "stored_mac": str(entry.data.get(CONF_MAC, "—")),
    }


class NarodmonSensorStepsMixin:
    """Shared UI steps for publish mappings and API subscriptions."""

    def _mapping_schema(self):
        return vol.Schema(
            {
                vol.Required(CONF_ENTITY_ID): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain=["sensor", "binary_sensor", "input_number"],
                    )
                ),
                vol.Required(CONF_METRIC_ID, default="T1"): str,
                vol.Optional(CONF_SENSOR_NAME): str,
            }
        )

    def _subscription_schema(self):
        return vol.Schema(
            {
                vol.Required(CONF_NARODMON_SENSOR_ID): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=1),
                ),
                vol.Optional(CONF_SUBSCRIPTION_NAME): str,
            }
        )

    async def _async_step_add_mapping_impl(
        self,
        opts: dict,
        save_options,
        *,
        return_step: str,
        user_input=None,
    ):
        if user_input is not None:
            metric = (user_input[CONF_METRIC_ID] or "").strip()
            if not metric:
                return self.async_show_form(
                    step_id="add_mapping",
                    data_schema=self._mapping_schema(),
                    errors={CONF_METRIC_ID: "metric_required"},
                )
            mappings = get_mappings(opts)
            entity_id = _entity_id_from_input(user_input[CONF_ENTITY_ID])
            if not entity_id:
                return self.async_show_form(
                    step_id="add_mapping",
                    data_schema=self._mapping_schema(),
                    errors={CONF_ENTITY_ID: "entity_required"},
                )
            for m in mappings:
                if (
                    m.get(CONF_ENTITY_ID) == entity_id
                    and m.get(CONF_METRIC_ID) == metric
                ):
                    return self.async_show_form(
                        step_id="add_mapping",
                        data_schema=self._mapping_schema(),
                        errors={"base": "mapping_duplicate"},
                    )
            mappings.append(
                {
                    CONF_ENTITY_ID: entity_id,
                    CONF_METRIC_ID: metric,
                    CONF_SENSOR_NAME: (user_input.get(CONF_SENSOR_NAME) or "").strip(),
                }
            )
            new_opts = dict(opts)
            new_opts[CONF_MAPPINGS] = mappings
            save_options(new_opts)
            return await getattr(self, f"async_step_{return_step}")()

        return self.async_show_form(
            step_id="add_mapping", data_schema=self._mapping_schema()
        )

    async def _async_step_add_subscription_impl(
        self,
        opts: dict,
        save_options,
        *,
        return_step: str,
        reload: bool,
        user_input=None,
    ):
        if user_input is not None:
            errors: dict[str, str] = {}
            try:
                sensor_id = int(user_input[CONF_NARODMON_SENSOR_ID])
            except (TypeError, ValueError):
                errors[CONF_NARODMON_SENSOR_ID] = "invalid_sensor_id"
            else:
                if sensor_id <= 0:
                    errors[CONF_NARODMON_SENSOR_ID] = "invalid_sensor_id"
                else:
                    subs = get_subscriptions(opts)
                    for s in subs:
                        if int(s.get(CONF_NARODMON_SENSOR_ID, 0)) == sensor_id:
                            errors["base"] = "subscription_duplicate"
                            break
                    else:
                        subs.append(
                            {
                                CONF_NARODMON_SENSOR_ID: sensor_id,
                                CONF_SUBSCRIPTION_NAME: (
                                    user_input.get(CONF_SUBSCRIPTION_NAME) or ""
                                ).strip(),
                            }
                        )
                        new_opts = dict(opts)
                        new_opts[CONF_SUBSCRIPTIONS] = subs
                        save_options(new_opts)
                        if reload:
                            if hasattr(self, "_after_options_saved"):
                                await self._after_options_saved(reload_entities=True)
                            elif hasattr(self, "_reload_entry"):
                                await self._reload_entry()
                        return await getattr(self, f"async_step_{return_step}")()

            return self.async_show_form(
                step_id="add_subscription",
                data_schema=self._subscription_schema(),
                errors=errors,
            )

        return self.async_show_form(
            step_id="add_subscription",
            data_schema=self._subscription_schema(),
        )


def _entity_id_from_input(raw: object) -> str:
    """EntitySelector may return a string or a one-item list."""
    if isinstance(raw, list):
        return str(raw[0]) if raw else ""
    return str(raw) if raw is not None else ""


class NarodmonPublisherConfigFlow(config_entries.ConfigFlow, NarodmonSensorStepsMixin, domain=DOMAIN):
    """First-run wizard: device MAC, geo, interval."""

    VERSION = 1

    async def async_step_init(self, user_input=None):
        """Entry point for the config flow."""
        return await self.async_step_user(user_input)

    async def async_step_user(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            mac = _normalize_mac(user_input[CONF_MAC])
            if len(mac) < 6 or len(mac) > 24:
                errors[CONF_MAC] = "invalid_mac"
            else:
                await self.async_set_unique_id(mac)
                existing = _find_existing_entry_for_mac(self.hass, mac)
                if (
                    existing
                    and existing.unique_id != mac
                    and isinstance(existing.data.get(CONF_MAC), str)
                    and _normalize_mac(existing.data[CONF_MAC]) == mac
                ):
                    _LOGGER.info(
                        "Narodmon: запись %s найдена по MAC в data, unique_id=%r → %s",
                        existing.entry_id,
                        existing.unique_id,
                        mac,
                    )
                data = {
                    CONF_MAC: mac,
                    CONF_DEVICE_NAME: (user_input.get(CONF_DEVICE_NAME) or "").strip(),
                    CONF_OWNER: (user_input.get(CONF_OWNER) or "").strip(),
                    CONF_INTERVAL_SEC: int(user_input[CONF_INTERVAL_SEC]),
                }
                title = data[CONF_DEVICE_NAME] or f"Narodmon {mac}"
                # Same MAC as an existing entry: refresh data + reload instead of a
                # dead-end abort (fixes broken/hidden entries and "already_configured").
                if existing and not (
                    existing.source == SOURCE_IGNORE and self.source == SOURCE_USER
                ):
                    ph = _existing_entry_placeholders(
                        existing, saved_title=title, mac=mac
                    )
                    merged_options = _coerce_entry_options_with_mappings(existing)
                    self.hass.config_entries.async_update_entry(
                        existing,
                        data={**existing.data, **data},
                        title=title,
                        options=merged_options,
                        unique_id=mac,
                    )
                    entry_id = existing.entry_id
                    hass = self.hass
                    _LOGGER.info(
                        "Narodmon: обновлена существующая запись %s (MAC %s), "
                        "маппингов: %s — отложенная перезагрузка",
                        entry_id,
                        mac,
                        len(merged_options.get(CONF_MAPPINGS, [])),
                    )

                    async def _reload_after_flow() -> None:
                        # Небольшая задержка после завершения потока — меньше гонок с ConfigEntries.
                        await asyncio.sleep(0.5)
                        try:
                            await hass.config_entries.async_reload(entry_id)
                        except Exception:
                            _LOGGER.exception(
                                "Narodmon: async_reload не удался для %s "
                                "(после updated_existing)",
                                entry_id,
                            )

                    hass.async_create_task(_reload_after_flow())
                    return self.async_abort(
                        reason="updated_existing",
                        description_placeholders=ph,
                    )
                self._pending_options = normalize_options({})
                self._setup_data = data
                self._setup_title = title
                return await self.async_step_setup_menu()

        schema = vol.Schema(
            {
                vol.Required(CONF_MAC): str,
                vol.Optional(CONF_DEVICE_NAME, default=""): str,
                vol.Optional(CONF_OWNER, default=""): str,
                vol.Required(CONF_INTERVAL_SEC, default=DEFAULT_INTERVAL_SEC): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_INTERVAL_SEC, max=3600),
                ),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
            description_placeholders={},
        )

    async def async_step_setup_menu(self, user_input=None):
        """Initial wizard: configure publish/fetch before creating the entry."""
        return self.async_show_menu(
            step_id="setup_menu",
            menu_options=[
                "add_mapping",
                "add_subscription",
                "edit_api",
                "finish_setup",
            ],
            description_placeholders=menu_description_placeholders(
                self._pending_options
            ),
        )

    async def async_step_finish_setup(self, user_input=None):
        return self.async_create_entry(
            title=self._setup_title,
            data=self._setup_data,
            options=self._pending_options,
        )

    async def async_step_add_mapping(self, user_input=None):
        return await self._async_step_add_mapping_impl(
            self._pending_options,
            lambda opts: setattr(self, "_pending_options", opts),
            return_step="setup_menu",
            user_input=user_input,
        )

    async def async_step_add_subscription(self, user_input=None):
        return await self._async_step_add_subscription_impl(
            self._pending_options,
            lambda opts: setattr(self, "_pending_options", opts),
            return_step="setup_menu",
            reload=False,
            user_input=user_input,
        )

    async def async_step_edit_api(self, user_input=None):
        if user_input is not None:
            self._pending_options[CONF_API_KEY] = (
                user_input.get(CONF_API_KEY) or ""
            ).strip()
            return await self.async_step_setup_menu()
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_API_KEY,
                    default=(self._pending_options.get(CONF_API_KEY) or ""),
                ): str,
            }
        )
        return self.async_show_form(step_id="edit_api", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return NarodmonPublisherOptionsFlow()


class NarodmonPublisherOptionsFlow(config_entries.OptionsFlow, NarodmonSensorStepsMixin):
    """Configure publish mappings and optional REST API subscriptions."""

    def _entry(self) -> config_entries.ConfigEntry:
        """Always read the latest config entry (avoids stale options after save)."""
        found = self.hass.config_entries.async_get_entry(self.config_entry.entry_id)
        return found or self.config_entry

    def _merge_options(self, **updates: object) -> dict:
        opts = entry_options(self._entry())
        opts.update(updates)
        return opts

    async def _reload_entry(self) -> None:
        """Full reload — only when fetch sensor entities must be recreated."""
        await self.hass.config_entries.async_reload(self.config_entry.entry_id)

    async def _after_options_saved(
        self,
        *,
        reschedule_push: bool = False,
        refresh_api: bool = False,
        reload_entities: bool = False,
    ) -> None:
        """Apply runtime updates without breaking the Configure flow."""
        from . import async_apply_options_change, async_push, async_reschedule_push

        entry = self._entry()
        if reload_entities:
            await self._reload_entry()
            return
        if refresh_api:
            await async_apply_options_change(self.hass, entry)
        if reschedule_push:

            async def _push_now(_now=None) -> None:
                ent = self.hass.config_entries.async_get_entry(entry.entry_id)
                if ent is not None:
                    await async_push(self.hass, ent)

            await async_reschedule_push(self.hass, entry, _push_now)

    async def async_step_init(self, user_input=None):
        entry = self._entry()
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "add_mapping",
                "remove_mapping",
                "edit_interval",
                "edit_location",
                "edit_api",
                "add_subscription",
                "remove_subscription",
                "edit_fetch_interval",
                "finish",
            ],
            description_placeholders=menu_description_placeholders(
                entry_options(entry)
            ),
        )

    async def async_step_finish(self, user_input=None):
        return self.async_abort(reason="complete")

    async def async_step_edit_interval(self, user_input=None):
        entry = self._entry()
        if user_input is not None:
            new_data = {
                **entry.data,
                CONF_INTERVAL_SEC: int(user_input[CONF_INTERVAL_SEC]),
            }
            self.hass.config_entries.async_update_entry(entry, data=new_data)
            await self._after_options_saved(reschedule_push=True)
            return await self.async_step_init()

        interval = int(entry.data.get(CONF_INTERVAL_SEC, DEFAULT_INTERVAL_SEC))
        schema = vol.Schema(
            {
                vol.Required(CONF_INTERVAL_SEC, default=interval): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_INTERVAL_SEC, max=3600),
                ),
            }
        )
        return self.async_show_form(step_id="edit_interval", data_schema=schema)

    async def async_step_edit_location(self, user_input=None):
        entry = self._entry()
        if user_input is not None:
            errors: dict[str, str] = {}
            try:
                lat = _parse_optional_float(user_input.get(CONF_LAT))
                lon = _parse_optional_float(user_input.get(CONF_LON))
                alt = _parse_optional_float(user_input.get(CONF_ALT))
            except ValueError:
                errors["base"] = "invalid_coordinates"
            else:
                new_data = {
                    **entry.data,
                    CONF_LAT: lat,
                    CONF_LON: lon,
                    CONF_ALT: alt,
                }
                self.hass.config_entries.async_update_entry(entry, data=new_data)
                return await self.async_step_init()

            schema = vol.Schema(
                {
                    vol.Optional(CONF_LAT, default=user_input.get(CONF_LAT, "")): str,
                    vol.Optional(CONF_LON, default=user_input.get(CONF_LON, "")): str,
                    vol.Optional(CONF_ALT, default=user_input.get(CONF_ALT, "")): str,
                }
            )
            return self.async_show_form(
                step_id="edit_location",
                data_schema=schema,
                errors=errors,
            )

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_LAT,
                    default=_coord_str(entry.data.get(CONF_LAT)),
                ): str,
                vol.Optional(
                    CONF_LON,
                    default=_coord_str(entry.data.get(CONF_LON)),
                ): str,
                vol.Optional(
                    CONF_ALT,
                    default=_coord_str(entry.data.get(CONF_ALT)),
                ): str,
            }
        )
        return self.async_show_form(step_id="edit_location", data_schema=schema)

    async def async_step_add_mapping(self, user_input=None):
        entry = self._entry()
        opts = entry_options(entry)

        def save_options(new_opts: dict) -> None:
            self.hass.config_entries.async_update_entry(entry, options=new_opts)

        return await self._async_step_add_mapping_impl(
            opts,
            save_options,
            return_step="init",
            user_input=user_input,
        )

    async def async_step_remove_mapping(self, user_input=None):
        mappings = get_mappings(entry_options(self._entry()))
        if not mappings:
            return await self.async_step_init()

        if user_input is not None:
            idx = int(user_input["remove_idx"])
            mappings.pop(idx)
            self.hass.config_entries.async_update_entry(
                self._entry(),
                options=self._merge_options(**{CONF_MAPPINGS: mappings}),
            )
            return await self.async_step_init()

        select_options = [
            {
                "value": str(i),
                "label": f"{m[CONF_ENTITY_ID]} -> {m[CONF_METRIC_ID]}",
            }
            for i, m in enumerate(mappings)
        ]
        schema = vol.Schema(
            {
                vol.Required("remove_idx"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=select_options,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="remove_mapping", data_schema=schema)

    async def async_step_edit_api(self, user_input=None):
        entry = self._entry()
        if user_input is not None:
            api_key = (user_input.get(CONF_API_KEY) or "").strip()
            self.hass.config_entries.async_update_entry(
                entry,
                options=self._merge_options(**{CONF_API_KEY: api_key}),
            )
            await self._after_options_saved(refresh_api=True)
            return await self.async_step_init()

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_API_KEY,
                    default=(entry_options(entry).get(CONF_API_KEY) or ""),
                ): str,
            }
        )
        return self.async_show_form(step_id="edit_api", data_schema=schema)

    async def async_step_edit_fetch_interval(self, user_input=None):
        entry = self._entry()
        if user_input is not None:
            self.hass.config_entries.async_update_entry(
                entry,
                options=self._merge_options(
                    **{
                        CONF_FETCH_INTERVAL_SEC: int(user_input[CONF_FETCH_INTERVAL_SEC])
                    }
                ),
            )
            await self._after_options_saved(refresh_api=True)
            return await self.async_step_init()

        interval = int(
            entry_options(entry).get(CONF_FETCH_INTERVAL_SEC, DEFAULT_FETCH_INTERVAL_SEC)
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_FETCH_INTERVAL_SEC, default=interval): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_FETCH_INTERVAL_SEC, max=3600),
                ),
            }
        )
        return self.async_show_form(step_id="edit_fetch_interval", data_schema=schema)

    async def async_step_add_subscription(self, user_input=None):
        entry = self._entry()
        opts = entry_options(entry)

        def save_options(new_opts: dict) -> None:
            self.hass.config_entries.async_update_entry(entry, options=new_opts)

        return await self._async_step_add_subscription_impl(
            opts,
            save_options,
            return_step="init",
            reload=True,
            user_input=user_input,
        )

    async def async_step_remove_subscription(self, user_input=None):
        subs = get_subscriptions(entry_options(self._entry()))
        if not subs:
            return await self.async_step_init()

        if user_input is not None:
            idx = int(user_input["remove_idx"])
            subs.pop(idx)
            self.hass.config_entries.async_update_entry(
                self._entry(),
                options=self._merge_options(**{CONF_SUBSCRIPTIONS: subs}),
            )
            await self._after_options_saved(reload_entities=True)
            return await self.async_step_init()

        select_options = []
        for i, s in enumerate(subs):
            sid = s.get(CONF_NARODMON_SENSOR_ID, "?")
            name = (s.get(CONF_SUBSCRIPTION_NAME) or "").strip()
            label = f"ID {sid}" + (f" — {name}" if name else "")
            select_options.append({"value": str(i), "label": label})

        schema = vol.Schema(
            {
                vol.Required("remove_idx"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=select_options,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="remove_subscription", data_schema=schema)
