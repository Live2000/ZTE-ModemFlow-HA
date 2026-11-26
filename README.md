# ZTE ModemFlow HA

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.1%2B-41BDF5.svg)](https://www.home-assistant.io/)
[![Version](https://img.shields.io/badge/version-1.1.1-brightgreen.svg)](https://github.com/Live2000/ZTE-ModemFlow-HA/releases)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Home Assistant 自定义集成：通过 **Telnet** 采集中兴 **ZX279133 系列光猫**的运行状态，无需 MQTT、无需云端、无需改固件。

## 采集的传感器

- 光猫温度、CPU 负载、可用内存、内存使用率、运行时间
- PON 接收/发送包数、PON 物理错误
- LAN 接收/发送包数
- 接收光功率（dBm，公式 `10*log10(raw/8000)`）与原始值（默认禁用）
- 内网延迟（HTTP 探测失败时自动退化为 Telnet 端口 TCP 连接耗时）
- 服务：`zte_modemflow.reboot`（多实例时可选传 `entry_id`）

## 安装

### HACS（推荐）

1. HACS → 集成 → 右上角三个点 → **自定义存储库**
2. 添加：`https://github.com/Live2000/ZTE-ModemFlow-HA`
3. 类别选择 **Integration**
4. 搜索 **ZTE ModemFlow** 并安装
5. 重启 Home Assistant

### 手动安装

将 `custom_components/zte_modemflow/` 复制到 HA 配置目录的 `custom_components/` 下，重启 HA。

## 配置

设置 → 设备与服务 → 添加集成 → 搜索 **ZTE ModemFlow**。

| 配置项 | 说明 |
|---|---|
| Host | 光猫管理 IP |
| Port | Telnet 端口，通常 `23` |
| Username | Telnet 用户名 |
| Password | Telnet 密码（**不会写入本仓库**） |
| Update Interval | 轮询秒数，默认 60 |

光猫必须开启 Telnet。凭据只保存在 Home Assistant 的 config entry 中，本仓库不包含任何账号、密码或 token。

## 隐私与数据

- 全部通信在局域网内完成，不经过任何云端
- 仓库仅包含集成代码，不含用户配置、设备清单或隐私数据
- 配置表单不预填任何厂商默认口令，由用户自行填写

## 来源与改动

本项目 fork 自 [Rabbit-Spec/ZTE-ModemFlow](https://github.com/Rabbit-Spec/ZTE-ModemFlow)（MIT License）。
在本地使用中做了若干修复：共享 HA aiohttp session、时间同步失败可重试、reboot 服务多实例定位、传感器掉线保底、内存使用率缺数据处理、sw_version 动态读取、config flow 错误键修正、ping TCP 兜底、Telnet 解析自检告警、清理未使用 import。

原项目版权与 MIT 许可声明见 [LICENSE](LICENSE)。
