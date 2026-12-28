"""Constants for the priority command arbitration integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

DOMAIN: Final = "priority"

# Matches the name a core patch would add to cv.ENTITY_SERVICE_FIELDS.
ATTR_PRIORITY: Final = "priority"

# Lease in seconds; absent or 0 holds until relinquished or rewritten at the same level.
ATTR_PRIORITY_TTL: Final = "priority_ttl"

# Fill what the winning command leaves unset from the same service at the levels below it.
ATTR_PRIORITY_MERGE: Final = "priority_merge"

# Lower wins. Everything, automations included, lands at Default unless the caller names a level:
# HA automations never relinquish, so a separate automation default would fill and never drain.
# 1-4 are a public contract (stored slots, user YAML); new levels go between 4 and Default.
PRI_MANUAL_EMERGENCY: Final = 1
PRI_AUTO_EMERGENCY: Final = 2
PRI_MANUAL: Final = 3
PRI_AUTO: Final = 4
PRI_OCCUPANCY: Final = 5
PRI_PEAK_DEMAND_LIMIT: Final = 6
PRI_SCHEDULED: Final = 7
PRI_DEFAULT: Final = 8

MIN_PRIORITY: Final = PRI_MANUAL_EMERGENCY
MAX_PRIORITY: Final = PRI_DEFAULT
NUM_SLOTS: Final = MAX_PRIORITY

# Shipped names only; users can rename every level, so read names through the manager.
PRIORITY_NAMES: Final[dict[int, str]] = {
    PRI_MANUAL_EMERGENCY: "Manual Emergency",
    PRI_AUTO_EMERGENCY: "Automatic Emergency",
    PRI_MANUAL: "Manual",
    PRI_AUTO: "Automatic",
    PRI_OCCUPANCY: "Occupancy",
    PRI_PEAK_DEMAND_LIMIT: "Peak Demand Limit",
    PRI_SCHEDULED: "Scheduled",
    PRI_DEFAULT: "Default",
}

# Default is stored only under a hold (see PriorityArray.to_storage); alone it is re-derived.
# Restored slots suppress lower levels but are not re-driven at startup.
PERSISTED_PRIORITIES: Final = tuple(range(MIN_PRIORITY, PRI_DEFAULT))

STORAGE_KEY: Final = DOMAIN
STORAGE_VERSION: Final = 1

# Installing the integration is the opt-in; the exclude list is the escape hatch.
CONF_SCOPE: Final = "scope"
SCOPE_ALL: Final = "all"
SCOPE_SELECTED: Final = "selected"
DEFAULT_SCOPE: Final = SCOPE_ALL

CONF_EXCLUDED_ENTITIES: Final = "excluded_entities"
CONF_MANAGED_ENTITIES: Final = "managed_entities"
CONF_MANAGED_LABELS: Final = "managed_labels"
CONF_MANAGED_AREAS: Final = "managed_areas"
CONF_DEFAULT_USER_PRIORITY: Final = "default_user_priority"
# {user id: {"priority": level, "release_when_undone": bool}}; wins over the default for people.
CONF_USER_PRIORITIES: Final = "user_priorities"
CONF_RELEASE_WHEN_UNDONE: Final = "release_when_undone"
CONF_DEFAULT_AUTOMATION_PRIORITY: Final = "default_automation_priority"
CONF_TRACK_OUT_OF_BAND: Final = "track_out_of_band"
CONF_MERGE_ENABLED: Final = "merge_enabled"
CONF_MERGE_DOWN: Final = "merge_down"
# {"1": "Burst pipe", ...}; a missing or blank entry falls back to PRIORITY_NAMES.
CONF_PRIORITY_NAMES: Final = "priority_names"

# Default was 5 before 0.2.0. Minor 2 drops stored defaults equal to it rather than rewriting them to
# 8, so a rollback to 0.1.x reads its own built-in default instead of an out-of-range level.
CONFIG_MINOR_VERSION: Final = 2
LEGACY_PRI_DEFAULT: Final = 5

# Raising the automation default above Default brings back the lockout described at PRI_* above.
DEFAULT_USER_PRIORITY: Final = PRI_DEFAULT
DEFAULT_AUTOMATION_PRIORITY: Final = PRI_DEFAULT
DEFAULT_TRACK_OUT_OF_BAND: Final = True
# Both off, so an upgrade changes nothing: an override still wins wholesale until someone opts in.
# Disabled is a kill switch: an explicit priority_merge is ignored and the UI stops offering it.
DEFAULT_MERGE_ENABLED: Final = False
DEFAULT_MERGE_DOWN: Final = False

SERVICE_RELINQUISH: Final = "relinquish"
SERVICE_RELINQUISH_ALL: Final = "relinquish_all"
SERVICE_SET: Final = "set"
SERVICE_GET: Final = "get"

# Long enough for a device still handshaking after startup to report in.
RECONCILE_DELAY_SECONDS: Final = 30

# How long a dispatch stays attributable; covers a slow cloud round trip (LG ThinQ takes 2-3 min).
CONTEXT_TTL_SECONDS: Final = 300
CONTEXT_MAP_MAX_ENTRIES: Final = 2048

# Services that command a device; anything unlisted passes through. Mirrored in priority-card.js.
ARBITRATED_SERVICES: Final[dict[str, frozenset[str]]] = {
    "light": frozenset({"turn_on", "turn_off", "toggle"}),
    "switch": frozenset({"turn_on", "turn_off", "toggle"}),
    "fan": frozenset(
        {
            "turn_on",
            "turn_off",
            "toggle",
            "set_percentage",
            "set_preset_mode",
            "set_direction",
            "oscillate",
        }
    ),
    "cover": frozenset(
        {
            "open_cover",
            "close_cover",
            "stop_cover",
            "toggle",
            "set_cover_position",
            "set_cover_tilt_position",
            "open_cover_tilt",
            "close_cover_tilt",
            "stop_cover_tilt",
        }
    ),
    "climate": frozenset(
        {
            "turn_on",
            "turn_off",
            "toggle",
            "set_temperature",
            "set_hvac_mode",
            "set_fan_mode",
            "set_preset_mode",
            "set_humidity",
            "set_swing_mode",
        }
    ),
    "water_heater": frozenset(
        {"turn_on", "turn_off", "set_temperature", "set_operation_mode"}
    ),
    "humidifier": frozenset(
        {"turn_on", "turn_off", "toggle", "set_humidity", "set_mode"}
    ),
    "siren": frozenset({"turn_on", "turn_off", "toggle"}),
    "lock": frozenset({"lock", "unlock", "open"}),
    "valve": frozenset(
        {"open_valve", "close_valve", "stop_valve", "toggle", "set_valve_position"}
    ),
    "media_player": frozenset({"turn_on", "turn_off", "toggle", "volume_set"}),
    "input_boolean": frozenset({"turn_on", "turn_off", "toggle"}),
    "input_number": frozenset({"set_value"}),
}


def priority_names(options: Mapping[str, Any]) -> dict[int, str]:
    """Every level's display name, the user's where set and the shipped one otherwise."""
    custom = options.get(CONF_PRIORITY_NAMES) or {}
    return {
        priority: str(custom.get(str(priority)) or "").strip() or default
        for priority, default in PRIORITY_NAMES.items()
    }
