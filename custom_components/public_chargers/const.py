"""Constants of the Public Chargers integration."""

from __future__ import annotations

DOMAIN = "public_chargers"

# Settings of an entry: the place to look around and how far.
CONF_LOCATION = "location"
CONF_RADIUS = "radius"
# Options.
CONF_CONNECTORS = "connectors"
CONF_MIN_POWER = "min_power"
CONF_CHARGERS = "chargers"
CONF_NEARBY_INTERVAL = "nearby_interval"
CONF_WATCH_INTERVAL = "watch_interval"
CONF_NOTIFY_DEVICES = "notify_devices"
CONF_NOTIFY_PATH = "notify_open_path"
CONF_KEEP_ALERT = "keep_alert"
CONF_MAPS_APP = "maps_app"
# Options of the car: the section "car" of the options form.
CONF_CAR = "car"
CONF_CAR_BATTERY = "car_battery"
CONF_BATTERY_BELOW = "battery_below"
CONF_CAR_PLUGGED = "car_plugged"
CONF_CAR_TRACKER = "car_tracker"

DEFAULT_LOCATION = "zone.home"
DEFAULT_RADIUS = 1000
MIN_RADIUS = 100
MAX_RADIUS = 3000
# Minutes. The nearby list is bigger, so it is fetched less often than the chargers you follow.
DEFAULT_NEARBY_INTERVAL = 5
MIN_NEARBY_INTERVAL = 2
MAX_NEARBY_INTERVAL = 60
DEFAULT_WATCH_INTERVAL = 1
MIN_WATCH_INTERVAL = 1
MAX_WATCH_INTERVAL = 15
MAX_MIN_POWER = 400
MAPS_APPS = ("google", "apple")
DEFAULT_MAPS_APP = "google"
# Percent: with a battery chosen, a message only comes while the battery is below this.
DEFAULT_BATTERY_BELOW = 40
# Seconds after the car arrives before the message: the car often sends its battery a moment after its place.
ARRIVAL_DELAY = 60
# Minutes: arriving again within this time (a tracker that hops on the edge of the zone) gives no new message.
ARRIVAL_QUIET = 30

# Chargers in the attributes of the nearby sensor (the closest first).
MAX_LISTED = 40
# Chargers you can follow per place.
MAX_FOLLOWED = 10

FRONTEND_URL_BASE = "/public_chargers_static"
CARD_FILENAME = "public-chargers-card.js"

ATTRIBUTION = "Data: NDW DOT-NL (CC0)"
SOURCE_URL = "https://www.ndw.nu/dataportalen/dot-nl"
