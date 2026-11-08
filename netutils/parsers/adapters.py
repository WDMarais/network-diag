"""
Parse network adapter information from OS-specific command output.

Windows/WSL2: parses ipconfig /all
Linux:        parses ip addr show + ip route
"""

import re
from netutils import detect
from netutils.models import Adapter, AdaptersResult

_SKIP = {"WSL", "Wi-Fi Direct", "Loopback"}

_SKIP_PREFIXES = ("lo", "docker", "br-", "veth", "virbr", "tun", "tap", "wg")


def get() -> AdaptersResult:
    """Fetch and parse adapter info for the current platform."""
    if detect.IS_WINDOWS_STACK:
        raw = detect.run(
            cmd_windows=["ipconfig.exe", "/all"],
            cmd_linux=[],
        )
        return _parse_ipconfig(raw)
    else:
        addr_raw  = detect.run(cmd_windows=[], cmd_linux=["ip", "addr", "show"])
        route_raw = detect.run(cmd_windows=[], cmd_linux=["ip", "route"])
        return _parse_ip_addr(addr_raw, route_raw)


def _parse_ipconfig(raw: str) -> AdaptersResult:
    """Parse Windows ipconfig /all output into a list of Adapters."""
    result = AdaptersResult(no_output=not raw.strip())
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


def _parse_ip_addr(addr_raw: str, route_raw: str = "") -> AdaptersResult:
    """Parse Linux 'ip addr show' + 'ip route' output into a list of Adapters."""
    result = AdaptersResult()

    if not addr_raw.strip():
        result.warnings.append("ip addr show produced no output")
        return result

    # Build gateway map from default routes: {iface_name: gateway_ip}
    gateways: dict[str, str] = {}
    for line in route_raw.splitlines():
        m = re.match(r'^default via (\d+\.\d+\.\d+\.\d+) dev (\S+)', line)
        if m:
            gateways[m.group(2)] = m.group(1)

    current: Adapter | None = None

    for line in addr_raw.splitlines():
        m = re.match(r'^\d+:\s+(\S+):\s+<([^>]*)>', line)
        if m:
            if current:
                result.adapters.append(current)
            name  = m.group(1)
            flags = m.group(2)
            if any(name.startswith(p) for p in _SKIP_PREFIXES):
                current = None
                continue
            current = Adapter(
                name=name,
                connected="LOWER_UP" in flags,
                gateway=gateways.get(name),
            )
            continue

        if current is None:
            continue

        m = re.match(r'^\s+inet\s+(\d+\.\d+\.\d+\.\d+)', line)
        if m:
            current.ip = m.group(1)
            current.connected = True

    if current:
        result.adapters.append(current)

    if not result.adapters:
        result.warnings.append("no usable network interfaces found")

    return result
