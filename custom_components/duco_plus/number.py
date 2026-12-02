"""Number platform: bypass supply-temperature targets (heat-recovery boxes only)."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import DucoPlusConfigEntry, DucoPlusCoordinator
from .entity import DucoPlusEntity, async_add_dynamic

PARALLEL_UPDATES = 1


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
        for zone in sorted(coordinator.data.bypass):
            entity = DucoPlusBypassTarget(coordinator, box, zone)
            if entity.unique_id not in known:
                out.append(entity)
        return out

    async_add_dynamic(coordinator, async_add_entities, entry, build)


class DucoPlusBypassTarget(DucoPlusEntity, NumberEntity):
    """Bypass supply target for one zone."""

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: DucoPlusCoordinator, node_id: int, zone: int) -> None:
        super().__init__(coordinator, node_id, f"bypass_target_{zone}")
        self._zone = zone
        self._attr_name = f"Bypass supply target zone {zone}"

    @property
    def _target(self):
        return self.coordinator.data.bypass.get(self._zone)

    @property
    def native_value(self) -> float | None:
        t = self._target
        return t.value if t else None

    @property
    def native_min_value(self) -> float:
        t = self._target
        return t.minimum if t else 0

    @property
    def native_max_value(self) -> float:
        t = self._target
        return t.maximum if t else 40

    @property
    def native_step(self) -> float:
        t = self._target
        return t.increment if t else 0.5

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_bypass(self._zone, value)
