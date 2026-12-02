"""Select platform: pick any ventilation state the node advertises."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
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
        out: list[DucoPlusEntity] = []
        for node_id, node in coordinator.data.nodes.items():
            if node.ventilation is None or not coordinator.data.node_states.get(node_id):
                continue
            entity = DucoPlusStateSelect(coordinator, node_id)
            if entity.unique_id not in known:
                out.append(entity)
        return out

    async_add_dynamic(coordinator, async_add_entities, entry, build)


class DucoPlusStateSelect(DucoPlusEntity, SelectEntity):
    """Ventilation state of one node."""

    _attr_translation_key = "ventilation_state"

    def __init__(self, coordinator: DucoPlusCoordinator, node_id: int) -> None:
        super().__init__(coordinator, node_id, "state_select")

    @property
    def options(self) -> list[str]:
        return self.coordinator.options_for(self._node_id)

    @property
    def current_option(self) -> str | None:
        node = self.node
        if node is None or node.ventilation is None:
            return None
        state = str(node.ventilation.state)
        return state if state in self.options else None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_state(self._node_id, option)
