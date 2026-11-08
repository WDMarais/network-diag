"""
Orchestration layer — runs all checks in order, stops at the first failure,
and assembles a DiagnosticReport.

Also owns render(): formats a report for human terminal output.
The CLI calls run() then either render() or json.dumps(dataclasses.asdict(report)).

Check order mirrors the network layer stack:
  link (IP) → gateway → internet → DNS
Fixing a lower layer often makes higher-layer failures disappear,
so there is no point running DNS checks when the gateway is unreachable.
"""

import dataclasses
import os
from datetime import datetime
from typing import Optional

from netutils import detect, checks, steps
from netutils import display as d
from netutils.models import (
    Adapter, AdaptersResult, WifiIfaceResult, NetworksResult,
    PingResult, DnsResult, TraceResult, PmtuResult, DiagnosticReport,
)
from netutils.parsers import adapters as adapters_parser
from netutils.parsers import wifi as wifi_parser


# ── Thresholds ────────────────────────────────────────────────────────────────

_SIGNAL_WARN    = 40    # % below this → degraded
_GW_LOSS_WARN   = 15    # % above this → degraded
_LATENCY_WARN   = 150   # ms above this → degraded
_INET_LOSS_WARN = 10    # % above this → warn in render

# ── Adapter display ───────────────────────────────────────────────────────────

_ADAPTER_COL   = 34
_VPN_NAMES     = ("NordLynx", "OpenVPN", "Wintun", "TAP-Nord")
_VIRTUAL_NAMES = ("vEthernet", "Local Area Connection", "Bluetooth")
_SKIP_NAMES    = _VPN_NAMES + _VIRTUAL_NAMES


# ── run() ─────────────────────────────────────────────────────────────────────

