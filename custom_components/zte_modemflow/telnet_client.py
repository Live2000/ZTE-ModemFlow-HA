"""Pure-Python synchronous Telnet client for ZTE ZX279133 modem.

Replaces the original expect-based shell scripts (zte_monitor.sh / reboot_modem.sh)
with a clean Python implementation. No external dependencies needed.
"""

from __future__ import annotations

import math
import re
import socket
import logging
from datetime import datetime, timezone, timedelta
from typing import Any

_LOGGER = logging.getLogger(__name__)

# Telnet IAC (Interpret As Command) constants
IAC = b"\xff"
DONT = b"\xfe"
DO = b"\xfd"
WONT = b"\xfc"
WILL = b"\xfb"
SB = b"\xfa"
SE = b"\xf0"
NOP = b"\xf1"

# Telnet options we care about (minimal set)
OPT_BINARY = b"\x00"
OPT_ECHO = b"\x01"
OPT_SGA = b"\x03"

# Commands to execute on the modem (single-line batch)
BATCH_CMDS = (
    "cat /proc/uptime; "
    "cat /proc/cpuusage; "
    "cat /proc/tempsensor; "
    "cat /proc/net/dev; "
    "cat /proc/meminfo; "
    "opticaltst -getpara"
)

TZ_SHANGHAI = timezone(timedelta(hours=8), "Asia/Shanghai")


def _strip_iac(data: bytes) -> bytes:
    """Strip Telnet IAC negotiation sequences, returning clean data."""
    result = bytearray()
    i = 0
    n = len(data)
    while i < n:
        if data[i] != 0xFF:
            result.append(data[i])
            i += 1
            continue
        # IAC byte found
        if i + 1 >= n:
            break
        cmd = data[i + 1]
        if cmd in (0xFB, 0xFC, 0xFD, 0xFE):  # WILL/WONT/DO/DONT
            i += 3  # skip IAC CMD OPTION
        elif cmd == 0xFA:  # SB (Subnegotiation Begin)
            i += 2
            while i < n:
                if data[i] == 0xFF and i + 1 < n and data[i + 1] == 0xF0:
                    i += 2
                    break
                i += 1
        elif cmd in (0xF0, 0xF1):  # SE / NOP
            i += 2
        else:
            i += 2
    return bytes(result)


def _negotiate_reply(iac_seq: bytes) -> bytes:
    """Build reply for WILL/DO negotiations — refuse everything."""
    if not iac_seq or len(iac_seq) < 3:
        return b""
    cmd = iac_seq[1]
    opt = iac_seq[2:3]
    if cmd == 0xFD:  # DO → reply WONT
        return IAC + WONT + opt
    if cmd == 0xFB:  # WILL → reply DONT
        return IAC + DONT + opt
    return b""


class ZteTelnetError(Exception):
    """Raised on telnet connection / login failure."""


def _read_until_any(
    sock: socket.socket,
    markers: tuple[str, ...],
    timeout: float,
    handle_iac: bool = True,
) -> str:
    """Read from socket until any of the markers is found or timeout.

    `markers` are case-insensitive substrings. If `handle_iac` is True, the
    function also answers WILL/DO telnet negotiations inline so the server
    doesn't block waiting for our reply.
    """
    markers_lower = tuple(m.lower() for m in markers)
    sock.settimeout(timeout)
    buf = b""
    while True:
        try:
            chunk = sock.recv(4096)
        except socket.timeout:
            break
        if not chunk:
            break

        if handle_iac:
            i = 0
            clean = bytearray()
            while i < len(chunk):
                if chunk[i] != 0xFF:
                    clean.append(chunk[i])
                    i += 1
                    continue
                if i + 2 < len(chunk):
                    cmd_byte = chunk[i + 1]
                    if cmd_byte in (0xFB, 0xFD):
                        reply = _negotiate_reply(chunk[i:i + 3])
                        if reply:
                            sock.sendall(reply)
                        i += 3
                        continue
                    if cmd_byte in (0xFC, 0xFE, 0xF1):  # WONT/DONT/NOP
                        i += 3
                        continue
                    if cmd_byte == 0xFA:  # SB
                        i += 2
                        while i < len(chunk):
                            if chunk[i] == 0xFF and i + 1 < len(chunk) and chunk[i + 1] == 0xF0:
                                i += 2
                                break
                            i += 1
                        continue
                    if cmd_byte == 0xF0:  # SE
                        i += 2
                        continue
                    i += 2
                else:
                    # Incomplete IAC at chunk end — keep byte for next chunk
                    clean.append(chunk[i])
                    i += 1
            buf += bytes(clean)
        else:
            buf += _strip_iac(chunk)

        text = buf.decode("utf-8", errors="replace").lower()
        if any(m in text for m in markers_lower):
            return buf.decode("utf-8", errors="replace")

    return buf.decode("utf-8", errors="replace")


