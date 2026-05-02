"""
Parse WiFi interface state and visible network scan from OS output.

Windows/WSL2:
  interface  → netsh wlan show interfaces
  networks   → netsh wlan show networks mode=bssid

Linux:
  interface  → iw dev <iface> info   (stub)
  networks   → iw dev <iface> scan   (stub)
"""

import re
from netdiag import detect
from netdiag.models import (
    WifiIface, WifiIfaceResult,
    BssidInfo, Network, NetworksResult,
)


# ── Interface (currently connected AP) ───────────────────────────────────────

def get_interface() -> WifiIfaceResult:
    if detect.IS_WINDOWS_STACK:
        raw = detect.run(
            cmd_windows=["netsh.exe", "wlan", "show", "interfaces"],
            cmd_linux=[],
        )
        return _parse_netsh_interfaces(raw)
    else:
        raw = detect.run(
            cmd_windows=[],
            cmd_linux=["iw", "dev"],
        )
        return _parse_iw_info(raw)


def _parse_netsh_interfaces(raw: str) -> WifiIfaceResult:
    result = WifiIfaceResult()
    if not raw.strip():
        result.warnings.append("netsh wlan show interfaces produced no output")
        return result

    iface = WifiIface()
    found_any = False

    for line in raw.splitlines():
        ls = line.strip()
        if not ls:
            continue

        def val() -> str:
            return ls.split(":", 1)[1].strip() if ":" in ls else ""

        if re.match(r'^SSID\s*:', ls) and "BSSID" not in ls:
            iface.ssid = val()
            found_any = True
        elif re.match(r'^(AP )?BSSID\s*:', ls):
            m = re.search(r'([0-9a-f]{2}(?::[0-9a-f]{2}){5})', ls, re.I)
            if m:
                iface.bssid = m.group(1)
        elif re.match(r'^Signal\s*:', ls):
            m = re.search(r'(\d+)%', ls)
            if m:
                iface.signal_pct = int(m.group(1))
        elif re.match(r'^Rssi\s*:', ls):
            m = re.search(r'(-?\d+)', ls)
            if m:
                iface.rssi = int(m.group(1))
        elif re.match(r'^Band\s*:', ls):
            iface.band = val()
        elif re.match(r'^Channel\s*:', ls):
            m = re.search(r'(\d+)', ls)
            if m:
                iface.channel = int(m.group(1))
        elif re.match(r'^Receive rate', ls):
            m = re.search(r'([\d.]+)', val())
            if m:
                iface.rx_mbps = float(m.group(1))
        elif re.match(r'^State\s*:', ls):
            iface.connected = "connected" in ls.lower() and "dis" not in ls.lower()

    if not found_any:
        result.warnings.append("no WiFi interface data found — adapter may be off or no profile connected")
        return result

    result.iface = iface
    return result


def _parse_iw_info(raw: str) -> WifiIfaceResult:
    result = WifiIfaceResult()
    result.warnings.append("Linux iw parser not yet implemented")
    return result


# ── Visible networks scan ─────────────────────────────────────────────────────

def get_networks() -> NetworksResult:
    if detect.IS_WINDOWS_STACK:
        raw = detect.run(
            cmd_windows=["netsh.exe", "wlan", "show", "networks", "mode=bssid"],
            cmd_linux=[],
            timeout=20,
        )
        return _parse_netsh_networks(raw)
    else:
        raw = detect.run(
            cmd_windows=[],
            cmd_linux=["iw", "dev", "wlan0", "scan"],
            timeout=20,
        )
        return _parse_iw_scan(raw)


def _parse_netsh_networks(raw: str) -> NetworksResult:
    result = NetworksResult()
    if not raw.strip():
        result.warnings.append("netsh wlan show networks produced no output")
        return result

    current_net: Network | None = None
    current_bssid: BssidInfo | None = None

    for line in raw.splitlines():
        ls = line.strip()

        m = re.match(r'^SSID \d+\s*:\s*(.*)$', ls)
        if m:
            if current_net:
                if current_bssid:
                    current_net.bssids.append(current_bssid)
                result.networks.append(current_net)
            current_net = Network(ssid=m.group(1).strip())
            current_bssid = None
            continue

        if current_net is None:
            continue

        m = re.match(r'^BSSID \d+\s*:\s*([0-9a-f:]+)', ls, re.I)
        if m:
            if current_bssid:
                current_net.bssids.append(current_bssid)
            current_bssid = BssidInfo(mac=m.group(1))
            continue

        if current_bssid is None:
            continue

        if re.match(r'^Signal\s*:', ls):
            m = re.search(r'(\d+)%', ls)
            if m:
                current_bssid.signal_pct = int(m.group(1))
        elif re.match(r'^Band\s*:', ls):
            current_bssid.band = ls.split(":", 1)[1].strip()
        elif re.match(r'^Channel\s*:', ls) and "Utilization" not in ls:
            m = re.search(r'(\d+)', ls)
            if m:
                current_bssid.channel = int(m.group(1))
        elif "Connected Stations" in ls:
            m = re.search(r'(\d+)', ls)
            if m:
                current_bssid.stations = int(m.group(1))

    if current_net:
        if current_bssid:
            current_net.bssids.append(current_bssid)
        result.networks.append(current_net)

    if not result.networks:
        result.warnings.append("no networks found in scan output")

    return result


def _parse_iw_scan(raw: str) -> NetworksResult:
    result = NetworksResult()
    result.warnings.append("Linux iw scan parser not yet implemented")
    return result