def run(skip_scan: bool = False, fast: bool = False) -> DiagnosticReport:
    ping_count = 4 if fast else 6
    timestamp  = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    warnings   = []
    busy = _busy_note()
    if busy:
        warnings.append(busy)

    # ── Gather passive data ──
    adapters_result = adapters_parser.get()
    wifi_result     = wifi_parser.get_interface()
    networks_result = wifi_parser.get_networks() if not skip_scan else None

    warnings.extend(adapters_result.warnings)
    warnings.extend(wifi_result.warnings)
    if networks_result:
        warnings.extend(networks_result.warnings)

    primary = _primary_adapter(adapters_result)

    def _report(status, layer, guidance, **kwargs):
        return DiagnosticReport(
            timestamp=timestamp,
            platform=detect.PLATFORM,
            status=status,
            failure_layer=layer,
            adapters=adapters_result,
            wifi=wifi_result,
            networks=networks_result,
            gateway_ping=kwargs.get("gateway_ping"),
            internet_ping=kwargs.get("internet_ping"),
            dns=kwargs.get("dns"),
            trace=kwargs.get("trace"),
            guidance=guidance,
            pmtu=kwargs.get("pmtu"),
            dns_servers=kwargs.get("dns_servers", []),
            warnings=warnings,
        )

    # A Windows tool that printed nothing (WSL interop failing, often under load) shows
    # nothing about the network: say so, with a ping from Linux as the evidence, rather
    # than reading the silence as a layer being down.
    def _silent(result) -> bool:
        return detect.PLATFORM == "wsl2" and result.no_output

    def _tools_silent(tool, layer, **kwargs):
        linux = checks.ping_from_linux("8.8.8.8")
        return _report("interop", layer, steps.for_windows_tools_silent(tool, linux), **kwargs)

    # ── Layer 1: link / IP ──
    if _silent(adapters_result):
        return _tools_silent("ipconfig.exe", "link")

    if primary is None or not primary.connected:
        return _report("offline", "link", steps.for_no_adapter())

    if not primary.ip or primary.is_apipa():
        return _report("offline", "link", steps.for_no_ip())

    # ── Layer 2: gateway ──
    if not primary.gateway:
        return _report("offline", "gateway", steps.for_gateway_unreachable())

    gw = checks.ping_host(primary.gateway, count=ping_count)
    warnings.extend(gw.warnings)

    if _silent(gw):
        return _tools_silent("ping.exe", "gateway")
    if not gw.reachable:
        return _report("offline", "gateway", steps.for_gateway_unreachable(),
                       gateway_ping=gw)

    # ── Layer 3: internet ──
    inet = checks.ping_host("8.8.8.8", count=ping_count)
    warnings.extend(inet.warnings)

    if _silent(inet):
        return _tools_silent("ping.exe", "internet", gateway_ping=gw)
    if not inet.reachable:
        trace = checks.trace_route("8.8.8.8")
        warnings.extend(trace.warnings)
        guidance = steps.for_internet_unreachable(
            trace=trace, gateway_ip=primary.gateway
        )
        return _report("offline", "internet", guidance,
                       gateway_ping=gw, internet_ping=inet, trace=trace)

    # ── Layer 4: DNS ──
    # The verdict comes from the system resolver; the per-server probes only
    # explain it (e.g. a VPN blocking every resolver but its own).
    dns = checks.check_dns_system("google.com")
    warnings.extend(dns.warnings)
    dns_servers = [] if fast else checks.probe_dns_servers(
        "google.com", _dns_candidates(adapters_result))

    if _silent(dns):
        return _tools_silent("powershell.exe", "dns", gateway_ping=gw, internet_ping=inet)
    if not dns.resolved:
        return _report("offline", "dns", steps.for_dns_failed(),
                       gateway_ping=gw, internet_ping=inet, dns=dns,
                       dns_servers=dns_servers)

    # ── Path MTU — heavier (a ping search), so only when reachable, not in --fast ──
    pmtu = None
    if not fast:
        pmtu = checks.probe_pmtu("8.8.8.8")
        warnings.extend(pmtu.warnings)

    # ── Connected — assess quality ──
    iface      = wifi_result.iface
    signal_pct = iface.signal_pct if iface else None
    loss_pct   = gw.loss_pct
    avg_ms     = inet.avg_ms
    blackhole  = pmtu is not None and pmtu.blackhole

    degraded = (
        (signal_pct is not None and signal_pct < _SIGNAL_WARN) or
        loss_pct > _GW_LOSS_WARN or
        (avg_ms is not None and avg_ms > _LATENCY_WARN) or
        blackhole
    )

    status = "degraded" if degraded else "connected"
    # A black-hole is silent and specific — prefer its guidance over the generic
    # WiFi-quality advice, which would send the user chasing the wrong thing.
    if blackhole:
        guidance = steps.for_mtu_blackhole(pmtu)
    elif degraded:
        guidance = steps.for_degraded(loss_pct, signal_pct, avg_ms)
    else:
        guidance = None

    return _report(status, None, guidance,
                   gateway_ping=gw, internet_ping=inet, dns=dns, pmtu=pmtu,
                   dns_servers=dns_servers)


# ── render() ─────────────────────────────────────────────────────────────────

def render(report: DiagnosticReport) -> None:
    """Print a formatted diagnostic report to stdout."""

    print(f"\n{d.bar()}")
    print(f"  {d.bold('NETWORK DIAGNOSTIC')}  {d.dim(report.timestamp)}")
    print(f"{d.bar()}\n")

    _render_adapters(report)
    _render_wifi(report)
    if report.networks:
        _render_networks(report)
    _render_connectivity(report)
    _render_footer(report)


def _adapter_row(fn, name: str, detail: str) -> None:
    print(f"  {fn(d.pad(name, _ADAPTER_COL) + ' ' + detail)}")


def _render_adapters(report: DiagnosticReport) -> None:
    print(d.bold("ADAPTERS"))
    for adapter in report.adapters.adapters:
        is_vpn     = any(x in adapter.name for x in _VPN_NAMES)
        is_virtual = any(x in adapter.name for x in _VIRTUAL_NAMES)

        if is_virtual:
            continue
        elif not adapter.connected:
            if is_vpn:
                continue
            _adapter_row(d.err, adapter.name, d.dim("disconnected"))
        elif is_vpn:
            if adapter.gateway:
                _adapter_row(d.ok,   adapter.name, f"{adapter.ip}  gw {adapter.gateway}")
            else:
                _adapter_row(d.warn, adapter.name, f"{adapter.ip}  (tunnel not active)")
        else:
            gw = f"  gw {adapter.gateway}" if adapter.gateway else ""
            if adapter.is_apipa():
                _adapter_row(d.warn, adapter.name, f"{adapter.ip} (APIPA — DHCP failed)")
            else:
                _adapter_row(d.ok,   adapter.name, f"{adapter.ip}{gw}")
    print()


