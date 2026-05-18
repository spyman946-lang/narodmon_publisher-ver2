# AI project context — Narodmon Publisher (Home Assistant)

This file describes the **only** component in this repository. Use it for onboarding, edits, debugging, or RAG. Human languages: **Russian first**, then **English** (mirrored structure).

---

## Метаданные для ИИ (RU)

| Поле | Значение |
|------|----------|
| Репозиторий | Один каталог интеграции: `narodmon_publisher/` |
| Домен интеграции | `narodmon_publisher` |
| Имя в UI | Narodmon (`manifest.json`) |
| Версия | `1.0.2` (см. `narodmon_publisher/manifest.json`) |
| Платформа | Home Assistant custom integration (config flow + options flow) |
| Язык | Python 3 |
| HTTP | `aiohttp` через `homeassistant.helpers.aiohttp_client.async_get_clientsession` |
| IoT class (manifest) | `cloud_push` |
| Endpoint | `POST https://narodmon.ru/json` |
| Зависимости Python (manifest `requirements`) | Пусто — только HA |

### Дерево файлов

```
narodmon_publisher/
  __init__.py          # setup entry, interval, push
  config_flow.py       # ConfigFlow + OptionsFlow (UI)
  const.py             # DOMAIN, URL, CONF_*, интервалы
  manifest.json
  narodmon_api.py      # build_payload, push_json
  translations/
    en.json
    ru.json
```

---

## Назначение и поведение (RU)

