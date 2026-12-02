"""Shared entity base for Duco Plus."""

from __future__ import annotations

from collections.abc import Callable

from duco_connectivity.models import Node

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import BOX_TYPES, DucoPlusCoordinator, model_name, node_type


class DucoPlusEntity(CoordinatorEntity[DucoPlusCoordinator]):
    """Base class: one entity bound to one node (or the box itself)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: DucoPlusCoordinator, node_id: int, key: str) -> None:
        super().__init__(coordinator)
        self._node_id = node_id
        self._attr_unique_id = f"{coordinator.board_info.serial_duco_box}_{node_id}_{key}"
        self._attr_device_info = _device_info(coordinator, node_id)

    @property
    def node(self) -> Node | None:
        data = self.coordinator.data
        return data.nodes.get(self._node_id) if data else None

    @property
    def available(self) -> bool:
        return super().available and self.node is not None


def _device_info(coordinator: DucoPlusCoordinator, node_id: int) -> DeviceInfo:
    board = coordinator.board_info
    serial = str(board.serial_duco_box)
    node = coordinator.data.nodes.get(node_id) if coordinator.data else None
    if node is not None and node_type(node) not in BOX_TYPES:
        return DeviceInfo(
            identifiers={(DOMAIN, f"{serial}_{node_id}")},
            name=str(node.general.name) or f"Node {node_id}",
            manufacturer="Duco",
            model=node_type(node),
            via_device=(DOMAIN, serial),
        )
    model = model_name(board)
    return DeviceInfo(
        identifiers={(DOMAIN, serial)},
        name=f"Duco {model}",
        manufacturer="Duco",
        model=model,
        serial_number=serial,
        sw_version=str(board.software_version) if board.software_version else None,
        configuration_url=f"http://{coordinator.config_entry.data['host']}",
    )


@callback
def async_add_dynamic(
    coordinator: DucoPlusCoordinator,
    async_add_entities: AddConfigEntryEntitiesCallback,
    entry,
    build: Callable[[set[str]], list[DucoPlusEntity]],
) -> None:
    """Call ``build(known_unique_ids)`` now and after every poll to pick up new nodes."""
    known: set[str] = set()

    @callback
    def _check() -> None:
        new = build(known)
        if new:
            known.update(e.unique_id for e in new if e.unique_id)
            async_add_entities(new)

    _check()
    entry.async_on_unload(coordinator.async_add_listener(_check))