def _render_wifi(report: DiagnosticReport) -> None:
    iface = report.wifi.iface
    if not iface:
        return
    print(d.bold("WI-FI"))
    sig  = d.signal(iface.signal_pct)
    rssi = d.rssi(iface.rssi)
    band = iface.band or "?"
    ch   = f"  ch {iface.channel}" if iface.channel else ""
    rx   = f"  rx {iface.rx_mbps:.0f} Mbps" if iface.rx_mbps else ""
    print(f"  Connected: {d.bold(iface.ssid)}  {sig}{rssi}")
    print(f"  {d.dim(f'{band}{ch}{rx}  {iface.bssid}')}")
    print()


def _render_networks(report: DiagnosticReport) -> None:
    networks = report.networks.networks
    connected_ssid = report.wifi.iface.ssid if report.wifi.iface else None
    print(d.bold(f"VISIBLE NETWORKS  {d.dim(f'({len(networks)} found)')}"))

    for net in sorted(networks, key=lambda n: n.best_signal() or 0, reverse=True):
        marker = f"\033[96m→\033[0m" if net.ssid == connected_ssid else " "
        best   = max(net.bssids, key=lambda b: b.signal_pct or 0) if net.bssids else None
        sig    = d.signal(best.signal_pct) if best else d.dim("?")
        band   = best.band or "?" if best else "?"
        ch     = f"ch {best.channel}" if best and best.channel else ""
        sta    = f"  {best.stations} clients" if best and best.stations is not None else ""
        extra  = f"  +{len(net.bssids)-1} BSSID" if len(net.bssids) > 1 else ""
        ssid   = net.ssid if net.ssid else d.dim("(hidden)")
        print(f"  {marker} {ssid:<28} {sig:<20} {d.dim(f'{band}  {ch}{sta}{extra}')}")
    print()


def _render_connectivity(report: DiagnosticReport) -> None:
    print(d.bold("CONNECTIVITY"))

    # When Windows tools didn't answer, the failing layer and those after it were not
    # read: say that, not that they are down.
    def failed(label: str, claim: str) -> None:
        if report.status == "interop":
            line = f"·  {label:<15} not read (Windows tools didn't answer)"
            print(f"  {d.dim(line)}")
        else:
            print(f"  {d.err(f'{label:<15} {claim}')}")

    # IP
    primary = _primary_adapter(report.adapters)
    if primary and primary.ip:
        fn = d.warn if primary.is_apipa() else d.ok
        print(f"  {fn(f'IP address      {primary.ip}')}")
    else:
        failed("IP address", "none")

    # Gateway
    gw = report.gateway_ping
    if gw:
        line = f"Gateway {gw.host}  {d.loss(gw.loss_pct)}  {d.latency(gw.avg_ms)}"
        print(f"  {d.warn(line) if gw.loss_pct > _GW_LOSS_WARN else d.ok(line)}")
    elif report.failure_layer in ("gateway", "link"):
        failed("Gateway", "unreachable")

    # Internet
    inet = report.internet_ping
    if inet:
        line = f"Internet (8.8.8.8)  {d.loss(inet.loss_pct)}  {d.latency(inet.avg_ms)}"
        print(f"  {d.warn(line) if inet.loss_pct > _INET_LOSS_WARN else d.ok(line)}")
    elif report.failure_layer == "internet":
        failed("Internet", "(8.8.8.8)  unreachable")

    # Trace summary (only when it ran)
    if report.trace and report.trace.hops:
        dead = report.trace.first_unreachable()
        last = report.trace.last_reachable_ip()
        if dead:
            print(f"  {d.warn(f'Traceroute      path dies at hop {dead}  (last alive: {last})')}")

    # DNS
    dns = report.dns
    if dns and dns.resolved:
        print(f"  {d.ok(f'DNS             {dns.host} → {dns.address}  (system, {dns.elapsed_ms}ms)')}")
    elif report.failure_layer == "dns":
        failed("DNS", f"failed to resolve {report.dns.host if report.dns else ''}")
    for s in report.dns_servers:
        if s.resolved:
            print(f"  {d.ok(f'  via {s.server:<15} {s.elapsed_ms}ms')}")
        elif s.blocked_on_windows:
            print(f"  {d.dim(f'·    via {s.server:<15} blocked on Windows (VPN leak protection?)')}")
        else:
            took = f" ({s.elapsed_ms}ms)" if s.elapsed_ms is not None else ""
            print(f"  {d.warn(f'  via {s.server:<15} no answer{took}')}")

    # Path MTU
    pmtu = report.pmtu
    if pmtu and pmtu.path_mtu:
        iface = pmtu.iface or "iface"
        if pmtu.blackhole:
            line = f"Path MTU        {pmtu.path_mtu}  ({iface} set to {pmtu.configured_mtu} — black-hole, {pmtu.wasted()} over)"
            print(f"  {d.warn(line)}")
        elif pmtu.configured_mtu:
            print(f"  {d.ok(f'Path MTU        {pmtu.path_mtu}  ({iface} matches path)')}")
        else:
            print(f"  {d.ok(f'Path MTU        {pmtu.path_mtu}')}")
    elif pmtu and pmtu.warnings:
        print(f"  {d.warn('Path MTU        could not measure (path blocked ICMP)')}")

    print()


def _render_footer(report: DiagnosticReport) -> None:
    print(d.bar())

    status_str = {
        "connected": f"\033[92mCONNECTED\033[0m",
        "degraded":  f"\033[93mCONNECTED — degraded\033[0m",
        "offline":   f"\033[91mOFFLINE\033[0m",
        "interop":   f"\033[93mWINDOWS TOOLS DIDN'T ANSWER\033[0m — network not judged",
    }.get(report.status, report.status)

    iface = report.wifi.iface
    via   = f"  via {d.bold(iface.ssid)}" if iface and iface.ssid else ""
    print(f"  Status: {status_str}{via}")

    if report.guidance:
        g = report.guidance
        print()
        print(f"  {d.bold(g.title)}")
        print(f"  {g.diagnosis}")
        if g.steps:
            print()
            for i, step in enumerate(g.steps, 1):
                print(f"  {d.dim(str(i) + '.')} {step}")
        if g.blockers:
            print()
            for blocker in g.blockers:
                print(f"  {d.warn(blocker)}")

    if report.warnings:
        print()
        for w in report.warnings:
            print(f"  {d.dim('note: ' + w)}")

    print(d.bar())
    print()


# ── helpers ───────────────────────────────────────────────────────────────────

_PUBLIC_RESOLVERS = ("1.1.1.1", "8.8.8.8")


def _busy_note() -> Optional[str]:
    """Load above the core count starves Windows too (WSL shares the CPUs), so every
    timing below runs slow and interop calls can fail."""
    try:
        load = os.getloadavg()[0]
    except OSError:
        return None
    cores = os.cpu_count() or 1
    return f"machine busy (load {load:.1f} on {cores} cores): timings may be inflated" \
        if load > cores else None


def _dns_candidates(adapters_result: AdaptersResult) -> list[str]:
    """DNS servers of every connected adapter (VPN included), then public resolvers; deduped."""
    servers = [s for a in adapters_result.adapters if a.connected for s in a.dns]
    servers.extend(_PUBLIC_RESOLVERS)
    return list(dict.fromkeys(servers))


def _primary_adapter(adapters_result: AdaptersResult) -> Optional[Adapter]:
    """WiFi preferred over ethernet; ignore virtual/VPN adapters."""
    candidates = [
        a for a in adapters_result.adapters
        if not any(x in a.name for x in _SKIP_NAMES)
    ]
    wifi = next((a for a in candidates if "Wi-Fi" in a.name and a.connected), None)
    eth  = next((a for a in candidates if "Ethernet" in a.name and a.connected), None)
    return wifi or eth
