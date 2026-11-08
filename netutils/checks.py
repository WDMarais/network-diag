"""
Live network probes — the only module that makes actual network calls.

Each function shells out once, parses the result into a dataclass, and
returns it. No side effects, no logging, no printing.

Windows/WSL2 ping output differs from Linux ping output — separate parse
functions handle each format, both returning the same PingResult shape.
nslookup output is consistent across platforms so one parser handles both.
"""

import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional
from netutils import detect, nix
from netutils.models import PingResult, DnsResult, TraceResult, Hop, PmtuResult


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


def ping_from_linux(host: str, count: int = 3) -> PingResult:
    """WSL: the same ping from the Linux side, which doesn't go through interop."""
    raw = nix.run(["ping", "-c", str(count), "-W", "2", host], timeout=count * 3 + 2)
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
        result.no_output = True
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

def check_dns_system(host: str = "google.com") -> DnsResult:
    """
    Resolve through the OS resolver, the path browsers actually use.

    Bare nslookup is not that path: it asks the first adapter's DNS server
    directly, which a VPN's leak protection may block while the VPN's own
    resolver works fine, so it reports DNS down when it isn't. On the Windows
    stack Resolve-DnsName goes through the Windows DNS client; on Linux
    getent goes through nsswitch/systemd-resolved.
    """
    if detect.IS_WINDOWS_STACK:
        return _resolve_in_powershell(host, ["system"])[0]
    start = time.monotonic()
    raw = detect.run(cmd_windows=[], cmd_linux=["getent", "ahostsv4", host], timeout=8)
    result = _parse_first_ipv4(host, raw)
    result.elapsed_ms = int((time.monotonic() - start) * 1000)
    return result


def check_dns_server(host: str, server: str) -> DnsResult:
    """Ask one specific DNS server, with a short timeout so dead servers fail fast."""
    start = time.monotonic()
    raw = detect.run(
        cmd_windows=["nslookup.exe", "-timeout=2", "-retry=1", host, server],
        cmd_linux=["nslookup", "-timeout=2", "-retry=1", host, server],
        timeout=6,
    )
    result = _parse_nslookup(host, raw)
    result.server = server
    result.elapsed_ms = int((time.monotonic() - start) * 1000)
    return result


def probe_dns_servers(host: str, servers: list[str]) -> list[DnsResult]:
    """Query every server in parallel; results come back in the order given."""
    if not servers:
        return []
    if detect.PLATFORM == "wsl2":
        results = _resolve_in_powershell(host, servers)
        silent = [r.server for r in results if not r.resolved]
        return _mark_blocked(results, _ask_from_linux(host, silent))
    if detect.IS_WINDOWS_STACK:
        return _resolve_in_powershell(host, servers)
    with ThreadPoolExecutor(max_workers=len(servers)) as pool:
        return list(pool.map(lambda s: check_dns_server(host, s), servers))


# One powershell.exe start-up (seconds under load) covers every query; each query is
# timed inside PowerShell, so the figures are the resolver's, not the start-up's.
_PS_DNS_CAP = 25
_SAFE_NAME = re.compile(r"^[\w.:-]+$")


def _resolve_in_powershell(host: str, servers: list[str]) -> list[DnsResult]:
    """Resolve host via each server ('system' = the Windows DNS client) in one
    PowerShell call, the queries running in parallel in a runspace pool."""
    raw = detect.run(cmd_windows=["powershell.exe", "-NoProfile", "-Command",
                                  _ps_dns_script(host, servers)],
                     cmd_linux=[], timeout=_PS_DNS_CAP)
    return _parse_ps_dns(host, servers, raw)


def _ask_from_linux(host: str, servers: list[str]) -> dict[str, DnsResult]:
    """WSL only: ask servers from the Linux side, which the Windows firewall doesn't filter."""
    if not servers:
        return {}
    def ask(server: str) -> DnsResult:
        raw = nix.run(["nslookup", "-timeout=2", "-retry=1", host, server], timeout=6)
        return _parse_nslookup(host, raw)
    with ThreadPoolExecutor(max_workers=len(servers)) as pool:
        return dict(zip(servers, pool.map(ask, servers)))


def _mark_blocked(results: list[DnsResult], from_linux: dict[str, DnsResult]) -> list[DnsResult]:
    """A server silent from Windows that answers from Linux is blocked, not dead."""
    for r in results:
        if not r.resolved and r.server in from_linux and from_linux[r.server].resolved:
            r.blocked_on_windows = True
    return results


