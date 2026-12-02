"""Binary sensors: problem flags from the box diagnostics + filter reminder."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import DucoPlusConfigEntry, DucoPlusCoordinator
from .entity import DucoPlusEntity, async_add_dynamic

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DucoPlusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data

    def build(known: set[str]) -> list[DucoPlusEntity]:
        box = coordinator.box_node_id
        if box is None:
            return []
        out: list[DucoPlusEntity] = []
        for component in sorted(coordinator.data.diagnostics):
            entity = DucoPlusProblem(coordinator, box, component)
            if entity.unique_id not in known:
                out.append(entity)
        if coordinator.data.time_filter_remain is not None:
            entity = DucoPlusFilterDue(coordinator, box)
            if entity.unique_id not in known:
                out.append(entity)
        return out

    async_add_dynamic(coordinator, async_add_entities, entry, build)


class DucoPlusProblem(DucoPlusEntity, BinarySensorEntity):
    """On when a diagnostic subsystem reports an error."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: DucoPlusCoordinator, node_id: int, component: str) -> None:
        super().__init__(coordinator, node_id, f"problem_{component.lower()}")
        self._component = component
        self._attr_name = f"{component} problem"

    @property
    def is_on(self) -> bool | None:
        status = self.coordinator.data.diagnostics.get(self._component)
        if status is None:
            return None
        return status == "error"

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        return {"status": self.coordinator.data.diagnostics.get(self._component, "unknown")}


class DucoPlusFilterDue(DucoPlusEntity, BinarySensorEntity):
    """On when the filter has fewer days left than the configured warning limit."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "filter_due"

    def __init__(self, coordinator: DucoPlusCoordinator, node_id: int) -> None:
        super().__init__(coordinator, node_id, "filter_due")

    @property
    def is_on(self) -> bool | None:
        days = self.coordinator.data.time_filter_remain
        if days is None:
            return None
        return days <= self.coordinator.filter_warn_days
