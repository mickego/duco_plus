"""Constants and small helpers for Duco Plus."""

from __future__ import annotations

import re
from datetime import timedelta

DOMAIN = "duco_plus"

CONF_SCAN_INTERVAL = "scan_interval"
CONF_FILTER_WARN_DAYS = "filter_warn_days"
CONF_BOOST_MINUTES = "boost_minutes"

DEFAULT_SCAN_INTERVAL = 10
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 300
DEFAULT_FILTER_WARN_DAYS = 14
DEFAULT_BOOST_MINUTES = 30

# How often slow-changing data is refreshed (in coordinator cycles / time).
ACTIONS_REFRESH = timedelta(minutes=30)
WRITES_REFRESH = timedelta(minutes=5)
BYPASS_RECHECK = timedelta(hours=1)

URL_BASE = "/duco_plus_static"
PANEL_URL_PATH = "duco-plus"
PANEL_ELEMENT = "duco-plus-panel"

STORAGE_VERSION = 1

STATE_AUTO = "AUTO"
STATE_EMPTY = "EMPT"

# The Duco box offers three fixed speeds. Prefer "MANn" (manual override) and
# fall back to "CNTn" (continuous) when the node does not advertise MANn.
LEVEL_PREFIXES = ("MAN", "CNT")
LEVEL_PERCENT = {1: 33, 2: 66, 3: 100}

LEVEL_NAMES = {
    "auto": STATE_AUTO,
    "away": STATE_EMPTY,
    "low": 1,
    "medium": 2,
    "high": 3,
    "1": 1,
    "2": 2,
    "3": 3,
}

_LEVEL_RE = re.compile(r"^(?:AUT|MAN|CNT)([1-3])")


def state_level_index(state: str | None) -> int | None:
    """Return 1..3 when a state code encodes a fixed speed (AUT1, MAN2, CNT3...)."""
    if not state:
        return None
    match = _LEVEL_RE.match(str(state))
    return int(match.group(1)) if match else None


def state_is_auto(state: str | None) -> bool:
    """Return True for AUTO and AUT1..3."""
    return bool(state) and str(state).startswith("AUT")


def pick_state_for_level(level: int, options: list[str] | None) -> str:
    """Pick the state code that best matches a fixed speed 1..3."""
    options = options or []
    for prefix in LEVEL_PREFIXES:
        candidate = f"{prefix}{level}"
        if candidate in options:
            return candidate
    return f"{LEVEL_PREFIXES[0]}{level}"


def percentage_for_state(state: str | None, flow_target: int | None) -> int | None:
    """Best-effort 0..100 value for a ventilation state."""
    if flow_target is not None:
        return max(0, min(100, int(flow_target)))
    if state == STATE_EMPTY:
        return 0
    idx = state_level_index(state)
    if idx is not None:
        return LEVEL_PERCENT[idx]
    return None
