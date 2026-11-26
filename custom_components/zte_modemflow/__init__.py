"""Init for ZTE ModemFlow — setup coordinator, sensors, services."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_USERNAME, CONF_PASSWORD
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import (
    DOMAIN,
    DEFAULT_TELNET_TIMEOUT,
    SERVICE_REBOOT,
)
from .coordinator import ZteModemDataCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor"]

REBOOT_SERVICE_SCHEMA = vol.Schema(
    {
        # 多实例时用于定位目标光猫；单实例可省略
        vol.Optional("entry_id"): cv.string,
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up ZTE ModemFlow from a config entry."""
    host = entry.data[CONF_HOST]
    port = entry.data[CONF_PORT]
    username = entry.data[CONF_USERNAME]
    password = entry.data[CONF_PASSWORD]
    scan_interval = entry.data.get("scan_interval", 60)

    coordinator = ZteModemDataCoordinator(
        hass=hass,
        host=host,
        port=port,
        username=username,
        password=password,
        telnet_timeout=DEFAULT_TELNET_TIMEOUT,
        scan_interval=scan_interval,
    )

    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # --- Register reboot service (per-entry handler; last registered wins) ---
    async def _handle_reboot(call: ServiceCall) -> None:
        """Handle the reboot service call.

        支持多实例：显式指定 entry_id 时按其定位 coordinator；
        未指定且只配置了一个实例时直接使用它（多实例未指定则报错）。
        """
        entry_id: str = call.data.get("entry_id", "")
        instances = hass.data.get(DOMAIN, {})
        if not entry_id:
            if len(instances) == 1:
                entry_id = next(iter(instances))
            else:
                _LOGGER.error(
                    "Multiple %s instances configured — specify entry_id "
                    "(one of: %s)", DOMAIN, ", ".join(instances),
                )
                return
        coordinator = instances.get(entry_id)
        if coordinator is None:
            _LOGGER.error("Unknown %s entry_id: %s", DOMAIN, entry_id)
            return
        _LOGGER.warning("Rebooting ZTE modem (entry %s) via service call", entry_id)
        success = await coordinator.async_reboot()
        if not success:
            _LOGGER.error("Modem reboot command failed")

    hass.services.async_register(
        DOMAIN,
        SERVICE_REBOOT,
        _handle_reboot,
        schema=REBOOT_SERVICE_SCHEMA,
    )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.async_shutdown()

    # Clean up service if last instance
    if not hass.data[DOMAIN]:
        hass.services.async_remove(DOMAIN, SERVICE_REBOOT)

    return unload_ok
