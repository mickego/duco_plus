"""Sensor platform."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    CONCENTRATION_PARTS_PER_MILLION,
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import (
    BOX_TYPES,
    DucoPlusConfigEntry,
    DucoPlusCoordinator,
    efficiency,
    node_type,
)
from .entity import DucoPlusEntity, async_add_dynamic

PARALLEL_UPDATES = 0

Getter = Callable[[DucoPlusCoordinator, int], Any]


@dataclass(frozen=True, kw_only=True)
class DucoPlusSensorDescription(SensorEntityDescription):
    """Sensor with a value getter. ``value_fn`` returning None hides it (until a value exists)."""

    value_fn: Getter
    box_only: bool = False
    sensor_node_only: bool = False


def _vent(c: DucoPlusCoordinator, nid: int):
    node = c.data.nodes.get(nid)
    return node.ventilation if node else None


def _sens(c: DucoPlusCoordinator, nid: int):
    node = c.data.nodes.get(nid)
    return node.sensor if node else None


def _temps(c: DucoPlusCoordinator, attr: str):
    t = c.data.temperatures
    return getattr(t, attr) if t is not None else None


def _timestamp(value: int | None) -> datetime | None:
    if not value or value < 1_000_000_000:  # 0 / small = "no end time"
        return None
    return dt_util.utc_from_timestamp(value)


def _temp_desc(key: str, attr: str) -> DucoPlusSensorDescription:
    return DucoPlusSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        box_only=True,
        value_fn=lambda c, n, a=attr: _temps(c, a),
    )


DESCRIPTIONS: tuple[DucoPlusSensorDescription, ...] = (
    _temp_desc("outdoor_temperature", "temp_oda"),
    _temp_desc("supply_temperature", "temp_sup"),
    _temp_desc("extract_temperature", "temp_eta"),
    _temp_desc("exhaust_temperature", "temp_eha"),
    DucoPlusSensorDescription(
        key="heat_recovery_efficiency",
        translation_key="heat_recovery_efficiency",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        box_only=True,
        value_fn=lambda c, n: efficiency(c.data.temperatures),
    ),
    DucoPlusSensorDescription(
        key="flow_level",
        translation_key="flow_level",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        box_only=True,
        value_fn=lambda c, n: (
            int(v.flow_lvl_tgt) if (v := _vent(c, n)) and v.flow_lvl_tgt is not None else None
        ),
    ),
    DucoPlusSensorDescription(
        key="ventilation_state",
        translation_key="ventilation_state",
        box_only=True,
        value_fn=lambda c, n: str(v.state) if (v := _vent(c, n)) else None,
    ),
    DucoPlusSensorDescription(
        key="state_remaining",
        translation_key="state_remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.MINUTES,
        box_only=True,
        value_fn=lambda c, n: (
            int(v.time_state_remain) if (v := _vent(c, n)) is not None else None
        ),
    ),
    DucoPlusSensorDescription(
        key="state_end",
        translation_key="state_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        box_only=True,
        value_fn=lambda c, n: _timestamp(int(v.time_state_end)) if (v := _vent(c, n)) else None,
    ),
    DucoPlusSensorDescription(
        key="boost_end",
        translation_key="boost_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        box_only=True,
        value_fn=lambda c, n: c.boost_end(n),
    ),
    DucoPlusSensorDescription(
        key="filter_remaining",
        translation_key="filter_remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.DAYS,
        state_class=SensorStateClass.MEASUREMENT,
        box_only=True,
        value_fn=lambda c, n: c.data.time_filter_remain,
    ),
    DucoPlusSensorDescription(
        key="writes_remaining",
        translation_key="writes_remaining",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        box_only=True,
        value_fn=lambda c, n: c.data.writes_remaining,
    ),
    DucoPlusSensorDescription(
        key="wifi_signal",
        translation_key="wifi_signal",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        box_only=True,
        value_fn=lambda c, n: c.data.rssi_wifi,
    ),
    # --- sensor nodes (wall units / room sensors)
    DucoPlusSensorDescription(
        key="co2",
        translation_key="co2",
        device_class=SensorDeviceClass.CO2,
        native_unit_of_measurement=CONCENTRATION_PARTS_PER_MILLION,
        state_class=SensorStateClass.MEASUREMENT,
        sensor_node_only=True,
        value_fn=lambda c, n: s.co2 if (s := _sens(c, n)) else None,
    ),
    DucoPlusSensorDescription(
        key="iaq_co2",
        translation_key="iaq_co2",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        sensor_node_only=True,
        value_fn=lambda c, n: s.iaq_co2 if (s := _sens(c, n)) else None,
    ),
    DucoPlusSensorDescription(
        key="humidity",
        translation_key="humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        sensor_node_only=True,
        value_fn=lambda c, n: s.rh if (s := _sens(c, n)) else None,
    ),
    DucoPlusSensorDescription(
        key="iaq_rh",
        translation_key="iaq_rh",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        sensor_node_only=True,
        value_fn=lambda c, n: s.iaq_rh if (s := _sens(c, n)) else None,
    ),
    DucoPlusSensorDescription(
        key="room_temperature",
        translation_key="room_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        sensor_node_only=True,
        value_fn=lambda c, n: s.temp if (s := _sens(c, n)) else None,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DucoPlusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data

    def build(known: set[str]) -> list[DucoPlusEntity]:
        out: list[DucoPlusEntity] = []
        for node_id, node in coordinator.data.nodes.items():
            is_box = node_type(node) in BOX_TYPES
            for desc in DESCRIPTIONS:
                if desc.box_only and not is_box:
                    continue
                if desc.sensor_node_only and (is_box or node.sensor is None):
                    continue
                # Only create entities for values this box actually reports.
                # boost_end is always created (it is ours, not the box's).
                if desc.key != "boost_end" and desc.value_fn(coordinator, node_id) is None:
                    if desc.key not in ("state_end", "state_remaining"):
                        continue
                    if _vent(coordinator, node_id) is None:
                        continue
                entity = DucoPlusSensor(coordinator, node_id, desc)
                if entity.unique_id not in known:
                    out.append(entity)
        return out

    async_add_dynamic(coordinator, async_add_entities, entry, build)


class DucoPlusSensor(DucoPlusEntity, SensorEntity):
    """Generic Duco Plus sensor."""

    entity_description: DucoPlusSensorDescription

    def __init__(
        self,
        coordinator: DucoPlusCoordinator,
        node_id: int,
        description: DucoPlusSensorDescription,
    ) -> None:
        super().__init__(coordinator, node_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator, self._node_id)
