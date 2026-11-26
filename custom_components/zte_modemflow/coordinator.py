"""DataUpdateCoordinator for ZTE ModemFlow — periodic data collection."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DOMAIN,
    ATTR_PING,
    ATTR_SYNC_STATUS,
)
from .telnet_client import collect_modem_data, sync_modem_time, ZteTelnetError

_LOGGER = logging.getLogger(__name__)


class ZteModemDataCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator to fetch modem data periodically."""

    def __init__(
        self,
        hass: HomeAssistant,
        host: str,
        port: int,
        username: str,
        password: str,
        telnet_timeout: int,
        scan_interval: int,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._telnet_timeout = telnet_timeout
        self._time_sync_done = False
        self._time_sync_failures = 0  # 时间同步连续失败计数（防无限重试刷日志）

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
        )

    async def _async_setup(self) -> None:
        # 使用 HA 共享的 aiohttp session（避免自建 session 泄漏告警）
        self._ping_session = async_get_clientsession(self.hass)

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch modem data synchronously in executor, then measure ping."""
        try:
            data = await self.hass.async_add_executor_job(
                collect_modem_data,
                self._host,
                self._port,
                self._username,
                self._password,
                self._telnet_timeout,
            )

            # --- Ping measurement (async TCP connect) ---
            data[ATTR_PING] = await self._measure_ping()

            # --- Time sync (if needed and not yet done) ---
            if data.get("sync_needed") and not self._time_sync_done:
                self.hass.async_create_task(self._do_time_sync())
        except ZteTelnetError as exc:
            raise UpdateFailed(f"Modem unreachable: {exc}") from exc

        return data

    async def _measure_ping(self) -> float:
        """Measure latency to the modem (ms).

        优先量 HTTP 首页响应耗时；若 WEB 管理口不可用（非 80 端口 / HTTPS），
        退化为对 Telnet 端口的 TCP connect 耗时，避免该传感器恒为 0。
        """
        if not self._ping_session:
            return 0.0
        try:
            start = time.monotonic()
            async with self._ping_session.get(
                f"http://{self._host}/",
                timeout=aiohttp.ClientTimeout(total=2, connect=2),
            ) as _resp:
                elapsed = (time.monotonic() - start) * 1000
                return round(elapsed, 1)
        except (asyncio.TimeoutError, aiohttp.ClientError):
            return await self._measure_tcp_ping()

    async def _measure_tcp_ping(self) -> float:
        """Fallback: TCP connect latency to the Telnet port (ms)."""
        try:
            start = time.monotonic()
            _reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self._host, self._port), timeout=2
            )
            elapsed = (time.monotonic() - start) * 1000
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:  # noqa: BLE001
                pass
            return round(elapsed, 1)
        except (asyncio.TimeoutError, OSError):
            return 0.0

    async def _do_time_sync(self) -> None:
        """Sync modem time (run in executor).

        仅成功时置 _time_sync_done；失败保留 pending，下轮 sync_needed 时重试。
        连续失败 5 次后放弃（避免无限重试刷日志）。
        """
        success = await self.hass.async_add_executor_job(
            sync_modem_time,
            self._host,
            self._port,
            self._username,
            self._password,
            10,
        )
        if success:
            self._time_sync_done = True
            self._time_sync_failures = 0
        else:
            self._time_sync_failures += 1
            if self._time_sync_failures >= 5:
                self._time_sync_done = True
                _LOGGER.warning(
                    "Time sync failed %d times — giving up until modem reboots",
                    self._time_sync_failures,
                )
        if self.data:
            self.data[ATTR_SYNC_STATUS] = "synced" if success else "failed"
            self.async_update_listeners()

    async def async_reboot(self) -> bool:
        """Reboot the modem via telnet."""
        from .telnet_client import reboot_modem

        success = await self.hass.async_add_executor_job(
            reboot_modem,
            self._host,
            self._port,
            self._username,
            self._password,
        )
        return success

    async def async_shutdown(self) -> None:
        # _ping_session 是 HA 共享 session，生命周期由 HA 管理，这里不 close
        await super().async_shutdown()
