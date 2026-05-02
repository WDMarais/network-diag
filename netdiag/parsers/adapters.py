"""
Parse network adapter information from OS-specific command output.

Windows/WSL2: parses ipconfig /all
Linux:        parses ip addr show  (stub — returns empty result)
"""

import re
from netdiag import detect
from netdiag.models import Adapter, AdaptersResult

_SKIP = {"WSL", "Wi-Fi Direct", "Loopback"}


def get() -> AdaptersResult:
    """Fetch and parse adapter info for the current platform."""
    if detect.IS_WINDOWS_STACK:
        raw = detect.run(
            cmd_windows=["ipconfig.exe", "/all"],
            cmd_linux=[],
        )
        return _parse_ipconfig(raw)
    else:
        raw = detect.run(
            cmd_windows=[],
            cmd_linux=["ip", "addr", "show"],
        )
        return _parse_ip_addr(raw)


def _parse_ipconfig(raw: str) -> AdaptersResult:
    """Parse Windows ipconfig /all output into a list of Adapters."""
    result = AdaptersResult()
    current: Adapter | None = None

    for line in raw.splitlines():
        # Adapter header: starts at column 0, ends with ':'
        m = re.match(r'^(\S[^:]+):\s*$', line)
        if m:
            if current:
                result.adapters.append(current)
            name = m.group(1)
            if any(skip in name for skip in _SKIP):
                current = None
            else:
                current = Adapter(name=name)
            continue

        if current is None:
            continue

        ls = line.strip()

        if "Media State" in ls and "disconnected" in ls:
            current.connected = False
        elif "Description" in ls:
            m = re.search(r':\s*(.+)$', ls)
            if m:
                current.description = m.group(1).strip()
        elif "DHCP Enabled" in ls:
            current.dhcp = "Yes" in ls
        elif "IPv4 Address" in ls:
            m = re.search(r'(\d+\.\d+\.\d+\.\d+)', ls)
            if m:
                current.ip = m.group(1)
                current.connected = True
        elif "Default Gateway" in ls:
            m = re.search(r'(\d+\.\d+\.\d+\.\d+)', ls)
            if m:
                current.gateway = m.group(1)
        elif "DNS Servers" in ls:
            m = re.search(r'(\d+\.\d+\.\d+\.\d+)', ls)
            if m:
                current.dns.append(m.group(1))
        elif current.dns and re.match(r'^\d+\.\d+\.\d+\.\d+$', ls):
            current.dns.append(ls)

    if current:
        result.adapters.append(current)

    if not result.adapters:
        result.warnings.append("ipconfig produced no parseable adapter blocks")

    return result


def _parse_ip_addr(raw: str) -> AdaptersResult:
    """Parse Linux 'ip addr show' output into a list of Adapters. Stub."""
    result = AdaptersResult()
    result.warnings.append("Linux ip-addr parser not yet implemented")
    return result
