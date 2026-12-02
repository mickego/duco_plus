"""Data coordinator, boost timers and snapshot builder for Duco Plus."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import logging
from typing import Any

from duco_connectivity import DucoClient, KnownActionName
from duco_connectivity.exceptions import (
    DucoActionError,
    DucoConnectionError,
    DucoError,
    DucoWriteLimitError,
)
from duco_connectivity.models import (
    BoardInfo,
    BypassSupplyTemperatureTarget,
    Node,
    VentilationTemperatureInfo,
)

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError, HomeAssistantError
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    ACTIONS_REFRESH,
    BYPASS_RECHECK,
    CONF_BOOST_MINUTES,
    CONF_FILTER_WARN_DAYS,
    CONF_SCAN_INTERVAL,
    DEFAULT_BOOST_MINUTES,
    DEFAULT_FILTER_WARN_DAYS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LEVEL_NAMES,
    STATE_AUTO,
    STATE_EMPTY,
    STORAGE_VERSION,
    WRITES_REFRESH,
    percentage_for_state,
    pick_state_for_level,
    state_is_auto,
)

_LOGGER = logging.getLogger(__name__)

# Node types that can be ventilated / controlled with SetVentilationState.
BOX_TYPES = {"BOX"}
SENSOR_NODE_TYPES = {"UCCO2", "UCRH", "UCVOC", "BSCO2", "BSRH", "BSVOC", "CO2", "RH"}
VALVE_TYPES = {
    "VLV", "VLVRH", "VLVVOC", "VLVCO2", "VLVCO2RH",
    "EAV", "EAVRH", "EAVVOC", "EAVCO2",
    "IAV", "IAVRH", "IAVVOC", "IAVCO2",
}  # fmt: skip

type DucoPlusConfigEntry = ConfigEntry[DucoPlusCoordinator]


@dataclass(slots=True)
class DucoPlusData:
    """One poll result."""

    nodes: dict[int, Node]
    node_states: dict[int, list[str]] = field(default_factory=dict)
    identify_nodes: set[int] = field(default_factory=set)
    diagnostics: dict[str, str] = field(default_factory=dict)
    rssi_wifi: int | None = None
    time_filter_remain: int | None = None
    temperatures: VentilationTemperatureInfo | None = None
    bypass: dict[int, BypassSupplyTemperatureTarget] = field(default_factory=dict)
    writes_remaining: int | None = None


def model_name(board: BoardInfo) -> str:
    """'SILENT_CONNECT' + 'Silent' -> 'Silent Connect'; 'ENERGY' + 'Premium' -> 'Energy Premium'."""
    base = str(board.box_name).replace("_", " ").strip().title()
    sub = str(board.box_sub_type_name or "").strip()
    if sub and sub.lower() not in base.lower():
        return f"{base} {sub}".strip()
    return base


def node_type(node: Node) -> str:
    """Return the node type as a plain string."""
    return str(node.general.node_type)


def efficiency(temps: VentilationTemperatureInfo | None) -> float | None:
    """Supply-side heat recovery efficiency in percent, when it can be computed."""
    if temps is None:
        return None
    oda, sup, eta = temps.temp_oda, temps.temp_sup, temps.temp_eta
    if oda is None or sup is None or eta is None:
        return None
    delta = eta - oda
    if delta < 5:  # too small a difference gives meaningless numbers
        return None
    return round(max(0.0, min(100.0, (sup - oda) / delta * 100)), 1)


class DucoPlusCoordinator(DataUpdateCoordinator[DucoPlusData]):
    """Polls the box and owns the write path (incl. timed boosts)."""

    config_entry: DucoPlusConfigEntry
    board_info: BoardInfo

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: DucoPlusConfigEntry,
        client: DucoClient,
    ) -> None:
        interval = config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
            always_update=False,
        )
        self.client = client
        self._lock = asyncio.Lock()
        self._node_names: dict[int, str] = {}
        self._node_states: dict[int, list[str]] = {}
        self._identify_nodes: set[int] = set()
        self._actions_at: datetime | None = None
        self._writes_at: datetime | None = None
        self._writes_remaining: int | None = None
        self._bypass_supported = True
        self._bypass_checked_at: datetime | None = None
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{config_entry.entry_id}.boost"
        )
        # node_id -> {"end": iso str, "state": str, "restore": str}
        self.boosts: dict[int, dict[str, str]] = {}
        self._boost_unsubs: dict[int, CALLBACK_TYPE] = {}
        self._last_filter_notice: str | None = None
        self.push_listeners: list[Callable[[], None]] = []

    # ------------------------------------------------------------------ options
    @property
    def filter_warn_days(self) -> int:
        return int(
            self.config_entry.options.get(CONF_FILTER_WARN_DAYS, DEFAULT_FILTER_WARN_DAYS)
        )

    @property
    def default_boost_minutes(self) -> int:
        return int(self.config_entry.options.get(CONF_BOOST_MINUTES, DEFAULT_BOOST_MINUTES))

    # -------------------------------------------------------------------- setup
    async def _async_setup(self) -> None:
        try:
            self.board_info = await self.client.async_get_board_info()
        except DucoConnectionError as err:
            raise UpdateFailed(f"Cannot connect to Duco box: {err}") from err
        except (DucoError, KeyError, TypeError) as err:
            raise ConfigEntryError(f"Unexpected answer from Duco box: {err}") from err

        await self._async_load_node_names()
        await self._async_restore_boosts()

    async def _async_load_node_names(self) -> None:
        try:
            configs = await self.client.async_get_node_configs(parameter="Name")
        except DucoError as err:
            _LOGGER.debug("Could not fetch node names: %s", err)
            return
        names: dict[int, str] = {}
        for item in getattr(configs, "nodes", []):
            name = getattr(getattr(item, "name", None), "value", None)
            if name:
                names[item.node_id] = str(name)
        self._node_names = names

    # --------------------------------------------------------------------- poll
    async def _async_update_data(self) -> DucoPlusData:
        async with self._lock:
            data = await self._async_fetch()
        self._async_reconcile_boosts(data)
        self._async_check_filter(data)
        return data

    async def _async_fetch(self) -> DucoPlusData:
        now = dt_util.utcnow()
        try:
            nodes_list = await self.client.async_get_nodes()
        except DucoConnectionError as err:
            raise UpdateFailed(f"Cannot connect to Duco box: {err}") from err
        except DucoError as err:
            raise UpdateFailed(f"Duco API error: {err}") from err

        nodes = {n.node_id: n for n in nodes_list}

        # Slow-changing: advertised ventilation states per node.
        if self._actions_at is None or now - self._actions_at > ACTIONS_REFRESH:
            await self._async_refresh_actions(now)

        rssi: int | None = None
        filter_days: int | None = None
        temps: VentilationTemperatureInfo | None = None
        diag: dict[str, str] = {}
        try:
            overview = await self.client.async_get_info_overview()
        except DucoError as err:
            _LOGGER.debug("Info overview failed: %s", err)
            previous = self.data
            if previous is not None:
                rssi = previous.rssi_wifi
                filter_days = previous.time_filter_remain
                temps = previous.temperatures
                diag = previous.diagnostics
        else:
            rssi = overview.rssi_wifi
            filter_days = overview.time_filter_remain
            temps = overview.ventilation_temperatures
            diag = {
                d.component: str(getattr(d.status, "value", d.raw_status))
                for d in overview.diagnostic_subsystems
            }
            if temps is not None and all(
                v is None
                for v in (temps.temp_oda, temps.temp_sup, temps.temp_eta, temps.temp_eha)
            ):
                temps = None

        bypass: dict[int, BypassSupplyTemperatureTarget] = {}
        if self._bypass_supported or (
            self._bypass_checked_at is None or now - self._bypass_checked_at > BYPASS_RECHECK
        ):
            self._bypass_checked_at = now
            try:
                bypass = await self.client.async_get_bypass_supply_temperature_targets()
            except DucoConnectionError as err:
                raise UpdateFailed(f"Cannot connect to Duco box: {err}") from err
            except DucoError as err:
                _LOGGER.debug("Bypass targets unavailable: %s", err)
                bypass = {}
            self._bypass_supported = bool(bypass)

        if self._writes_at is None or now - self._writes_at > WRITES_REFRESH:
            await self._async_refresh_writes(now)

        # Apply configured names.
        if self._node_names:
            for node_id, node in nodes.items():
                custom = self._node_names.get(node_id)
                if custom and custom != str(node.general.name):
                    nodes[node_id] = _renamed(node, custom)

        return DucoPlusData(
            nodes=nodes,
            node_states=dict(self._node_states),
            identify_nodes=set(self._identify_nodes),
            diagnostics=diag,
            rssi_wifi=rssi,
            time_filter_remain=filter_days,
            temperatures=temps,
            bypass=bypass,
            writes_remaining=self._writes_remaining,
        )

    async def _async_refresh_actions(self, now: datetime) -> None:
        try:
            actions = await self.client.async_get_node_actions()
        except DucoError as err:
            _LOGGER.debug("Could not fetch node actions: %s", err)
            self._actions_at = now - ACTIONS_REFRESH + timedelta(minutes=2)
            return
        states: dict[int, list[str]] = {}
        identify: set[int] = set()
        for node_actions in actions.nodes:
            for item in node_actions.actions:
                name = str(item.action)
                if name == KnownActionName.SET_VENTILATION_STATE.value:
                    states[node_actions.node_id] = [str(v) for v in item.enum_values]
                elif name == KnownActionName.SET_IDENTIFY.value:
                    identify.add(node_actions.node_id)
        self._node_states = states
        self._identify_nodes = identify
        self._actions_at = now

    async def _async_refresh_writes(self, now: datetime) -> None:
        try:
            self._writes_remaining = await self.client.async_get_write_requests_remaining()
        except (DucoError, KeyError, TypeError, ValueError) as err:
            _LOGGER.debug("Could not read write budget: %s", err)
        self._writes_at = now

    # -------------------------------------------------------------- write path
    @property
    def box_node_id(self) -> int | None:
        """Id of the main box node (BOX)."""
        if self.data is None:
            return None
        for node_id, node in self.data.nodes.items():
            if node_type(node) in BOX_TYPES:
                return node_id
        return None

    def options_for(self, node_id: int) -> list[str]:
        return list(self.data.node_states.get(node_id, [])) if self.data else []

    async def _async_write_state(self, node_id: int, state: str) -> None:
        """Raw write + targeted read-back. Raises HomeAssistantError."""
        async with self._lock:
            try:
                await self.client.async_set_ventilation_state(node_id, state)
            except DucoWriteLimitError as err:
                raise HomeAssistantError(
                    "The Duco box has used up its daily write budget (200/day). "
                    "Try again after midnight."
                ) from err
            except DucoActionError as err:
                raise HomeAssistantError(f"Duco refused state {state}: {err}") from err
            except DucoError as err:
                raise HomeAssistantError(f"Could not set Duco state: {err}") from err
            await self._async_readback(node_id)
            self._writes_at = None  # re-read budget on next poll

    async def _async_readback(self, node_id: int) -> None:
        try:
            node = await self.client.async_get_node_info(node_id)
        except DucoError as err:
            _LOGGER.debug("Read-back failed: %s", err)
            return
        if self.data is None:
            return
        current = self.data.nodes.get(node_id)
        if current is not None and str(current.general.name) != str(node.general.name):
            node = _renamed(node, str(current.general.name))
        data = replace(self.data, nodes={**self.data.nodes, node_id: node})
        self._async_reconcile_boosts(data)
        self.async_set_updated_data(data)

    async def async_set_state(self, node_id: int, state: str, *, keep_boost: bool = False) -> None:
        """Set a raw ventilation state code (AUTO, MAN2, CNT1, EMPT, ...)."""
        if not keep_boost:
            self._clear_boost(node_id)
            await self._async_save_boosts()
        await self._async_write_state(node_id, state)

    async def async_set_level(
        self, node_id: int, level: str | int, minutes: int | None = None
    ) -> None:
        """Set auto / away / low / medium / high, optionally for a limited time."""
        key = str(level).lower()
        if key not in LEVEL_NAMES:
            raise HomeAssistantError(f"Unknown level: {level}")
        target = LEVEL_NAMES[key]
        options = self.options_for(node_id)
        state = target if isinstance(target, str) else pick_state_for_level(target, options)

        if minutes and state != STATE_AUTO:
            await self.async_boost(node_id, state, minutes)
        else:
            await self.async_set_state(node_id, state)

    async def async_set_percentage(self, node_id: int, percentage: int) -> None:
        """Map 0..100 to the box's fixed speeds."""
        if percentage <= 0:
            options = self.options_for(node_id)
            if not options or STATE_EMPTY in options:
                await self.async_set_state(node_id, STATE_EMPTY)
                return
            percentage = 1
        level = 1 if percentage <= 33 else 2 if percentage <= 66 else 3
        await self.async_set_level(node_id, level)

    async def async_boost(self, node_id: int, state: str, minutes: int) -> None:
        """Hold `state` for `minutes`, then return to AUTO (two writes in total)."""
        end = dt_util.utcnow() + timedelta(minutes=minutes)
        await self.async_set_state(node_id, state)
        self.boosts[node_id] = {"end": end.isoformat(), "state": state, "restore": STATE_AUTO}
        self._schedule_boost(node_id)
        await self._async_save_boosts()
        self.async_update_listeners()

    async def async_cancel_boost(self, node_id: int, *, restore: bool = True) -> None:
        info = self.boosts.get(node_id)
        self._clear_boost(node_id)
        await self._async_save_boosts()
        if restore and info:
            await self._async_write_state(node_id, info.get("restore", STATE_AUTO))
        self.async_update_listeners()

    async def async_set_identify(self, node_id: int, identify: bool) -> None:
        async with self._lock:
            try:
                await self.client.async_set_node_identify(node_id, identify)
            except DucoWriteLimitError as err:
                raise HomeAssistantError("Duco write budget exhausted") from err
            except DucoError as err:
                raise HomeAssistantError(f"Could not set identify: {err}") from err
            await self._async_readback(node_id)

    async def async_set_bypass(self, zone_id: int, value: float) -> None:
        async with self._lock:
            target = self.data.bypass.get(zone_id) if self.data else None
            if target is None:
                raise HomeAssistantError(f"Bypass zone {zone_id} not available")
            try:
                await self.client.async_set_bypass_supply_temperature_target(
                    zone_id, value, target=target
                )
            except DucoWriteLimitError as err:
                raise HomeAssistantError("Duco write budget exhausted") from err
            except (DucoError, ValueError) as err:
                raise HomeAssistantError(f"Could not set bypass target: {err}") from err
            self._writes_at = None
        await self.async_request_refresh()

    # ------------------------------------------------------------------- boost
    def _clear_boost(self, node_id: int) -> None:
        self.boosts.pop(node_id, None)
        if unsub := self._boost_unsubs.pop(node_id, None):
            unsub()

    def boost_end(self, node_id: int) -> datetime | None:
        info = self.boosts.get(node_id)
        return dt_util.parse_datetime(info["end"]) if info else None

    def _schedule_boost(self, node_id: int) -> None:
        if unsub := self._boost_unsubs.pop(node_id, None):
            unsub()
        end = self.boost_end(node_id)
        if end is None:
            return

        async def _finish(_now: datetime) -> None:
            self._boost_unsubs.pop(node_id, None)
            await self._async_finish_boost(node_id)

        self._boost_unsubs[node_id] = async_track_point_in_utc_time(self.hass, _finish, end)

    async def _async_finish_boost(self, node_id: int) -> None:
        info = self.boosts.get(node_id)
        if not info:
            return
        self.boosts.pop(node_id, None)
        await self._async_save_boosts()
        node = self.data.nodes.get(node_id) if self.data else None
        current = str(node.ventilation.state) if node and node.ventilation else None
        # Only revert when nobody changed the state in the meantime.
        if current in (None, info["state"]):
            try:
                await self._async_write_state(node_id, info.get("restore", STATE_AUTO))
            except HomeAssistantError as err:
                _LOGGER.warning("Could not end boost on node %s: %s", node_id, err)
        self.async_update_listeners()

    @callback
    def _async_reconcile_boosts(self, data: DucoPlusData) -> None:
        """Drop boost records when the box state was changed from elsewhere."""
        changed = False
        for node_id, info in list(self.boosts.items()):
            node = data.nodes.get(node_id)
            if node is None or node.ventilation is None:
                continue
            if str(node.ventilation.state) != info["state"]:
                _LOGGER.debug("Boost on node %s dropped (state changed externally)", node_id)
                self._clear_boost(node_id)
                changed = True
        if changed:
            self.hass.async_create_task(self._async_save_boosts())

    async def _async_save_boosts(self) -> None:
        await self._store.async_save({"boosts": {str(k): v for k, v in self.boosts.items()}})

    async def _async_restore_boosts(self) -> None:
        stored = await self._store.async_load() or {}
        for key, info in (stored.get("boosts") or {}).items():
            self.boosts[int(key)] = info
        now = dt_util.utcnow()
        for node_id in list(self.boosts):
            end = self.boost_end(node_id)
            if end is None:
                self.boosts.pop(node_id, None)
            elif end <= now:
                # Boost expired while HA was down — end it as soon as data is in.
                self.config_entry.async_create_background_task(
                    self.hass, self._async_finish_boost(node_id), "duco_plus_finish_boost"
                )
            else:
                self._schedule_boost(node_id)

    @callback
    def async_shutdown_boosts(self) -> None:
        for unsub in self._boost_unsubs.values():
            unsub()
        self._boost_unsubs.clear()

    # ------------------------------------------------------------ filter notice
    @callback
    def _async_check_filter(self, data: DucoPlusData) -> None:
        days = data.time_filter_remain
        if days is None or days > self.filter_warn_days:
            return
        today = dt_util.now().date().isoformat()
        if self._last_filter_notice == today:
            return
        self._last_filter_notice = today
        persistent_notification.async_create(
            self.hass,
            f"Duco filter: {days} days remaining / dagar kvar. Order a new filter.",
            title="Duco Plus",
            notification_id=f"{DOMAIN}_filter_{self.config_entry.entry_id}",
        )

    # -------------------------------------------------------------- push (ws)
    @callback
    def async_update_listeners(self) -> None:  # type: ignore[override]
        super().async_update_listeners()
        for cb in list(self.push_listeners):
            cb()


