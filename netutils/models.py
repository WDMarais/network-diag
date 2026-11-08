"""
Shared dataclasses for all diagnostic results.

Every result type carries a warnings list for anomalies the caller
should know about (unexpected output, skipped entries, etc.).
This keeps anomalies in the data rather than a logging side-channel,
so the display layer and --json output both see the full picture.
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Adapter:
    name: str
    description: str = ""
    ip: Optional[str] = None
    gateway: Optional[str] = None
    dns: list[str] = field(default_factory=list)
    dhcp: bool = True
    connected: bool = False

    def is_apipa(self) -> bool:
        """169.254.x.x means DHCP failed — self-assigned address, no router contact."""
        return self.ip is not None and self.ip.startswith("169.254.")


@dataclass
class AdaptersResult:
    adapters: list[Adapter] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    no_output: bool = False                 # the tool printed nothing (e.g. WSL interop failed)


@dataclass
class WifiIface:
    ssid: Optional[str] = None
    bssid: Optional[str] = None
    signal_pct: Optional[int] = None
    rssi: Optional[int] = None
    band: Optional[str] = None
    channel: Optional[int] = None
    rx_mbps: Optional[float] = None
    connected: bool = False


@dataclass
class WifiIfaceResult:
    iface: Optional[WifiIface] = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class BssidInfo:
    mac: str
    signal_pct: Optional[int] = None
    band: Optional[str] = None
    channel: Optional[int] = None
    stations: Optional[int] = None


@dataclass
class Network:
    ssid: str
    bssids: list[BssidInfo] = field(default_factory=list)

    def best_signal(self) -> Optional[int]:
        signals = [b.signal_pct for b in self.bssids if b.signal_pct is not None]
        return max(signals) if signals else None


@dataclass
class NetworksResult:
    networks: list[Network] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class PingResult:
    host: str
    sent: int = 0
    received: int = 0
    loss_pct: float = 100.0
    avg_ms: Optional[float] = None
    reachable: bool = False
    warnings: list[str] = field(default_factory=list)
    no_output: bool = False                 # the tool printed nothing (e.g. WSL interop failed)


@dataclass
class PmtuResult:
    """
    Path-MTU probe: the MTU configured on the local interface vs the largest
    MTU that actually traverses the path to a public host.

    When configured_mtu > path_mtu, oversized packets are dropped silently
    (no ICMP 'fragmentation needed' survives many VPN/NAT hops), so TCP stalls
    on bulk transfers while small packets sail through — the "connected but
    everything hangs" black-hole.
    """
    host: str
    iface: Optional[str] = None
    configured_mtu: Optional[int] = None   # MTU set on the local interface
    path_mtu: Optional[int] = None         # largest MTU that reaches the host
    blackhole: bool = False                # configured_mtu > path_mtu → silent drops
    reachable: bool = False                # did even the smallest probe get through
    warnings: list[str] = field(default_factory=list)

    def wasted(self) -> Optional[int]:
        """Bytes of MTU the interface claims but the path won't carry."""
        if self.configured_mtu is not None and self.path_mtu is not None:
            return self.configured_mtu - self.path_mtu
        return None


@dataclass
class Guidance:
    title: str
    diagnosis: str
    steps: list[str]
    blockers: list[str] = field(default_factory=list)


@dataclass
class DnsResult:
    host: str
    resolved: bool = False
    address: Optional[str] = None
    server: Optional[str] = None            # resolver that was asked (None = system resolver)
    elapsed_ms: Optional[int] = None
    warnings: list[str] = field(default_factory=list)
    # WSL: Windows got no answer but Linux did, so the Windows firewall (a VPN's
    # DNS leak protection) drops it; the server itself is alive.
    blocked_on_windows: bool = False
    no_output: bool = False                 # the tool printed nothing (e.g. WSL interop failed)


@dataclass
class Hop:
    number: int
    ip: Optional[str] = None       # None means timed out (* * *)
    avg_ms: Optional[float] = None
    timed_out: bool = False


@dataclass
class TraceResult:
    host: str
    hops: list[Hop] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def first_unreachable(self) -> Optional[int]:
        """Return the hop number where the path first goes dark, or None."""
        for hop in self.hops:
            if hop.timed_out:
                return hop.number
        return None

    def last_reachable_ip(self) -> Optional[str]:
        """Return the IP of the last hop that actually responded."""
        for hop in reversed(self.hops):
            if hop.ip:
                return hop.ip
        return None


@dataclass
class DiagnosticReport:
    timestamp: str
    platform: str
    status: str                          # "connected" | "degraded" | "offline"
    failure_layer: Optional[str]         # "link" | "gateway" | "internet" | "dns" | None

    adapters: AdaptersResult
    wifi: WifiIfaceResult
    networks: Optional[NetworksResult]   # None when --no-scan

    gateway_ping: Optional[PingResult]
    internet_ping: Optional[PingResult]
    dns: Optional[DnsResult]
    trace: Optional[TraceResult]         # only populated when internet is unreachable

    guidance: Optional[Guidance]
    pmtu: Optional[PmtuResult] = None    # only populated when connected (not in --fast)
    dns_servers: list[DnsResult] = field(default_factory=list)  # per-server probes (not in --fast)
    warnings: list[str] = field(default_factory=list)
