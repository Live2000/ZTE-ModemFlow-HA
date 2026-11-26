"""Constants for ZTE ModemFlow."""

DOMAIN = "zte_modemflow"

DEFAULT_HOST = "192.168.1.1"
DEFAULT_PORT = 23
DEFAULT_USERNAME = "root"
DEFAULT_PASSWORD = ""  # 不预填厂商默认口令，由用户自行填写
DEFAULT_SCAN_INTERVAL = 60
DEFAULT_TELNET_TIMEOUT = 15

CONF_HOST = "host"
CONF_PORT = "port"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SCAN_INTERVAL = "scan_interval"

ATTR_LAST_UPDATE = "last_update"
ATTR_UPTIME = "uptime"
ATTR_CPU = "cpu"
ATTR_TEMP = "temp"
ATTR_PING = "ping"
ATTR_PON_RX = "pon_rx"
ATTR_PON_TX = "pon_tx"
ATTR_PON_ERR = "pon_err"
ATTR_MEM_TOTAL = "mem_total"
ATTR_MEM_AVAIL = "mem_avail"
ATTR_ETH_RX = "eth_rx"
ATTR_ETH_TX = "eth_tx"
ATTR_OPTICAL_RX = "optical_rx"
ATTR_OPTICAL_RX_RAW = "optical_rx_raw"
ATTR_SYNC_STATUS = "sync_status"

SERVICE_REBOOT = "reboot"

# Time sync: only within first 600s of uptime
TIME_SYNC_THRESHOLD = 600