def _ps_dns_script(host: str, servers: list[str]) -> str:
    """The one-line script; names are checked, since they are spliced into it."""
    for name in [host, *servers]:
        if not _SAFE_NAME.match(name):
            raise ValueError(f"not a host name or address: {name!r}")
    quoted = ",".join(f"'{s}'" for s in servers)
    return (
        "$q={param($h,$s) Import-Module DnsClient; $sw=[Diagnostics.Stopwatch]::StartNew(); "
        "if($s -eq 'system'){$r=Resolve-DnsName $h -Type A -DnsOnly -ErrorAction SilentlyContinue}"
        "else{$r=Resolve-DnsName $h -Type A -DnsOnly -Server $s -QuickTimeout -ErrorAction SilentlyContinue}; "
        "$a=($r|Where-Object IPAddress|Select-Object -First 1).IPAddress; "
        "\"{0}`t{1}`t{2}\" -f $s,$sw.ElapsedMilliseconds,$a}; "
        f"$p=[runspacefactory]::CreateRunspacePool(1,{len(servers)}); $p.Open(); "
        f"$j=@(foreach($s in @({quoted})){{$ps=[powershell]::Create(); $ps.RunspacePool=$p; "
        f"[void]$ps.AddScript($q).AddArgument('{host}').AddArgument($s); ,@($ps,$ps.BeginInvoke())}}); "
        "foreach($x in $j){$x[0].EndInvoke($x[1])}"
    )


def _parse_ps_dns(host: str, servers: list[str], raw: str) -> list[DnsResult]:
    """One `server<TAB>ms<TAB>address` line per server, back in the order asked.
    A server with no line (PowerShell timed out or failed) has no time at all."""
    lines: dict[str, tuple[int, str]] = {}
    for line in raw.splitlines():
        parts = line.rstrip("\r").split("\t")
        if len(parts) == 3 and parts[1].isdigit():
            lines[parts[0]] = (int(parts[1]), parts[2].strip())
    results = []
    for s in servers:
        r = DnsResult(host=host, server=None if s == "system" else s, no_output=not raw.strip())
        if s not in lines:
            r.warnings.append(f"no result from PowerShell for {s}")
        else:
            r.elapsed_ms, address = lines[s]
            if address:
                r.resolved, r.address = True, address
            else:
                r.warnings.append(f"could not resolve {host}")
        results.append(r)
    return results


def _parse_first_ipv4(host: str, raw: str) -> DnsResult:
    """First IPv4 address in the output, for Resolve-DnsName and getent ahostsv4."""
    result = DnsResult(host=host)
    m = re.search(r'^\s*(\d+\.\d+\.\d+\.\d+)\b', raw, re.MULTILINE)
    if m:
        result.resolved = True
        result.address = m.group(1)
    else:
        result.warnings.append(f"system resolver could not resolve {host}")
    return result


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
        if result.server is None and not found_name:
            m = re.match(r'^Address\s*:\s*(\d+\.\d+\.\d+\.\d+)', ls)
            if m:
                result.server = m.group(1)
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


# ── Path MTU ──────────────────────────────────────────────────────────────────
#
# The other checks use the Windows stack on WSL2 (ping.exe etc.) because the
# .exe tools see real hardware. The MTU black-hole is the deliberate exception:
# it lives on the WSL 'eth0' interface, which ping.exe — running on the Windows
# host with its own adapter — cannot see. So on WSL2 this probe behaves like
# native Linux (ip + ping -M do), and only genuine Windows uses ping.exe.

_MTU_OVERHEAD = 28    # ICMP echo header (8) + IPv4 header (20); MTU = payload + 28
_PMTU_FLOOR   = 1200  # below this the path is broken, not merely mistuned — don't probe lower
_PMTU_CEIL    = 1500  # standard Ethernet MTU; nothing on these links exceeds it


def probe_pmtu(host: str = "8.8.8.8", iface: Optional[str] = None) -> PmtuResult:
    """
    Find the real path MTU with a don't-fragment ping search and compare it to
    the MTU configured on the local interface. See PmtuResult for what a
    black-hole means.

    Runs several pings (a binary search), so it is heavier than the other
    checks — callers gate it behind an already-reachable internet and skip it
    in --fast mode.
    """
    if detect.PLATFORM == "windows":
        return _probe_pmtu_windows(host)
    return _probe_pmtu_linux(host, iface)


