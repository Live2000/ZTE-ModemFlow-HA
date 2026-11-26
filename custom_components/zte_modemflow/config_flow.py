"""Config flow for ZTE ModemFlow — UI-based setup."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_USERNAME, CONF_PASSWORD
from homeassistant.core import HomeAssistant
import homeassistant.helpers.config_validation as cv

from .const import (
    DOMAIN,
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_USERNAME,
    DEFAULT_PASSWORD,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TELNET_TIMEOUT,
    CONF_SCAN_INTERVAL,
)
from .telnet_client import test_login, ZteTelnetError

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST, default=DEFAULT_HOST): str,
        vol.Required(CONF_PORT, default=DEFAULT_PORT): cv.port,
        vol.Required(CONF_USERNAME, default=DEFAULT_USERNAME): str,
        vol.Required(CONF_PASSWORD, default=DEFAULT_PASSWORD): str,
        vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): cv.positive_int,
    }
)


async def _test_connection(hass: HomeAssistant, data: dict[str, Any]) -> str | None:
    """Quickly test Telnet login. Returns None on success, error message on failure."""
    try:
        await hass.async_add_executor_job(
            test_login,
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
            DEFAULT_TELNET_TIMEOUT,
        )
        _LOGGER.info("ZTE Modem login OK at %s:%s", data[CONF_HOST], data[CONF_PORT])
        return None
    except ZteTelnetError as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001
        _LOGGER.warning("Unexpected error testing modem connection: %s", exc)
        return f"Unexpected error: {exc}"


class ZteModemFlowHandler(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for ZTE ModemFlow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            # Test connection before saving
            error = await _test_connection(self.hass, user_input)
            if error is not None:
                # 详情只写日志：errors 的键必须是表单字段名或 "base"，
                # 自定义键 HA 会忽略（之前用的 connection_detail 就属于无效键）
                _LOGGER.warning("Config flow connection test failed: %s", error)
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(
                    f"{user_input[CONF_HOST]}_{user_input[CONF_PORT]}"
                )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"ZTE Modem ({user_input[CONF_HOST]})",
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )
