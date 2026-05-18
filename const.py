"""Constants for Narodmon Publisher."""

DOMAIN = "narodmon_publisher"

DEFAULT_INTERVAL_SEC = 300
MIN_INTERVAL_SEC = 60
DEFAULT_FETCH_INTERVAL_SEC = 300
MIN_FETCH_INTERVAL_SEC = 60

CONF_MAC = "mac"
CONF_DEVICE_NAME = "device_name"
CONF_OWNER = "owner"
CONF_LAT = "lat"
CONF_LON = "lon"
CONF_ALT = "alt"
CONF_INTERVAL_SEC = "interval_sec"
CONF_FETCH_INTERVAL_SEC = "fetch_interval_sec"

CONF_MAPPINGS = "mappings"
CONF_ENTITY_ID = "entity_id"
CONF_METRIC_ID = "metric_id"
CONF_SENSOR_NAME = "sensor_name"

CONF_API_KEY = "api_key"
CONF_APP_UUID = "app_uuid"
CONF_SUBSCRIPTIONS = "subscriptions"
CONF_NARODMON_SENSOR_ID = "narodmon_sensor_id"
CONF_SUBSCRIPTION_NAME = "subscription_name"

JSON_URL = "https://narodmon.ru/json"
API_URL = "https://api.narodmon.ru"
USER_AGENT = "HomeAssistant-NarodmonPublisher/2.0"

SERVICE_PUSH = "push"