def _probe_pmtu_linux(host: str, iface: Optional[str]) -> PmtuResult:
    from netutils import nix

    result = PmtuResult(host=host)

    if iface is None:
        iface = _parse_iface_linux(nix.run(["ip", "-o", "route", "get", host], timeout=4))
    result.iface = iface

    if iface:
        result.configured_mtu = _parse_iface_mtu_linux(
            nix.run(["ip", "-o", "link", "show", iface], timeout=4)
        )

    ceil = result.configured_mtu or _PMTU_CEIL
    result.path_mtu = _search_path_mtu(
        lambda mtu: _df_ping_passed_linux(
            nix.run(
                ["ping", "-c", "1", "-W", "2", "-M", "do", "-s", str(mtu - _MTU_OVERHEAD), host],
                timeout=4,
            )
        ),
        floor=_PMTU_FLOOR,
        ceil=ceil,
    )
    _finish_pmtu(result)
    return result


def _probe_pmtu_windows(host: str) -> PmtuResult:
    from netutils import win

    result = PmtuResult(host=host)
    result.configured_mtu = _parse_subinterface_mtu_windows(
        win.run(["netsh.exe", "interface", "ipv4", "show", "subinterfaces"], timeout=6)
    )

    ceil = result.configured_mtu or _PMTU_CEIL
    result.path_mtu = _search_path_mtu(
        lambda mtu: _df_ping_passed_windows(
            win.run(
                ["ping.exe", "-n", "1", "-f", "-l", str(mtu - _MTU_OVERHEAD), host],
                timeout=4,
            )
        ),
        floor=_PMTU_FLOOR,
        ceil=ceil,
    )
    _finish_pmtu(result)
    return result


def _finish_pmtu(result: PmtuResult) -> None:
    """Shared verdict logic once path_mtu has been searched."""
    if result.path_mtu is None:
        result.warnings.append(
            f"no DF ping reached {result.host} even at {_PMTU_FLOOR} MTU — "
            "path may be down or blocking all ICMP, so MTU could not be measured"
        )
        return

    result.reachable = True
    if result.configured_mtu is not None and result.path_mtu < result.configured_mtu:
        result.blackhole = True


def _search_path_mtu(ok: Callable[[int], bool], floor: int, ceil: int) -> Optional[int]:
    """
    Largest MTU in [floor, ceil] for which ok(mtu) is True, by binary search.

    Relies on MTU monotonicity: if a packet of size N gets through, every
    smaller packet does too. Returns None when even `floor` fails.
    """
    if floor > ceil:
        floor = ceil
    if not ok(floor):
        return None
    if ok(ceil):
        return ceil
    lo, hi = floor, ceil        # invariant: ok(lo) True, ok(hi) False
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if ok(mid):
            lo = mid
        else:
            hi = mid
    return lo


def _parse_iface_linux(raw: str) -> Optional[str]:
    """Pull the egress interface from `ip -o route get <host>` output.

    e.g. '8.8.8.8 via 192.168.0.1 dev eth0 src 192.168.0.113 ...' → 'eth0'
    """
    m = re.search(r'\bdev\s+(\S+)', raw)
    return m.group(1) if m else None


def _parse_iface_mtu_linux(raw: str) -> Optional[int]:
    """Pull the MTU from `ip -o link show <iface>` output.

    e.g. '2: eth0: <...> mtu 1420 qdisc ...' → 1420
    """
    m = re.search(r'\bmtu\s+(\d+)', raw)
    return int(m.group(1)) if m else None


def _df_ping_passed_linux(raw: str) -> bool:
    """True when a Linux `ping -M do` echo actually returned.

    A too-big packet prints 'ping: local error: message too long' and
    '0 received'; a black-holed one just times out ('0 received'). Both fail.
    """
    return re.search(r'\b1 received\b', raw) is not None


def _df_ping_passed_windows(raw: str) -> bool:
    """True when a Windows `ping -f` echo actually returned.

    A too-big packet yields an ICMP error reply 'Packet needs to be fragmented
    but DF set.' — which has no 'TTL=' — so keying on TTL= excludes it.
    """
    return "TTL=" in raw and "fragmented" not in raw.lower()


def _parse_subinterface_mtu_windows(raw: str) -> Optional[int]:
    """
    Pull the effective MTU from `netsh interface ipv4 show subinterfaces`.

    Columns:  MTU  MediaSenseState  BytesIn  BytesOut  Interface
    We take the smallest non-loopback MTU >= 576 — the internet-facing
    interface is the binding constraint, and loopback's 4-billion MTU is noise.
    """
    mtus = []
    for line in raw.splitlines():
        m = re.match(r'\s*(\d+)\s+\d+\s+\d+\s+\d+\s+(\S.*)$', line)
        if not m:
            continue
        name = m.group(2).strip().lower()
        if "loopback" in name:
            continue
        mtu = int(m.group(1))
        if mtu >= 576:
            mtus.append(mtu)
    return min(mtus) if mtus else None
