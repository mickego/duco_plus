"""Fan platform: speed control for the box."""

from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import STATE_AUTO, percentage_for_state, state_is_auto
from .coordinator import BOX_TYPES, DucoPlusConfigEntry, DucoPlusCoordinator, node_type
from .entity import DucoPlusEntity, async_add_dynamic

PARALLEL_UPDATES = 1
PRESET_AUTO = "auto"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DucoPlusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data

    def build(known: set[str]) -> list[DucoPlusEntity]:
        out: list[DucoPlusEntity] = []
        for node_id, node in coordinator.data.nodes.items():
            if node_type(node) in BOX_TYPES and node.ventilation is not None:
                entity = DucoPlusFan(coordinator, node_id)
                if entity.unique_id not in known:
                    out.append(entity)
        return out

    async_add_dynamic(coordinator, async_add_entities, entry, build)


class DucoPlusFan(DucoPlusEntity, FanEntity):
    """The ventilation box as a three-speed fan with an automatic preset."""

    _attr_translation_key = "ventilation"
    _attr_name = None
    _attr_speed_count = 3
    _attr_preset_modes = [PRESET_AUTO]
    _attr_supported_features = (
        FanEntityFeature.SET_SPEED | FanEntityFeature.PRESET_MODE | FanEntityFeature.TURN_ON
    )

    def __init__(self, coordinator: DucoPlusCoordinator, node_id: int) -> None:
        super().__init__(coordinator, node_id, "fan")

    @property
    def is_on(self) -> bool:
        return True

    @property
    def percentage(self) -> int | None:
        node = self.node
        if node is None or node.ventilation is None:
            return None
        v = node.ventilation
        return percentage_for_state(
            str(v.state), int(v.flow_lvl_tgt) if v.flow_lvl_tgt is not None else None
        )

    @property
    def preset_mode(self) -> str | None:
        node = self.node
        if node is None or node.ventilation is None:
            return None
        return PRESET_AUTO if state_is_auto(str(node.ventilation.state)) else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        node = self.node
        attrs: dict[str, Any] = {}
        if node and node.ventilation:
            attrs["ventilation_state"] = str(node.ventilation.state)
            attrs["mode"] = str(node.ventilation.mode)
        if end := self.coordinator.boost_end(self._node_id):
            attrs["boost_ends"] = end.isoformat()
        return attrs

    async def async_set_percentage(self, percentage: int) -> None:
        await self.coordinator.async_set_percentage(self._node_id, percentage)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        await self.coordinator.async_set_state(self._node_id, STATE_AUTO)

    async def async_turn_on(
        self, percentage: int | None = None, preset_mode: str | None = None, **kwargs: Any
    ) -> None:
        if percentage:
            await self.coordinator.async_set_percentage(self._node_id, percentage)
        else:
            await self.coordinator.async_set_state(self._node_id, STATE_AUTO)
