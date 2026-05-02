"""
Live network probes — the only module that makes actual network calls.

Each function shells out once, parses the result into a dataclass, and
returns it. No side effects, no logging, no printing.

Windows/WSL2 ping output differs from Linux ping output — separate parse
functions handle each format, both returning the same PingResult shape.
nslookup output is consistent across platforms so one parser handles both.
"""

import re
from netdiag import detect
from netdiag.models import PingResult, DnsResult, TraceResult, Hop


# ── Ping ─────────────────────────────────────────────────────────────────────

def ping_host(host: str, count: int = 5) -> PingResult:
    if detect.IS_WINDOWS_STACK:
        raw = detect.run(
            cmd_windows=["ping.exe", "-n", str(count), host],
            cmd_linux=[],
            timeout=count * 4 + 5,
        )
        return _parse_windows_ping(host, raw)
    else:
        raw = detect.run(
            cmd_windows=[],
            cmd_linux=["ping", "-c", str(count), host],
            timeout=count * 4 + 5,
        )
        return _parse_linux_ping(host, raw)


def _parse_windows_ping(host: str, raw: str) -> PingResult:
    """
    Parse Windows ping.exe output.

    Key lines:
      Packets: Sent = 4, Received = 3, Lost = 1 (25% loss),
      Minimum = 64ms, Maximum = 153ms, Average = 95ms
    """
    result = PingResult(host=host)

    if not raw.strip():
        result.warnings.append(f"ping.exe produced no output for {host}")
        return result

    m = re.search(r'Sent = (\d+), Received = (\d+)', raw)
    if m:
        result.sent = int(m.group(1))
        result.received = int(m.group(2))
        result.loss_pct = (result.sent - result.received) / result.sent * 100
        result.reachable = result.received > 0
    else:
        result.warnings.append("could not parse packet statistics from ping output")
        return result

    m = re.search(r'Average = (\d+)ms', raw)
    if m:
        result.avg_ms = float(m.group(1))

    return result


def _parse_linux_ping(host: str, raw: str) -> PingResult:
    """
    Parse Linux ping output.

    Key lines:
      4 packets transmitted, 3 received, 25% packet loss
      rtt min/avg/max/mdev = 64.1/95.4/153.7/32.1 ms
    """
    result = PingResult(host=host)

    if not raw.strip():
        result.warnings.append(f"ping produced no output for {host}")
        return result

    m = re.search(r'(\d+) packets transmitted, (\d+) received', raw)
    if m:
        result.sent = int(m.group(1))
        result.received = int(m.group(2))
        result.loss_pct = (result.sent - result.received) / result.sent * 100
        result.reachable = result.received > 0
    else:
        result.warnings.append("could not parse packet statistics from ping output")
        return result

    m = re.search(r'rtt .* = [\d.]+/([\d.]+)/', raw)
    if m:
        result.avg_ms = float(m.group(1))

    return result


# ── DNS ──────────────────────────────────────────────────────────────────────

def check_dns(host: str = "google.com") -> DnsResult:
    """
    nslookup output format is consistent across Windows and Linux,
    so one parse function handles both. The executable name differs.
    """
    raw = detect.run(
        cmd_windows=["nslookup.exe", host],
        cmd_linux=["nslookup", host],
        timeout=8,
    )
    return _parse_nslookup(host, raw)


def _parse_nslookup(host: str, raw: str) -> DnsResult:
    """
    Parse nslookup output.

    Structure: server info block, then answer block starting with 'Name:'.
    We skip the server block and grab the first IPv4 address after 'Name:'.

      Server:  dns.google
      Address:  8.8.8.8        ← this is the DNS server, not the answer

      Name:    google.com
      Addresses:  142.250.x.x  ← this is the answer we want
    """
    result = DnsResult(host=host)

    if not raw.strip():
        result.warnings.append(f"nslookup produced no output for {host}")
        return result

    found_name = False
    for line in raw.splitlines():
        ls = line.strip()
        if re.match(r'^Name\s*:', ls):
            found_name = True
        elif found_name:
            m = re.search(r'(\d+\.\d+\.\d+\.\d+)', ls)
            if m:
                result.resolved = True
                result.address = m.group(1)
                break

    if not result.resolved:
        if "can't find" in raw.lower() or "NXDOMAIN" in raw:
            result.warnings.append(f"{host} does not exist (NXDOMAIN)")
        elif "server" in raw.lower() and "failed" in raw.lower():
            result.warnings.append("DNS server failed to respond")
        else:
            result.warnings.append(f"could not resolve {host}")

    return result


