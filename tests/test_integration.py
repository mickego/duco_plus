"""End-to-end tests against a fake Duco box (extract-only 'Silent' model)."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

DOMAIN = "duco_plus"


async def _setup(hass: HomeAssistant, entry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


def _entity(hass, domain: str, key: str) -> str:
    reg = er.async_get(hass)
    for e in reg.entities.values():
        if e.platform == DOMAIN and e.domain == domain and e.unique_id.endswith(f"_{key}"):
            return e.entity_id
    raise AssertionError(f"no {domain} entity with key {key}: " + ", ".join(
        f"{e.domain}:{e.unique_id}" for e in reg.entities.values()))


async def test_entities_created_for_silent_box(hass, entry, silent_box):
    await _setup(hass, entry)
    st = hass.states.get(_entity(hass, "fan", "fan"))
    assert st is not None
    assert st.attributes["percentage"] == 33
    assert st.attributes["preset_mode"] == "auto"

    # Silent has no heat recovery -> no temperature / efficiency / bypass entities
    reg = er.async_get(hass)
    keys = {e.unique_id.split("_", 2)[-1] for e in reg.entities.values() if e.platform == DOMAIN}
    assert "outdoor_temperature" not in keys
    assert "heat_recovery_efficiency" not in keys
    assert not any(k.startswith("bypass_target") for k in keys)

    # But filter, writes remaining, CO2 / humidity from the wall unit exist
    assert hass.states.get(_entity(hass, "sensor", "filter_remaining")).state == "9"
    assert hass.states.get(_entity(hass, "sensor", "writes_remaining")).state == "200"
    assert hass.states.get(_entity(hass, "sensor", "co2")).state == "742"
    assert float(hass.states.get(_entity(hass, "sensor", "humidity")).state) == 41.0
    # filter has 9 days left -> default warning limit is 14 days
    assert hass.states.get(_entity(hass, "binary_sensor", "filter_due")).state == "on"


async def test_fan_percentage_maps_to_manual_states(hass, entry, silent_box):
    await _setup(hass, entry)
    fan = _entity(hass, "fan", "fan")

    await hass.services.async_call(
        "fan", "set_percentage", {"entity_id": fan, "percentage": 100}, blocking=True
    )
    assert silent_box.write_log[-1] == (1, "MAN3")
    assert hass.states.get(fan).attributes["percentage"] == 100
    assert hass.states.get(fan).attributes["preset_mode"] is None

    await hass.services.async_call(
        "fan", "set_preset_mode", {"entity_id": fan, "preset_mode": "auto"}, blocking=True
    )
    assert silent_box.write_log[-1] == (1, "AUTO")
    assert hass.states.get(fan).attributes["preset_mode"] == "auto"


async def test_service_set_level_and_state_validation(hass, entry, silent_box):
    await _setup(hass, entry)
    await hass.services.async_call(DOMAIN, "set_level", {"level": "medium"}, blocking=True)
    assert silent_box.write_log[-1] == (1, "MAN2")

    await hass.services.async_call(DOMAIN, "set_level", {"level": "away"}, blocking=True)
    assert silent_box.write_log[-1] == (1, "EMPT")

    with pytest.raises(Exception, match="not offered"):
        await hass.services.async_call(DOMAIN, "set_state", {"state": "BOGUS"}, blocking=True)

    # addressing another node (wall unit) works too
    await hass.services.async_call(
        DOMAIN, "set_state", {"state": "MAN1", "node_id": 2}, blocking=True
    )
    assert silent_box.write_log[-1] == (2, "MAN1")


async def test_timed_boost_returns_to_auto(hass, entry, silent_box):
    await _setup(hass, entry)
    await hass.services.async_call(
        DOMAIN, "set_level", {"level": "high", "minutes": 30}, blocking=True
    )
    assert silent_box.write_log[-1] == (1, "MAN3")
    coordinator = entry.runtime_data
    assert coordinator.boost_end(1) is not None

    boost_sensor = _entity(hass, "sensor", "boost_end")
    assert hass.states.get(boost_sensor).state != "unknown"

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=31))
    await hass.async_block_till_done()
    assert silent_box.write_log[-1] == (1, "AUTO")
    assert coordinator.boost_end(1) is None


async def test_boost_cancelled_when_changed_elsewhere(hass, entry, silent_box):
    await _setup(hass, entry)
    await hass.services.async_call(
        DOMAIN, "set_level", {"level": "high", "minutes": 30}, blocking=True
    )
    coordinator = entry.runtime_data
    assert coordinator.boost_end(1) is not None

    # someone changes it in the Duco app
    silent_box.nodes[1]["Ventilation"]["State"] = {"Val": "MAN1"}
    await coordinator.async_refresh()
    assert coordinator.boost_end(1) is None

    before = len(silent_box.write_log)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=31))
    await hass.async_block_till_done()
    assert len(silent_box.write_log) == before  # no surprise revert


async def test_cancel_boost_service(hass, entry, silent_box):
    await _setup(hass, entry)
    await hass.services.async_call(
        DOMAIN, "set_level", {"level": "high", "minutes": 30}, blocking=True
    )
    await hass.services.async_call(DOMAIN, "cancel_boost", {}, blocking=True)
    assert silent_box.write_log[-1] == (1, "AUTO")
    assert entry.runtime_data.boost_end(1) is None


async def test_write_budget_exhausted_gives_clear_error(hass, entry, silent_box):
    await _setup(hass, entry)
    silent_box.writes_remaining = 0
    with pytest.raises(HomeAssistantError, match="write budget"):
        await hass.services.async_call(DOMAIN, "set_level", {"level": "low"}, blocking=True)


async def test_select_lists_advertised_states(hass, entry, silent_box):
    await _setup(hass, entry)
    select = _entity(hass, "select", "state_select")
    st = hass.states.get(select)
    assert "MAN2" in st.attributes["options"]
    assert st.state == "AUTO"
    await hass.services.async_call(
        "select", "select_option", {"entity_id": select, "option": "MAN2"}, blocking=True
    )
    assert silent_box.write_log[-1] == (1, "MAN2")


async def test_identify_switch(hass, entry, silent_box):
    await _setup(hass, entry)
    sw = _entity(hass, "switch", "identify")
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    assert hass.states.get(sw).state == "on"


async def test_snapshot_shape(hass, entry, silent_box):
    from custom_components.duco_plus.coordinator import build_snapshot

    await _setup(hass, entry)
    snap = build_snapshot(entry.runtime_data)
    assert snap["connected"] is True
    assert snap["box"]["state"] == "AUTO"
    assert snap["box"]["level"] == 33
    assert snap["box"]["auto"] is True
    assert snap["temps"] is None
    assert snap["filter_days"] == 9
    assert snap["writes_remaining"] == 200
    assert snap["sensors"][0]["co2"] == 742
    assert snap["sensors"][0]["rh"] == 41.0
    import json

    json.dumps(snap)  # must be serialisable


async def test_websocket_snapshot_and_subscribe(hass, hass_ws_client, entry, silent_box):
    await async_setup_component(hass, "websocket_api", {})
    await _setup(hass, entry)
    client = await hass_ws_client(hass)

    await client.send_json({"id": 1, "type": "duco_plus/snapshot"})
    msg = await client.receive_json()
    assert msg["success"]
    assert msg["result"]["boxes"][0]["box"]["state"] == "AUTO"

    await client.send_json({"id": 2, "type": "duco_plus/subscribe"})
    res = await client.receive_json()
    assert res["success"]
    first = await client.receive_json()
    assert first["event"]["boxes"][0]["box"]["level"] == 33

    await hass.services.async_call(DOMAIN, "set_level", {"level": "high"}, blocking=True)
    update = await client.receive_json()
    assert update["event"]["boxes"][0]["box"]["level"] == 100


async def test_unload_and_reload(hass, entry, silent_box):
    await _setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def test_heat_recovery_box_gets_temperatures(hass, silent_box, server):
    """An 'Energy' style box reports temperatures -> entities + efficiency appear."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    silent_box.silent = False
    entry = MockConfigEntry(
        domain=DOMAIN, title="Duco Energy", unique_id="SN-TEST-1",
        data={"host": f"127.0.0.1:{server.port}"},
    )
    await _setup(hass, entry)
    assert float(hass.states.get(_entity(hass, "sensor", "outdoor_temperature")).state) == 2.0
    assert float(hass.states.get(_entity(hass, "sensor", "supply_temperature")).state) == 19.0
    # (19 - 2) / (22 - 2) = 85 %
    assert float(hass.states.get(_entity(hass, "sensor", "heat_recovery_efficiency")).state) == 85.0
    snap = __import__("custom_components.duco_plus.coordinator", fromlist=["x"]).build_snapshot(
        entry.runtime_data
    )
    assert snap["temps"]["efficiency"] == 85.0
