#!/usr/bin/env python3
"""Remove narodmon_publisher from HA storage (run while Home Assistant is stopped)."""

from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

DOMAIN = "narodmon_publisher"
STORAGE_FILES = (
    "core.config_entries",
    "core.entity_registry",
    "core.device_registry",
)


def _load_json(path: Path) -> dict | list | None:
    if not path.is_file():
        return None
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def _save_json(path: Path, data: dict | list) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _entries_list(data: dict | list) -> list | None:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        inner = data.get("data")
        if isinstance(inner, dict) and isinstance(inner.get("entries"), list):
            return inner["entries"]
        if isinstance(inner, list):
            return inner
    return None


def _write_entries_list(data: dict | list, entries: list) -> dict | list:
    if isinstance(data, list):
        return entries
    if isinstance(data, dict):
        if isinstance(data.get("data"), dict) and "entries" in data["data"]:
            data["data"]["entries"] = entries
            return data
        if isinstance(data.get("data"), list):
            data["data"] = entries
            return data
    return data


def _entities_list(data: dict) -> list:
    inner = data.get("data")
    if isinstance(inner, dict) and isinstance(inner.get("entities"), list):
        return inner["entities"]
    return []


def _set_entities_list(data: dict, entities: list) -> None:
    if isinstance(data.get("data"), dict):
        data["data"]["entities"] = entities


def _devices_list(data: dict) -> list:
    inner = data.get("data")
    if isinstance(inner, dict) and isinstance(inner.get("devices"), list):
        return inner["devices"]
    return []


def _set_devices_list(data: dict, devices: list) -> None:
    if isinstance(data.get("data"), dict):
        data["data"]["devices"] = devices


def _is_narodmon_device(device: dict, entry_ids: set[str]) -> bool:
    if device.get("config_entry_id") in entry_ids:
        return True
    for ident in device.get("identifiers") or []:
        if not isinstance(ident, (list, tuple)) or len(ident) < 2:
            continue
        if ident[0] == DOMAIN or ident[0] == DOMAIN.replace("_publisher", ""):
            return True
        if ident[0] == DOMAIN and ident[1] in entry_ids:
            return True
    return False


def reset(config_dir: Path) -> int:
    storage = config_dir / ".storage"
    if not storage.is_dir():
        print(f"Ошибка: нет каталога {storage}")
        return 1

    backup = config_dir / "narodmon_reset_backup" / datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )
    backup.mkdir(parents=True, exist_ok=True)
    print(f"Резервная копия: {backup}")

    removed_entry_ids: set[str] = set()

    # --- config entries ---
    ce_path = storage / "core.config_entries"
    ce_data = _load_json(ce_path)
    if isinstance(ce_data, dict):
        entries = _entries_list(ce_data)
        if entries is not None:
            kept = []
            removed = 0
            for entry in entries:
                if isinstance(entry, dict) and entry.get("domain") == DOMAIN:
                    removed += 1
                    if eid := entry.get("entry_id"):
                        removed_entry_ids.add(str(eid))
                else:
                    kept.append(entry)
            if removed:
                shutil.copy2(ce_path, backup / "core.config_entries")
                _save_json(ce_path, _write_entries_list(ce_data, kept))
                print(f"Удалено записей интеграции: {removed}")

    # --- entities ---
    er_path = storage / "core.entity_registry"
    er_data = _load_json(er_path)
    if isinstance(er_data, dict):
        entities = _entities_list(er_data)
        if entities:
            kept_e = []
            removed_e = 0
            for ent in entities:
                if not isinstance(ent, dict):
                    kept_e.append(ent)
                    continue
                platform = ent.get("platform")
                uid = str(ent.get("unique_id", ""))
                ceid = ent.get("config_entry_id")
                if (
                    platform == DOMAIN
                    or (ceid and ceid in removed_entry_ids)
                    or uid.startswith(f"{DOMAIN}_")
                    or "_nm_" in uid
                    or "publish_status" in uid
                    or "fetch_status" in uid
                ):
                    removed_e += 1
                else:
                    kept_e.append(ent)
            if removed_e:
                shutil.copy2(er_path, backup / "core.entity_registry")
                _set_entities_list(er_data, kept_e)
                _save_json(er_path, er_data)
                print(f"Удалено сущностей: {removed_e}")

    # --- devices ---
    dr_path = storage / "core.device_registry"
    dr_data = _load_json(dr_path)
    if isinstance(dr_data, dict):
        devices = _devices_list(dr_data)
        if devices:
            kept_d = []
            removed_d = 0
            for dev in devices:
                if isinstance(dev, dict) and _is_narodmon_device(dev, removed_entry_ids):
                    removed_d += 1
                else:
                    kept_d.append(dev)
            if removed_d:
                shutil.copy2(dr_path, backup / "core.device_registry")
                _set_devices_list(dr_data, kept_d)
                _save_json(dr_path, dr_data)
                print(f"Удалено устройств: {removed_d}")

    # --- pycache ---
    here = Path(__file__).resolve().parent
    for cache in here.rglob("__pycache__"):
        if cache.is_dir():
            shutil.rmtree(cache, ignore_errors=True)
            print(f"Удалён: {cache}")

    print("\nГотово. Запустите Home Assistant и добавьте интеграцию Narodmon заново.")
    return 0


def main() -> int:
    if len(sys.argv) < 2:
        print("Использование: python reset_integration.py <путь_к_config>")
        return 2
    config = Path(sys.argv[1]).expanduser().resolve()
    print(f"Каталог config: {config}")
    return reset(config)


if __name__ == "__main__":
    raise SystemExit(main())
