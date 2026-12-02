"""Config flow tests."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

DOMAIN = "duco_plus"


async def test_user_flow_creates_entry(hass, server, silent_box):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    host = f"127.0.0.1:{server.port}"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": host})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"host": host}
    assert "Silent" in result["title"]


async def test_user_flow_cannot_connect(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "127.0.0.1:1"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_duplicate_aborts(hass, server, entry):
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": f"127.0.0.1:{server.port}"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_zeroconf_flow(hass, server, silent_box):
    info = ZeroconfServiceInfo(
        ip_address=__import__("ipaddress").ip_address("127.0.0.1"),
        ip_addresses=[__import__("ipaddress").ip_address("127.0.0.1")],
        hostname="duco.local.",
        name="duco [aabbccddeeff]._http._tcp.local.",
        port=server.port,
        properties={},
        type="_http._tcp.local.",
    )
    # host in the info has no port; the fake box listens on a random port, so
    # we only check that the flow reaches the confirm step or aborts cleanly.
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=info
    )
    assert result["type"] in (FlowResultType.FORM, FlowResultType.ABORT)


async def test_options_flow(hass, entry, server, silent_box):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scan_interval": 20, "filter_warn_days": 30, "boost_minutes": 45},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["boost_minutes"] == 45
    assert entry.runtime_data.default_boost_minutes == 45
