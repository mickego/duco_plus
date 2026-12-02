"""Switch platform: identify (blink) a node."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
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
        for node_id in sorted(coordinator.data.identify_nodes):
            if node_id not in coordinator.data.nodes:
                continue
            entity = DucoPlusIdentify(coordinator, node_id)
            if entity.unique_id not in known:
                out.append(entity)
        return out

    async_add_dynamic(coordinator, async_add_entities, entry, build)


class DucoPlusIdentify(DucoPlusEntity, SwitchEntity):
    """Makes the node's LED blink so it can be found physically."""

    _attr_translation_key = "identify"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:led-on"

    def __init__(self, coordinator: DucoPlusCoordinator, node_id: int) -> None:
        super().__init__(coordinator, node_id, "identify")

    @property
    def is_on(self) -> bool | None:
        node = self.node
        if node is None:
            return None
        return bool(int(node.general.identify))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_identify(self._node_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_identify(self._node_id, False)
