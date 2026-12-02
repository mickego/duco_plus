"""Config flow for Duco Plus."""

from __future__ import annotations

import logging
from typing import Any

from duco_connectivity import DucoClient
from duco_connectivity.exceptions import DucoConnectionError, DucoError
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .const import (
    CONF_BOOST_MINUTES,
    CONF_FILTER_WARN_DAYS,
    CONF_SCAN_INTERVAL,
    DEFAULT_BOOST_MINUTES,
    DEFAULT_FILTER_WARN_DAYS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import DucoPlusConfigEntry, model_name

_LOGGER = logging.getLogger(__name__)


class CannotConnect(Exception):
    """The box could not be reached."""


class NotSupported(Exception):
    """The box does not look like a Duco connectivity board."""


async def _probe(hass, host: str) -> tuple[str, str]:
    """Return (unique_id, title) for a box, or raise."""
    try:
        client = DucoClient(async_get_clientsession(hass), host)
    except ValueError as err:
        raise CannotConnect from err
    try:
        board = await client.async_get_board_info()
    except DucoConnectionError as err:
        raise CannotConnect from err
    except (DucoError, KeyError, TypeError) as err:
        raise NotSupported from err
    return str(board.serial_duco_box), f"Duco {model_name(board)}"


class DucoPlusConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._host: str | None = None
        self._title: str = "Duco"

    # -- manual
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                unique_id, title = await _probe(self.hass, host)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except NotSupported:
                errors["base"] = "not_supported"
            else:
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                return self.async_create_entry(title=title, data={CONF_HOST: host})

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, "")): str}
            ),
            errors=errors,
        )

    # -- discovery
    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        return await self._async_discovered(str(discovery_info.host))

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        return await self._async_discovered(discovery_info.ip)

    async def _async_discovered(self, host: str) -> ConfigFlowResult:
        try:
            unique_id, title = await _probe(self.hass, host)
        except (CannotConnect, NotSupported):
            return self.async_abort(reason="cannot_connect")
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        self._host, self._title = host, title
        self.context["title_placeholders"] = {"name": title}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._host is not None
        if user_input is not None:
            return self.async_create_entry(title=self._title, data={CONF_HOST: self._host})
        self._set_confirm_only()
        return self.async_show_form(
            step_id="discovery_confirm",
            description_placeholders={"name": self._title, "host": self._host},
        )

    # -- reconfigure
    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                unique_id, _ = await _probe(self.hass, host)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except NotSupported:
                errors["base"] = "not_supported"
            else:
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_HOST: host}
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str}
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: DucoPlusConfigEntry) -> OptionsFlow:
        return DucoPlusOptionsFlow()


class DucoPlusOptionsFlow(OptionsFlow):
    """Options: poll interval, filter reminder, default boost length."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        o = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_SCAN_INTERVAL, default=o.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                    ): vol.All(int, vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)),
                    vol.Required(
                        CONF_FILTER_WARN_DAYS,
                        default=o.get(CONF_FILTER_WARN_DAYS, DEFAULT_FILTER_WARN_DAYS),
                    ): vol.All(int, vol.Range(min=0, max=365)),
                    vol.Required(
                        CONF_BOOST_MINUTES, default=o.get(CONF_BOOST_MINUTES, DEFAULT_BOOST_MINUTES)
                    ): vol.All(int, vol.Range(min=1, max=1440)),
                }
            ),
        )