# ── Traceroute ────────────────────────────────────────────────────────────────

def trace_route(host: str, max_hops: int = 15) -> TraceResult:
    """
    Trace the path to host, returning each hop as a structured result.

    Slower than ping — only called when gateway is reachable but internet
    is not, to pinpoint which upstream device is the failure point.
    """
    if detect.IS_WINDOWS_STACK:
        raw = detect.run(
            cmd_windows=["tracert.exe", "-d", "-h", str(max_hops), host],
            cmd_linux=[],
            timeout=max_hops * 6 + 5,
        )
        return _parse_tracert(host, raw)
    else:
        raw = detect.run(
            cmd_windows=[],
            cmd_linux=["traceroute", "-n", "-m", str(max_hops), host],
            timeout=max_hops * 6 + 5,
        )
        return _parse_traceroute(host, raw)


def _parse_tracert(host: str, raw: str) -> TraceResult:
    """
    Parse Windows tracert -d output.

    Normal hop:  '  1     2 ms     3 ms     2 ms  192.168.0.1'
    Timeout hop: '  2     *        *        *     Request timed out.'
    """
    result = TraceResult(host=host)

    if not raw.strip():
        result.warnings.append(f"tracert produced no output for {host}")
        return result

    for line in raw.splitlines():
        # Match hop number at start of line
        m = re.match(r'^\s*(\d+)\s+', line)
        if not m:
            continue

        hop_num = int(m.group(1))

        if "timed out" in line.lower() or re.match(r'^\s*\d+\s+\*\s+\*\s+\*', line):
            result.hops.append(Hop(number=hop_num, timed_out=True))
            continue

        ip_match = re.search(r'(\d+\.\d+\.\d+\.\d+)', line)
        ms_matches = re.findall(r'(\d+)\s*ms', line)
        avg = sum(int(x) for x in ms_matches) / len(ms_matches) if ms_matches else None

        result.hops.append(Hop(
            number=hop_num,
            ip=ip_match.group(1) if ip_match else None,
            avg_ms=avg,
        ))

    if not result.hops:
        result.warnings.append("no hops parsed from tracert output")

    return result


def _parse_traceroute(host: str, raw: str) -> TraceResult:
    """
    Parse Linux traceroute -n output.

    Normal hop:  ' 1  192.168.0.1  2.345 ms  2.123 ms  2.456 ms'
    Timeout hop: ' 2  * * *'
    """
    result = TraceResult(host=host)

    if not raw.strip():
        result.warnings.append(f"traceroute produced no output for {host}")
        return result

    for line in raw.splitlines():
        m = re.match(r'^\s*(\d+)\s+', line)
        if not m:
            continue

        hop_num = int(m.group(1))

        if re.match(r'^\s*\d+\s+(\*\s*)+$', line.strip()):
            result.hops.append(Hop(number=hop_num, timed_out=True))
            continue

        ip_match = re.search(r'(\d+\.\d+\.\d+\.\d+)', line)
        ms_matches = re.findall(r'([\d.]+)\s*ms', line)
        avg = sum(float(x) for x in ms_matches) / len(ms_matches) if ms_matches else None

        result.hops.append(Hop(
            number=hop_num,
            ip=ip_match.group(1) if ip_match else None,
            avg_ms=avg,
        ))

    if not result.hops:
        result.warnings.append("no hops parsed from traceroute output")

    return result
