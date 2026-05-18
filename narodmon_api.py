"""HTTP clients for narodmon.ru (publish + REST API)."""

from __future__ import annotations

import json
import logging
from typing import Any

from aiohttp import ClientError, ClientTimeout

from .const import API_URL, JSON_URL, USER_AGENT

_LOGGER = logging.getLogger(__name__)


async def push_json(session, payload: dict[str, Any]) -> tuple[bool, str]:
    """POST device readings to narodmon JSON endpoint.

    Returns (success, human-readable status or error).
    """
    try:
        async with session.post(
            JSON_URL,
            json=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
            },
            timeout=ClientTimeout(total=20),
        ) as resp:
            body = (await resp.text()).strip()
            if resp.status == 429:
                return False, "429: слишком частые запросы (не чаще раза в минуту с одного IP)"
            if resp.status >= 400:
                return False, f"HTTP {resp.status}: {body[:500]}"

            if body.upper() == "OK":
                return True, "OK"
            try:
                data = json.loads(body)
            except (TypeError, ValueError):
                return True, body[:200] if body else "OK"

            if isinstance(data, dict):
                if data.get("errno") == 200 or data.get("error") == "OK":
                    return True, "OK"
                err = data.get("error")
                errno = data.get("errno")
                if err:
                    return False, f"{errno}: {err}"
            return True, body[:200]
    except ClientError as err:
        _LOGGER.warning("Narodmon HTTP error: %s", err)
        return False, str(err)
    except TimeoutError:
        return False, "Таймаут соединения"


def build_payload(
    *,
    mac: str,
    device_name: str | None,
    owner: str | None,
    lat: float | None,
    lon: float | None,
    alt: float | None,
    sensors: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build narodmon JSON body with one logical device."""
    dev: dict[str, Any] = {"mac": mac, "sensors": sensors}
    if device_name:
        dev["name"] = device_name
    if owner:
        dev["owner"] = owner
    if lat is not None:
        dev["lat"] = float(lat)
    if lon is not None:
        dev["lon"] = float(lon)
    if alt is not None:
        dev["alt"] = float(alt)
    return {"devices": [dev]}


async def api_request(
    session,
    *,
    api_key: str,
    payload: dict[str, Any],
) -> tuple[bool, dict[str, Any] | str]:
    """POST a command to narodmon REST API (api.narodmon.ru)."""
    try:
        async with session.post(
            API_URL,
            json=payload,
            headers={
                "Content-Type": "application/json",
                "Narodmon-Api-Key": api_key,
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Accept-Encoding": "gzip, deflate",
            },
            timeout=ClientTimeout(total=20),
        ) as resp:
            body = await resp.text()
            if resp.status == 429:
                return False, "429: не чаще одного запроса в минуту"
            try:
                data = json.loads(body)
            except (TypeError, ValueError):
                return False, f"HTTP {resp.status}: {body[:300]}"

            if not isinstance(data, dict):
                return False, f"Неожиданный ответ: {body[:200]}"

            err = data.get("error")
            if resp.status >= 400 or (err and str(err).upper() != "OK"):
                return False, f"{data.get('errno', resp.status)}: {err or body[:200]}"
            return True, data
    except ClientError as err:
        _LOGGER.warning("Narodmon API error: %s", err)
        return False, str(err)
    except TimeoutError:
        return False, "Таймаут соединения"


async def fetch_sensors_values(
    session,
    *,
    api_key: str,
    app_uuid: str,
    sensor_ids: list[int],
    lang: str = "ru",
) -> tuple[bool, dict[int, dict[str, Any]] | str]:
    """Fetch last readings for narodmon sensor IDs (cmd sensorsValues)."""
    if not sensor_ids:
        return True, {}

    ok, data = await api_request(
        session,
        api_key=api_key,
        payload={
            "cmd": "sensorsValues",
            "sensors": sensor_ids,
            "uuid": app_uuid,
            "lang": lang,
        },
    )
    if not ok:
        return False, data  # type: ignore[return-value]

    result: dict[int, dict[str, Any]] = {}
    for item in data.get("sensors", []):
        if not isinstance(item, dict):
            continue
        sid = item.get("id")
        if sid is None:
            continue
        try:
            result[int(sid)] = item
        except (TypeError, ValueError):
            continue
    return True, result