Интеграция **публикует** выбранные числовые показатели из Home Assistant на сервис **Народный мониторинг** ([narodmon.ru](https://narodmon.ru)) в формате **JSON** (один POST на цикл).

- На загрузку config entry вызывается `async_setup_entry`: регистрируется периодическая задача с интервалом из `entry.data[CONF_INTERVAL_SEC]` (по умолчанию 300 с), сразу выполняется первая отправка.
- Каждый цикл: читаются `entry.options[CONF_MAPPINGS]`; для каждой строки берётся `hass.states.get(entity_id)`, состояние приводится к `float` функцией `_state_to_float` в `__init__.py`.
- **Пропускаются** записи без `entity_id` или без непустого `metric_id`; состояния `unknown`, `unavailable`, `None`; нечисловые строки (кроме `on`/`off` → `1.0`/`0.0`).
- Если после фильтрации **нет ни одного** датчика в пакете — HTTP-запрос **не выполняется** (debug-лог «нет числовых состояний»).
- Имя датчика на стороне narodmon: явное `sensor_name` из маппинга, иначе `friendly_name` сущности, иначе поле `name` может отсутствовать. Единица: `unit_of_measurement` из атрибутов состояния, если есть.

### Поток данных

```mermaid
flowchart LR
  HA_states[HA_entity_states]
  mappings[entry_options_mappings]
  build[build_payload]
  post[POST_narodmon_json]
  HA_states --> mappings
  mappings --> build
  build --> post
```

---

## Установка для пользователя (RU)

1. Скопировать каталог `narodmon_publisher` в `<config>/custom_components/narodmon_publisher/`.
2. Перезапустить Home Assistant.
3. **Настройки → Устройства и службы → Добавить интеграцию** → Narodmon.
4. Дальше настроить сопоставления сущностей и при необходимости координаты через **Настроить** у записи интеграции (options flow).

Поддерживаемые домены сущностей в UI маппинга: `sensor`, `binary_sensor`, `input_number` (см. `EntitySelector` в `config_flow.py`).

---

## Конфигурация (RU)

### Первый шаг (data, `NarodmonPublisherConfigFlow`)

| Ключ (const) | Описание |
|--------------|----------|
| `CONF_MAC` | MAC устройства: только hex, без разделителей, верхний регистр; длина 6–24; **unique_id** config entry |
| `CONF_DEVICE_NAME` | Опционально; заголовок записи, если пусто — `Narodmon {MAC}` |
| `CONF_OWNER` | Опционально; логин/e-mail владельца на narodmon |
| `CONF_INTERVAL_SEC` | 60–3600 с (валидация); по умолчанию в форме 300 |

При создании записи `options` инициализируются как `{ CONF_MAPPINGS: [] }`.

### Options flow (`NarodmonPublisherOptionsFlow`)

Меню: добавить/удалить маппинг, изменить интервал, широта/долгота/высота, готово.

| Ключ | Где хранится | Описание |
|------|--------------|----------|
| `CONF_MAPPINGS` | `entry.options` | Список dict: `entity_id`, `metric_id`, опционально `sensor_name` |
| `CONF_INTERVAL_SEC` | при правке — `entry.data` (обновление + reload) | Тот же диапазон 60–3600 |
| `CONF_LAT`, `CONF_LON`, `CONF_ALT` | `entry.data` | Опциональные float; пустая строка → не передавать в JSON |

MAC после нормализации проверяется на длину; повтор того же MAC — отказ (`_abort_if_unique_id_configured`).

---

## Константы и URL (`narodmon_publisher/const.py`)

| Имя | Значение / роль |
|-----|-----------------|
| `DOMAIN` | `narodmon_publisher` |
| `DEFAULT_INTERVAL_SEC` | `300` |
| `MIN_INTERVAL_SEC` | `60` |
| `JSON_URL` | `https://narodmon.ru/json` |
| `USER_AGENT` | `HomeAssistant-NarodmonPublisher/1.0` |
| `CONF_*` | см. таблицы выше + маппинг: `entity_id`, `metric_id`, `sensor_name`, список `mappings` |

---

## Формат JSON-тела (RU)

Корень: `{ "devices": [ device ] }`.

Объект `device`:

| Поле | Обязательно | Источник |
|------|---------------|----------|
| `mac` | да | `entry.data[CONF_MAC]` |
| `sensors` | да | список собранных датчиков |
| `name` | нет | `entry.data` device_name, непустая строка |
| `owner` | нет | `entry.data` owner |
| `lat`, `lon`, `alt` | нет | `entry.data`, float |

Элемент `sensors[]`:

| Поле | Описание |
|------|----------|
| `id` | Идентификатор метрики narodmon (например `T1`) |
| `value` | Число (float) |
| `name` | Опционально; подпись |
| `unit` | Опционально; строка из `unit_of_measurement` |

Реализация: `build_payload` и `async_push` в репозитории.

---

## Ответ API и ошибки (RU)

Клиент `push_json` (`narodmon_api.py`):

- **429** → ошибка, текст про лимит «не чаще раза в минуту с одного IP».
- **HTTP ≥ 400** (кроме обработанных особых случаев) → ошибка с телом (до 500 символов).
- Тело **`OK`** (без учёта регистра) → успех.
- Тело JSON: **`errno == 200`** или **`error == "OK"`** → успех.
- JSON с полем **`error`** (и не успех выше) → ошибка, строка `errno: error`.
- Невалидный JSON при «успешном» HTTP → трактуется как успех с усечённым текстом (осторожно при отладке).
- **`ClientError`**, **таймаут 20 с** → ошибка, лог warning на `ClientError`.

Успех логируется на уровне debug в `async_push`, неуспех — `warning`.

---

## Типичные проблемы (для ИИ / отладки)

1. **Нет данных на narodmon** — пустой `mappings`, все сущности `unavailable`/`unknown`, или нечисловые состояния; запрос не уходит или уходит пустой список датчиков (последний случай отсекается до HTTP).
2. **429** — интервал меньше ~60 с с точки зрения сервиса по IP; в UI рекомендуется ≥300 с.
3. **Повторное добавление** — тот же MAC уже есть (unique_id).
4. **Неверный MAC** — не проходит валидацию 6–24 hex.
5. **Метрика пустая** — форма add_mapping вернёт ошибку `metric_required`.

Официальная документация протокола (из manifest):  
https://narodmon.ru/?_escaped_fragment_=devdoc&lang=ru

---

# English section (mirror)

## AI metadata (EN)

| Field | Value |
|-------|-------|
| Repository | Single integration package: `narodmon_publisher/` |
| Integration domain | `narodmon_publisher` |
| UI name | Narodmon (`manifest.json`) |
| Version | `1.0.2` |
| Platform | Home Assistant custom integration (config flow + options flow) |
| Language | Python 3 |
| HTTP | `aiohttp` via `async_get_clientsession(hass)` |
| Manifest `iot_class` | `cloud_push` |
| Endpoint | `POST https://narodmon.ru/json` |
| Manifest `requirements` | Empty |

### File tree

Same as Russian section: `__init__.py`, `config_flow.py`, `const.py`, `manifest.json`, `narodmon_api.py`, `translations/en.json`, `translations/ru.json`.

---

## Purpose and runtime (EN)

The integration **pushes** selected numeric Home Assistant entity states to **Narodmon** ([narodmon.ru](https://narodmon.ru)) as **JSON** (one POST per cycle).

- `async_setup_entry` registers `async_track_time_interval` with `timedelta(seconds=entry.data[CONF_INTERVAL_SEC])`, defaulting to 300 when read in code paths that use `get(..., 300)` / form defaults.
- Each tick runs `async_push`: reads `entry.options[CONF_MAPPINGS]`, resolves states, converts with `_state_to_float`.
- Skips: missing `entity_id` or blank `metric_id`; `unknown` / `unavailable` / non-numeric (except on/off → 1.0/0.0).
- If **no** numeric sensors remain, **no HTTP** request is made.
- Optional `name` / `unit` on each sensor item as described in the RU section.

### Data flow

```mermaid
flowchart LR
  HA_states[HA_entity_states]
  mappings[entry_options_mappings]
  build[build_payload]
  post[POST_narodmon_json]
  HA_states --> mappings
  mappings --> build
  build --> post
```

---

## Installation (EN)

Copy `narodmon_publisher` to `<config>/custom_components/narodmon_publisher/`, restart Home Assistant, add integration **Narodmon** from the UI, then configure mappings and optional location in the integration **Configure** options.

Entity domains allowed in the mapping selector: `sensor`, `binary_sensor`, `input_number`.

---

## Configuration (EN)

### Initial config entry (`data`)

| Key | Description |
|-----|-------------|
| `CONF_MAC` | Normalized hex MAC, 6–24 chars; used as **unique_id** |
| `CONF_DEVICE_NAME` | Optional display title |
| `CONF_OWNER` | Optional narodmon owner login/email |
| `CONF_INTERVAL_SEC` | Integer 60–3600; UI default 300 |

Initial `options`: `{ "mappings": [] }`.

### Options flow

Stores mappings in `entry.options`; interval and coordinates updates merge into `entry.data` and reload the entry.

---

## Constants (`const.py`) — EN

See RU table: `DOMAIN`, `DEFAULT_INTERVAL_SEC` (300), `MIN_INTERVAL_SEC` (60), `JSON_URL`, `USER_AGENT`, and all `CONF_*` keys for data/options.

---

## JSON payload shape — EN

Root: `{ "devices": [ { "mac", "sensors", optional "name", "owner", "lat", "lon", "alt" } ] }`.

Each sensor item: `id` (metric id), `value` (float), optional `name`, optional `unit` string.

Implemented in `build_payload` / `async_push`.

---

## API handling — EN

`push_json`: handles 429 with Russian rate-limit message; HTTP error status with body snippet; plain `OK`; JSON success `errno == 200` or `error == "OK"`; JSON errors with `error` / `errno`; `ClientError` logged and returned as failure; 20 s timeout.

---

## Troubleshooting — EN

Empty mappings; all entities unavailable; numeric conversion failures; 429 from too-frequent posts per IP; duplicate MAC entry; invalid MAC length/format; empty metric in add form. Protocol reference: same manifest URL as in RU section.

---

## Code references (for agents)

| Topic | File |
|-------|------|
| Interval registration, push loop, state conversion | [`narodmon_publisher/__init__.py`](narodmon_publisher/__init__.py) |
| UI wizard, mappings, location | [`narodmon_publisher/config_flow.py`](narodmon_publisher/config_flow.py) |
| URL, domain, config keys | [`narodmon_publisher/const.py`](narodmon_publisher/const.py) |
| HTTP POST, payload builder | [`narodmon_publisher/narodmon_api.py`](narodmon_publisher/narodmon_api.py) |
| Strings | [`narodmon_publisher/translations/ru.json`](narodmon_publisher/translations/ru.json), [`narodmon_publisher/translations/en.json`](narodmon_publisher/translations/en.json) |
| Metadata | [`narodmon_publisher/manifest.json`](narodmon_publisher/manifest.json) |
