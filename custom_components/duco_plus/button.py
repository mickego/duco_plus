"""Buttons: Auto, quick boost, and cancel boost."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import STATE_AUTO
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
        if box is None or coordinator.data.nodes[box].ventilation is None:
            return []
        entities: list[DucoPlusEntity] = [
            DucoPlusAutoButton(coordinator, box),
            DucoPlusBoostButton(coordinator, box),
            DucoPlusCancelBoostButton(coordinator, box),
        ]
        return [e for e in entities if e.unique_id not in known]

    async_add_dynamic(coordinator, async_add_entities, entry, build)


class DucoPlusAutoButton(DucoPlusEntity, ButtonEntity):
    """Return to automatic ventilation."""

    _attr_translation_key = "auto"
    _attr_icon = "mdi:fan-auto"

    def __init__(self, coordinator: DucoPlusCoordinator, node_id: int) -> None:
        super().__init__(coordinator, node_id, "btn_auto")

    async def async_press(self) -> None:
        await self.coordinator.async_set_state(self._node_id, STATE_AUTO)


class DucoPlusBoostButton(DucoPlusEntity, ButtonEntity):
    """Run at high speed for the configured number of minutes, then back to auto."""

    _attr_translation_key = "boost"
    _attr_icon = "mdi:fan-plus"

    def __init__(self, coordinator: DucoPlusCoordinator, node_id: int) -> None:
        super().__init__(coordinator, node_id, "btn_boost")

    async def async_press(self) -> None:
        await self.coordinator.async_set_level(
            self._node_id, "high", self.coordinator.default_boost_minutes
        )


class DucoPlusCancelBoostButton(DucoPlusEntity, ButtonEntity):
    """End a running timed boost right away."""

    _attr_translation_key = "cancel_boost"
    _attr_icon = "mdi:fan-off"

    def __init__(self, coordinator: DucoPlusCoordinator, node_id: int) -> None:
        super().__init__(coordinator, node_id, "btn_cancel_boost")

    async def async_press(self) -> None:
        if self.coordinator.boost_end(self._node_id):
            await self.coordinator.async_cancel_boost(self._node_id)
        else:
            await self.coordinator.async_set_state(self._node_id, STATE_AUTO)
