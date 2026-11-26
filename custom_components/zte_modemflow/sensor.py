"""Sensor platform for ZTE ModemFlow."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.loader import async_get_integration

from .const import (
    DOMAIN,
    ATTR_UPTIME,
    ATTR_CPU,
    ATTR_TEMP,
    ATTR_PING,
    ATTR_PON_RX,
    ATTR_PON_TX,
    ATTR_PON_ERR,
    ATTR_MEM_TOTAL,
    ATTR_MEM_AVAIL,
    ATTR_ETH_RX,
    ATTR_ETH_TX,
    ATTR_OPTICAL_RX,
    ATTR_OPTICAL_RX_RAW,
)
from .coordinator import ZteModemDataCoordinator

_LOGGER = logging.getLogger(__name__)

SENSOR_DESCRIPTIONS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key=ATTR_TEMP,
        name="光猫温度",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:thermometer",
    ),
    SensorEntityDescription(
        key=ATTR_CPU,
        name="CPU 负载",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:cpu-64-bit",
    ),
    SensorEntityDescription(
        key=ATTR_PON_RX,
        name="PON 接收包数",
        native_unit_of_measurement="pkts",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:download-network-outline",
    ),
    SensorEntityDescription(
        key=ATTR_PON_TX,
        name="PON 发送包数",
        native_unit_of_measurement="pkts",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:upload-network-outline",
    ),
    SensorEntityDescription(
        key=ATTR_PON_ERR,
        name="PON 物理错误",
        native_unit_of_measurement="pkts",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:shield-check",
    ),
    SensorEntityDescription(
        key=ATTR_ETH_RX,
        name="LAN 接收包数",
        native_unit_of_measurement="pkts",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:lan-connect",
    ),
    SensorEntityDescription(
        key=ATTR_ETH_TX,
        name="LAN 发送包数",
        native_unit_of_measurement="pkts",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:lan-disconnect",
    ),
    SensorEntityDescription(
        key=ATTR_PING,
        name="内网延迟",
        native_unit_of_measurement="ms",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:pulse",
    ),
    SensorEntityDescription(
        key=ATTR_OPTICAL_RX,
        name="接收光功率",
        native_unit_of_measurement="dBm",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:laser-pointer",
    ),
    SensorEntityDescription(
        key=ATTR_OPTICAL_RX_RAW,
        name="光功率原始值",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:laser-pointer",
        entity_registry_enabled_default=False,
    ),
    SensorEntityDescription(
        key=ATTR_UPTIME,
        name="运行时间",
        icon="mdi:clock-outline",
    ),
    SensorEntityDescription(
        key=ATTR_MEM_AVAIL,
        name="可用内存",
        native_unit_of_measurement="kB",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:memory",
    ),
)

MEM_USAGE_DESCRIPTION = SensorEntityDescription(
    key="mem_usage_pct",
    name="内存使用率",
    native_unit_of_measurement=PERCENTAGE,
    state_class=SensorStateClass.MEASUREMENT,
    icon="mdi:memory",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ZTE ModemFlow sensors from config entry."""
    coordinator: ZteModemDataCoordinator = hass.data[DOMAIN][entry.entry_id]
    # sw_version 从 manifest 读取，避免与 manifest.json 版本号漂移
    sw_version = "1.1.0"
    try:
        integration = await async_get_integration(hass, DOMAIN)
        if integration.version:
            sw_version = str(integration.version)
    except Exception:  # noqa: BLE001
        _LOGGER.debug("Cannot read integration version from manifest",
                      exc_info=True)
    device_info = DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name="ZTE ModemFlow",
        manufacturer="ZTE",
        model="ZX279133 Series",
        sw_version=sw_version,
        configuration_url=f"http://{entry.data['host']}",
    )

    entities: list[SensorEntity] = [
        ZteModemSensor(coordinator, desc, device_info, entry.entry_id)
        for desc in SENSOR_DESCRIPTIONS
    ]
    # Add computed memory-usage sensor
    entities.append(ZteMemUsageSensor(coordinator, MEM_USAGE_DESCRIPTION, device_info, entry.entry_id))

    async_add_entities(entities)


class ZteModemSensor(CoordinatorEntity[ZteModemDataCoordinator], SensorEntity):
    """Individual sensor from modem data."""

    def __init__(
        self,
        coordinator: ZteModemDataCoordinator,
        description: SensorEntityDescription,
        device_info: DeviceInfo,
        entry_id: str,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_device_info = device_info
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_should_poll = False
        self._attr_has_entity_name = True
        self._last_value: Any = None  # 掉线保底缓存（modem 离线时保持上次值）

    @property
    def native_value(self) -> Any:
        """Return the sensor value from coordinator data."""
        if self.coordinator.data is None:
            return None

        raw = self.coordinator.data.get(self.entity_description.key)

        # Uptime → formatted string
        if self.entity_description.key == ATTR_UPTIME:
            return self._format_uptime(raw)

        # Offline guard: temp == 0 means modem offline, keep last value for others
        temp = self.coordinator.data.get(ATTR_TEMP, 0)
        if temp == 0 and self.entity_description.key != ATTR_TEMP:
            return self._last_value  # keep last known good value

        # Cache the value so the offline guard can restore it later
        self._last_value = raw
        return raw

    @property
    def available(self) -> bool:
        """Entity is available only if coordinator has data."""
        return self.coordinator.data is not None

    @staticmethod
    def _format_uptime(seconds: Any) -> str:
        """Format uptime seconds to human-readable string."""
        if not seconds or not isinstance(seconds, (int, float)) or seconds <= 0:
            return "Unavailable"
        secs = int(seconds)
        days = secs // 86400
        hours = (secs % 86400) // 3600
        minutes = (secs % 3600) // 60
        return f"{days}天{hours}时{minutes}分"


class ZteMemUsageSensor(CoordinatorEntity[ZteModemDataCoordinator], SensorEntity):
    """Computed memory usage percentage sensor."""

    def __init__(
        self,
        coordinator: ZteModemDataCoordinator,
        description: SensorEntityDescription,
        device_info: DeviceInfo,
        entry_id: str,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_device_info = device_info
        self._attr_unique_id = f"{entry_id}_mem_usage_pct"
        self._attr_should_poll = False
        self._attr_has_entity_name = True
        self._last_value: float | None = None  # 掉线保底缓存

    @property
    def native_value(self) -> float | None:
        """(Total - Avail) / Total * 100；光猫掉线时保持上次有效值。"""
        if self.coordinator.data is None:
            return None
        # 与 ZteModemSensor 保持一致：temp==0 视为光猫离线
        if self.coordinator.data.get(ATTR_TEMP, 0) == 0:
            return self._last_value
        total = self.coordinator.data.get(ATTR_MEM_TOTAL, 0)
        avail = self.coordinator.data.get(ATTR_MEM_AVAIL, 0)
        if not total or total <= 0:
            return None  # 数据缺失时不要输出假 0%
        value = round((total - avail) / total * 100, 1)
        self._last_value = value
        return value
