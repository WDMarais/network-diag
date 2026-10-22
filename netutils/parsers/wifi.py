"""
Parse WiFi interface state and visible network scan from OS output.

Windows/WSL2:
  interface  → netsh wlan show interfaces
  networks   → netsh wlan show networks mode=bssid

Linux:
  interface  → iw dev  (to find iface name)  +  iw dev <iface> link
  networks   → iw dev  (to find iface name)  +  iw dev <iface> scan
              (scan requires root / CAP_NET_ADMIN)
"""

import re
from typing import Optional
from netutils import detect
from netutils.models import (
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
        dev_raw    = detect.run(cmd_windows=[], cmd_linux=["iw", "dev"])
        iface_name = _find_wlan_iface(dev_raw)
        if not iface_name:
            result = WifiIfaceResult()
            result.warnings.append("no wireless interface found")
            return result
        link_raw = detect.run(
            cmd_windows=[],
            cmd_linux=["iw", "dev", iface_name, "link"],
        )
        return _parse_iw_link(iface_name, link_raw)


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


def _find_wlan_iface(raw: str) -> Optional[str]:
    """Return the first wireless interface name from 'iw dev' output."""
    for line in raw.splitlines():
        m = re.match(r'^\s+Interface\s+(\S+)', line)
        if m:
            return m.group(1)
    return None


def _parse_iw_link(iface_name: str, raw: str) -> WifiIfaceResult:
    """Parse 'iw dev <iface> link' output."""
    result = WifiIfaceResult()

    if not raw.strip() or "not connected" in raw.lower():
        result.warnings.append(f"{iface_name} is not connected to any network")
        return result

    iface = WifiIface(connected=True)

    for line in raw.splitlines():
        ls = line.strip()

        m = re.match(r'^Connected to ([0-9a-f:]{17})', ls, re.I)
        if m:
            iface.bssid = m.group(1)

        m = re.match(r'^SSID:\s*(.+)$', ls)
        if m:
            iface.ssid = m.group(1)

        m = re.match(r'^freq:\s*(\d+)', ls)
        if m:
            iface.band, iface.channel = _freq_to_band_channel(int(m.group(1)))

        m = re.match(r'^signal:\s*(-[\d.]+)\s*dBm', ls)
        if m:
            iface.rssi = int(float(m.group(1)))
            iface.signal_pct = _rssi_to_pct(iface.rssi)

        m = re.match(r'^rx bitrate:\s*([\d.]+)', ls)
        if m:
            iface.rx_mbps = float(m.group(1))

    if not iface.ssid:
        result.warnings.append(f"{iface_name} connected but SSID could not be parsed")
        return result

    result.iface = iface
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
        dev_raw    = detect.run(cmd_windows=[], cmd_linux=["iw", "dev"])
        iface_name = _find_wlan_iface(dev_raw)
        if not iface_name:
            result = NetworksResult()
            result.warnings.append("no wireless interface found for scan")
            return result
        scan_raw = detect.run(
            cmd_windows=[],
            cmd_linux=["iw", "dev", iface_name, "scan"],
            timeout=20,
        )
        return _parse_iw_scan(scan_raw)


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
    """Parse 'iw dev <iface> scan' output. Requires root / CAP_NET_ADMIN."""
    result = NetworksResult()

    if not raw.strip():
        result.warnings.append("iw scan produced no output — may require root (sudo)")
        return result

    networks_by_ssid: dict[str, Network] = {}
    current_mac: Optional[str]   = None
    current_ssid: Optional[str]  = None
    current_freq: Optional[int]  = None
    current_signal: Optional[float] = None

    def _flush() -> None:
        nonlocal current_mac, current_ssid, current_freq, current_signal
        if current_mac is None:
            return
        ssid  = current_ssid or ""
        band, channel = _freq_to_band_channel(current_freq) if current_freq else (None, None)
        bssid = BssidInfo(
            mac=current_mac,
            signal_pct=_rssi_to_pct(int(current_signal)) if current_signal is not None else None,
            band=band,
            channel=channel,
        )
        if ssid not in networks_by_ssid:
            networks_by_ssid[ssid] = Network(ssid=ssid)
        networks_by_ssid[ssid].bssids.append(bssid)
        current_mac = current_ssid = current_freq = current_signal = None

    for line in raw.splitlines():
        ls = line.strip()

        m = re.match(r'^BSS ([0-9a-f:]{17})', ls, re.I)
        if m:
            _flush()
            current_mac = m.group(1)
            continue

        if current_mac is None:
            continue

        m = re.match(r'^freq:\s*(\d+)', ls)
        if m:
            current_freq = int(m.group(1))
            continue

        m = re.match(r'^signal:\s*(-[\d.]+)\s*dBm', ls)
        if m:
            current_signal = float(m.group(1))
            continue

        m = re.match(r'^SSID:\s*(.*)', ls)
        if m:
            current_ssid = m.group(1).strip() or None

    _flush()

    result.networks = list(networks_by_ssid.values())
    if not result.networks:
        result.warnings.append("no networks found in scan output")

    return result


# ── Helpers ───────────────────────────────────────────────────────────────────

def _rssi_to_pct(rssi: int) -> int:
    """Convert RSSI dBm to approximate signal percentage (0–100)."""
    return max(0, min(100, 2 * (rssi + 100)))


def _freq_to_band_channel(freq: int) -> tuple[str, Optional[int]]:
    """Convert frequency in MHz to (band label, channel number)."""
    if freq < 3000:
        return "2.4 GHz", round((freq - 2407) / 5)
    elif freq < 5950:
        return "5 GHz", round((freq - 5000) / 5)
    else:
        return "6 GHz", round((freq - 5950) / 5)