def _renamed(node: Node, name: str) -> Node:
    """Return a copy of ``node`` with another display name."""
    from duco_connectivity.models import NodeName

    return replace(node, general=replace(node.general, name=NodeName(name)))


# ----------------------------------------------------------------- snapshot
def build_snapshot(coordinator: DucoPlusCoordinator) -> dict[str, Any]:
    """Everything the dashboard needs, as JSON-serialisable data."""
    entry = coordinator.config_entry
    data = coordinator.data
    board = coordinator.board_info
    snap: dict[str, Any] = {
        "entry_id": entry.entry_id,
        "title": entry.title,
        "host": entry.data.get("host"),
        "connected": bool(coordinator.last_update_success and data is not None),
        "model": model_name(board),
        "box_name": str(board.box_name),
        "serial": str(board.serial_duco_box),
        "sw_version": str(board.software_version) if board.software_version else None,
        "now": dt_util.utcnow().timestamp(),
        "filter_warn_days": coordinator.filter_warn_days,
        "default_boost_minutes": coordinator.default_boost_minutes,
        "box": None,
        "nodes": [],
        "sensors": [],
        "temps": None,
        "filter_days": None,
        "rssi": None,
        "writes_remaining": None,
        "diagnostics": {},
        "bypass": [],
    }
    if data is None:
        return snap

    snap["filter_days"] = data.time_filter_remain
    snap["rssi"] = data.rssi_wifi
    snap["writes_remaining"] = data.writes_remaining
    snap["diagnostics"] = dict(data.diagnostics)

    temps = data.temperatures
    if temps is not None:
        snap["temps"] = {
            "outdoor": temps.temp_oda,
            "supply": temps.temp_sup,
            "extract": temps.temp_eta,
            "exhaust": temps.temp_eha,
            "efficiency": efficiency(temps),
        }
    snap["bypass"] = [
        {
            "zone": zid,
            "value": t.value,
            "min": t.minimum,
            "max": t.maximum,
            "step": t.increment,
        }
        for zid, t in sorted(data.bypass.items())
    ]

    for node_id, node in sorted(data.nodes.items()):
        ntype = node_type(node)
        vent = node.ventilation
        entry_dict: dict[str, Any] = {
            "node_id": node_id,
            "name": str(node.general.name) or f"Node {node_id}",
            "type": ntype,
            "state": str(vent.state) if vent else None,
            "mode": str(vent.mode) if vent else None,
            "level": percentage_for_state(
                str(vent.state) if vent else None,
                int(vent.flow_lvl_tgt) if vent and vent.flow_lvl_tgt is not None else None,
            )
            if vent
            else None,
            "auto": state_is_auto(str(vent.state)) if vent else None,
            "remain": int(vent.time_state_remain) if vent else None,
            "end": int(vent.time_state_end) if vent else None,
            "options": data.node_states.get(node_id, []),
            "can_identify": node_id in data.identify_nodes,
            "identify": bool(int(node.general.identify)) if node.general.identify is not None else False,
        }
        boost_end = coordinator.boost_end(node_id)
        if boost_end is not None:
            entry_dict["boost"] = {
                "end": boost_end.timestamp(),
                "state": coordinator.boosts[node_id]["state"],
            }
        else:
            entry_dict["boost"] = None

        if ntype in BOX_TYPES and snap["box"] is None:
            snap["box"] = entry_dict
        elif entry_dict["options"] or ntype in VALVE_TYPES:
            snap["nodes"].append(entry_dict)

        sensor = node.sensor
        if sensor is not None and any(
            getattr(sensor, key, None) is not None
            for key in ("co2", "rh", "iaq_co2", "iaq_rh", "temp")
        ):
            snap["sensors"].append(
                {
                    "node_id": node_id,
                    "name": entry_dict["name"],
                    "type": ntype,
                    "co2": _num(sensor.co2),
                    "iaq_co2": _num(sensor.iaq_co2),
                    "rh": _num(sensor.rh),
                    "iaq_rh": _num(sensor.iaq_rh),
                    "temp": _num(sensor.temp),
                }
            )
    return snap


def _num(value: Any) -> float | int | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() and not isinstance(value, float) else number