def collect_modem_data(
    host: str,
    port: int,
    username: str,
    password: str,
    timeout: float = 15,
) -> dict[str, Any]:
    """Connect to the ZTE modem via Telnet and collect all monitoring data.

    This is the Python replacement for zte_monitor.sh.
    Returns a dict with all parsed sensor values.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)

    try:
        sock.connect((host, port))

        # --- Login sequence ---
        # ZTE modems may use various prompt strings. We accept any of:
        #   "login:" / "Login:" — username prompt
        #   "password:" / "Password:" — password prompt
        #   "#" / "/ #" / ">" — shell prompt
        login_text = _read_until_any(
            sock,
            ("login:", "username:", "user:"),
            timeout,
        )
        _LOGGER.debug("Login prompt received: %.120s", login_text)

        sock.sendall(f"{username}\r".encode())
        pass_text = _read_until_any(
            sock,
            ("password:", "pass:"),
            timeout,
        )
        _LOGGER.debug("Password prompt received: %.120s", pass_text)

        sock.sendall(f"{password}\r".encode())
        shell_text = _read_until_any(
            sock,
            ("#", ">", "$ "),
            timeout,
        )
        _LOGGER.debug("Shell prompt received: %.120s", shell_text)

        # --- Collect data ---
        sock.sendall(BATCH_CMDS.encode() + b"\r")
        raw_output = _read_until_any(sock, ("#", ">", "$ "), timeout)
        sock.sendall(b"exit\r")
        sock.close()
    except socket.timeout as exc:
        sock.close()
        raise ZteTelnetError(f"Telnet connection timed out to {host}:{port}") from exc
    except socket.error as exc:
        sock.close()
        raise ZteTelnetError(f"Telnet connection failed to {host}:{port}: {exc}") from exc

    return _parse_output(raw_output)


def _parse_output(raw: str) -> dict[str, Any]:
    """Parse the raw telnet output into structured data.

    Mirrors the parsing logic from zte_monitor.sh v1.3.4.
    """
    result: dict[str, Any] = {}

    now = datetime.now(TZ_SHANGHAI)
    result["last_update"] = now.strftime("%H:%M:%S")

    # --- Uptime ---
    uptime_match = re.search(r"(\d+)\.\d+\s+\d+\.\d+", raw)
    uptime = int(uptime_match.group(1)) if uptime_match else 0
    result["uptime"] = uptime

    # --- Time sync needed? ---
    if 0 < uptime < 600:
        result["sync_needed"] = True
        result["sync_status"] = "pending"
    else:
        result["sync_needed"] = False
        result["sync_status"] = "skipped (stable)"

    # --- CPU --- (match lines without "cat")
    cpu_match = re.search(r"^(?!.*cat)(?:average|usage).*?([\d.]+)", raw, re.IGNORECASE | re.MULTILINE)
    result["cpu"] = float(cpu_match.group(1)) if cpu_match else 0.0

    # --- Temperature --- (match at line start, exclude "cat" and "optical")
    temp_match = re.search(
        r"^(?!.*(?:cat|optical))(?=.*(?:temper|temp))\D*?(\d{2,3})",
        raw, re.IGNORECASE | re.MULTILINE,
    )
    result["temp"] = float(temp_match.group(1)) if temp_match else 0.0

    # --- Memory ---
    mem_total = _grep_value(raw, r"MemTotal:\s+(\d+)")
    mem_free = _grep_value(raw, r"MemFree:\s+(\d+)")
    mem_buff = _grep_value(raw, r"Buffers:\s+(\d+)")
    mem_cached = _grep_value(raw, r"Cached:\s+(\d+)")
    mem_avail_raw = _grep_value(raw, r"MemAvailable:\s+(\d+)")

    mem_avail = mem_avail_raw if mem_avail_raw and mem_avail_raw > 0 else (mem_free + mem_buff + mem_cached)

    result["mem_total"] = mem_total if mem_total else 524288  # fallback
    result["mem_avail"] = mem_avail

    # --- PON (pon0:) ---
    # net/dev columns: iface, bytes, packets, errs, drop, fifo, frame, compressed, multicast,
    #                   tx_bytes, tx_packets, tx_errs, tx_drop, tx_fifo, tx_frame, tx_compressed, tx_multicast
    pon_match = re.search(r"^\s*pon0:.*", raw, re.MULTILINE)
    if pon_match:
        pon_parts = pon_match.group(0).split()
        # awk $3 = packets (RX), $4 = errs, $11 = tx_packets
        result["pon_rx"] = int(pon_parts[2]) if len(pon_parts) > 2 else 0
        result["pon_err"] = int(pon_parts[3]) if len(pon_parts) > 3 else 0
        result["pon_tx"] = int(pon_parts[10]) if len(pon_parts) > 10 else 0
    else:
        result["pon_rx"] = result["pon_tx"] = result["pon_err"] = 0

    # --- LAN (eth0:) ---
    eth_match = re.search(r"^\s*eth0:.*", raw, re.MULTILINE)
    if eth_match:
        eth_parts = eth_match.group(0).split()
        result["eth_rx"] = int(eth_parts[2]) if len(eth_parts) > 2 else 0
        result["eth_tx"] = int(eth_parts[10]) if len(eth_parts) > 10 else 0
    else:
        result["eth_rx"] = result["eth_tx"] = 0

    # --- Optical RX Power ---
    opt_match = re.search(r"optical\s+RXPower=([\d.]+)", raw, re.IGNORECASE)
    if opt_match:
        # Preserve the original numeric value (including decimal) before digit-stripping
        try:
            result["optical_rx_raw"] = float(opt_match.group(1))
        except ValueError:
            result["optical_rx_raw"] = 0.0
        # Legacy: digits-only value, used by original shell formula
        raw_digits = int(re.sub(r"\D", "", opt_match.group(1)) or 0)
        if raw_digits > 0:
            # formula: 10 * log10(raw / 8000) — calibrated for ZTE ZX279133
            # (empirically: raw=54 → -21.7 dBm, matches web UI; original 10000 gave -22.68)
            result["optical_rx"] = round(10 * math.log(raw_digits / 8000.0) / math.log(10), 2)
        else:
            result["optical_rx"] = 0.0
    else:
        result["optical_rx"] = 0.0
        result["optical_rx_raw"] = 0.0

    # Placeholder for ping (measured separately in coordinator)
    result["ping"] = 0.0

    # 解析自检：不静默——输出截断或关键字段为 0 时告警，便于发现固件输出格式变化
    if not raw.strip():
        _LOGGER.warning("Empty telnet output received from modem")
    elif "MemTotal" not in raw:
        _LOGGER.warning(
            "Telnet output looks truncated (no MemTotal marker); parsed "
            "values may be wrong (raw[:120]=%r)", raw[:120]
        )
    if uptime > 0 and result["temp"] == 0:
        _LOGGER.warning(
            "Temperature parsed as 0 while uptime=%ds — check "
            "/proc/tempsensor output format", uptime
        )
    if uptime > 600 and result["cpu"] == 0:
        _LOGGER.warning(
            "CPU parsed as 0 while uptime=%ds — check /proc/cpuusage "
            "output format", uptime
        )

    return result


def _grep_value(text: str, pattern: str) -> int:
    """Extract first integer match from text."""
    m = re.search(pattern, text)
    return int(m.group(1)) if m else 0


def sync_modem_time(
    host: str,
    port: int,
    username: str,
    password: str,
    timeout: float = 10,
) -> bool:
    """Send date -s to the modem to sync system time.

    Only needed when modem uptime < 600s (bridge mode time rollback fix).
    """
    now_str = datetime.now(TZ_SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
    cmd = f'date -s "{now_str}"'

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)

    try:
        sock.connect((host, port))
        _read_until_any(sock, ("login:", "username:", "user:"), timeout)
        sock.sendall(f"{username}\r".encode())
        _read_until_any(sock, ("password:", "pass:"), timeout)
        sock.sendall(f"{password}\r".encode())
        _read_until_any(sock, ("#", ">", "$ "), timeout)
        sock.sendall(cmd.encode() + b"\r")
        _read_until_any(sock, ("#", ">", "$ "), timeout)
        sock.sendall(b"exit\r")
        sock.close()
        _LOGGER.info("Modem time synced to %s", now_str)
        return True
    except (socket.timeout, socket.error) as exc:
        _LOGGER.warning("Time sync failed: %s", exc)
        return False
    finally:
        sock.close()


def reboot_modem(
    host: str,
    port: int,
    username: str,
    password: str,
    timeout: float = 5,
) -> bool:
    """Send reboot command to the modem.

    Replacement for reboot_modem.sh.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)

    try:
        sock.connect((host, port))
        _read_until_any(sock, ("login:", "username:", "user:"), timeout)
        sock.sendall(f"{username}\r".encode())
        _read_until_any(sock, ("password:", "pass:"), timeout)
        sock.sendall(f"{password}\r".encode())
        _read_until_any(sock, ("#", ">", "$ "), timeout)
        sock.sendall(b"reboot\r")
        sock.close()
        _LOGGER.warning("Modem reboot command sent to %s", host)
        return True
    except (socket.timeout, socket.error) as exc:
        _LOGGER.error("Reboot failed: %s", exc)
        return False
    finally:
        sock.close()


def test_login(
    host: str,
    port: int,
    username: str,
    password: str,
    timeout: float = 8,
) -> None:
    """Test the Telnet login flow only — no commands run.

    Used by the config flow to validate credentials quickly.
    Raises ZteTelnetError on failure.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        _read_until_any(sock, ("login:", "username:", "user:"), timeout)
        sock.sendall(f"{username}\r".encode())
        _read_until_any(sock, ("password:", "pass:"), timeout)
        sock.sendall(f"{password}\r".encode())
        shell_text = _read_until_any(sock, ("#", ">", "$ "), timeout)
        sock.sendall(b"exit\r")
        sock.close()
    except socket.timeout as exc:
        sock.close()
        raise ZteTelnetError(
            f"Login timed out — check that Telnet is enabled and credentials are correct"
        ) from exc
    except socket.error as exc:
        sock.close()
        raise ZteTelnetError(f"Cannot reach {host}:{port}: {exc}") from exc
    else:
        # Basic sanity check: we should have seen something resembling a shell prompt
        if not any(m in shell_text for m in ("#", ">", "$")):
            raise ZteTelnetError(
                "Login succeeded but no shell prompt found — credentials may be wrong"
            )
