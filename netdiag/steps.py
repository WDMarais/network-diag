"""
Offline troubleshooting guidance — no network access required.

Each function returns a Guidance dataclass describing what is broken,
why, and what to do about it. Guidance is structured so diagnose.py
can render it for humans and --json mode can include it in output.

The key design principle: steps that require internet to follow (e.g.
"check ISP status page") are separated into blockers — things you can't
do offline — so the offline-useful steps stay visible and uncluttered.
"""

from dataclasses import dataclass, field
from typing import Optional
from netdiag.models import TraceResult


@dataclass
class Guidance:
    title: str
    diagnosis: str
    steps: list[str]
    blockers: list[str] = field(default_factory=list)


# ── Guidance functions ────────────────────────────────────────────────────────

def for_no_adapter() -> Guidance:
    return Guidance(
        title="No connected adapter",
        diagnosis=(
            "No network adapter is connected or enabled. "
            "Your machine has no path to any network."
        ),
        steps=[
            "Check the physical cable or verify WiFi is not hardware-disabled "
            "(many laptops have an Fn key that toggles the radio)",
            "Open Device Manager and check the adapter is enabled and has no error flag",
            "Run in an admin command prompt: netsh winsock reset — then reboot",
            "Try a different cable or USB network adapter to rule out hardware failure",
        ],
    )


def for_no_ip() -> Guidance:
    return Guidance(
        title="No valid IP address (DHCP failed)",
        diagnosis=(
            "Your adapter is connected but did not receive an IP address from the router. "
            "A 169.254.x.x address means your machine gave itself a fallback — "
            "it is not a working network address."
        ),
        steps=[
            "Run: ipconfig /release   then:   ipconfig /renew",
            "Disconnect and reconnect to the WiFi network (forget and rejoin)",
            "Reboot the router — its DHCP pool may be exhausted "
            "(too many devices, or stale leases not releasing)",
            "As a temporary workaround: assign a static IP manually "
            "(use the same subnet as other devices, pick an unused address)",
        ],
        blockers=[
            "If the DHCP pool is exhausted on a shared network, "
            "the router admin needs to expand it or reduce the lease time",
        ],
    )


def for_gateway_unreachable() -> Guidance:
    return Guidance(
        title="Gateway unreachable",
        diagnosis=(
            "You have a valid IP but cannot reach your router. "
            "The local network between your machine and the router is broken."
        ),
        steps=[
            "Check WiFi signal — if below 40% consider moving closer to the AP "
            "or switching to the 2.4 GHz band (better wall penetration)",
            "If on ethernet: check the cable, try a different port on the router",
            "Ping the gateway from a different device to confirm which side is broken",
            "Cold reboot the router: power off for 30 seconds, then back on "
            "(web-UI restart is not the same as a full power cycle)",
            "Check arp -a for duplicate IPs — two devices sharing an IP "
            "causes intermittent connectivity loss for both",
        ],
        blockers=[
            "On a shared network, you may not have access to reboot the router",
        ],
    )


def for_internet_unreachable(
    trace: Optional[TraceResult] = None,
    gateway_ip: Optional[str] = None,
) -> Guidance:
    """
    Select the right guidance based on traceroute results.

    Three cases:
      - Trace shows hop 1 dead: same as gateway unreachable
      - Trace shows hop 2+ dead: upstream device failure (the TP-Link scenario)
      - No trace data: generic internet-down guidance
    """
    if trace and trace.hops:
        first_dead = trace.first_unreachable()
        last_alive_ip = trace.last_reachable_ip()

        if first_dead == 1 or (first_dead and first_dead <= 1):
            return for_gateway_unreachable()

        if first_dead and first_dead >= 2:
            return _for_upstream_dead(
                dead_hop=first_dead,
                last_alive_ip=last_alive_ip,
                gateway_ip=gateway_ip,
            )

    return _for_internet_down_generic()


def _for_upstream_dead(
    dead_hop: int,
    last_alive_ip: Optional[str],
    gateway_ip: Optional[str],
) -> Guidance:
    """
    Guidance for the cascaded-network scenario:
    your local AP is alive but an upstream device (hop 2+) is not responding.
    """
    alive_desc = f"Your local gateway ({last_alive_ip})" if last_alive_ip else "Your local gateway"
    upstream_desc = f"hop {dead_hop}" if dead_hop else "the next device upstream"

    return Guidance(
        title=f"Upstream device unreachable (failed at hop {dead_hop})",
        diagnosis=(
            f"{alive_desc} is reachable, but {upstream_desc} is not responding. "
            "This is typically a second router, modem, or ISP gateway sitting between "
            "your local AP and the internet — common in shared/landlord networks "
            "where an AP downstairs connects to a router upstairs."
        ),
        steps=[
            f"Try opening the upstream device's admin page in a browser: "
            f"http://{last_alive_ip.rsplit('.', 1)[0]}.1 "  # guess the .1 of that subnet
            f"(or try the IP shown at hop {dead_hop} if you know it)",
            "If you can reach that admin page: check its WAN/internet status tab",
            "Cold reboot the upstream device: power off 30 seconds, power back on",
            "If the upstream device is physically accessible: check its WAN port "
            "indicator light (should be solid, not red or blinking)",
        ],
        blockers=[
            "If this is a shared/landlord network, the upstream device may not be "
            "yours to reboot — escalate to whoever owns it",
            "If the upstream device is an ISP-provided modem/router, "
            "the fault may be on the ISP side — check via phone or mobile data",
        ],
    )


def _for_internet_down_generic() -> Guidance:
    return Guidance(
        title="Internet unreachable",
        diagnosis=(
            "Your local network is working but the connection to the internet is not. "
            "The problem is between your router and the ISP."
        ),
        steps=[
            "Check your router's WAN/Internet indicator light "
            "(solid = connected, red or blinking = no signal from ISP)",
            "Cold reboot the router: power off 30 seconds, power back on",
            "Log into the router admin page and check the WAN/internet status tab",
            "Run a traceroute (tracert 8.8.8.8) to see exactly which hop goes dark — "
            "this will identify whether the fault is your router or further upstream",
        ],
        blockers=[
            "If the router shows connected but no internet, contact your ISP",
            "Check the ISP status page via phone or mobile data",
        ],
    )


def for_dns_failed() -> Guidance:
    return Guidance(
        title="DNS resolution failing",
        diagnosis=(
            "The internet is reachable (public IPs respond) but hostnames are not "
            "resolving. Every URL will fail even though the connection itself works."
        ),
        steps=[
            "Run: ipconfig /flushdns",
            "Test manually: nslookup google.com 8.8.8.8 — if this works, "
            "your configured DNS server is broken, not the internet",
            "Manually set DNS to 8.8.8.8 and 1.1.1.1: "
            "Settings → Network → Adapter → IPv4 Properties → DNS",
            "Reboot the router — its DNS relay may have crashed "
            "while the internet connection itself stayed up",
        ],
        blockers=[
            "Some ISPs intercept DNS queries — if custom DNS servers don't help, "
            "try DNS-over-HTTPS in your browser settings",
        ],
    )


def for_degraded(
    gateway_loss_pct: Optional[float] = None,
    signal_pct: Optional[int] = None,
    avg_ms: Optional[float] = None,
) -> Guidance:
    """Guidance when connected and working but quality is poor."""
    reasons = []
    if signal_pct is not None and signal_pct < 40:
        reasons.append(f"weak WiFi signal ({signal_pct}%)")
    if gateway_loss_pct is not None and gateway_loss_pct > 15:
        reasons.append(f"high gateway packet loss ({gateway_loss_pct:.0f}%)")
    if avg_ms is not None and avg_ms > 150:
        reasons.append(f"high latency ({avg_ms:.0f}ms)")

    reason_str = ", ".join(reasons) if reasons else "degraded connection quality"

    return Guidance(
        title="Connected but degraded",
        diagnosis=f"Internet is reachable but quality is poor: {reason_str}.",
        steps=[
            "Move closer to the AP or remove obstructions between you and it",
            "If on 5 GHz with weak signal: switch to the 2.4 GHz band — "
            "lower throughput but much better range through walls",
            "Check channel utilization in the network scan — "
            "a congested channel (many APs on channel 11) degrades everyone",
            "Reboot the AP/router — WiFi radios can degrade over time and "
            "a reboot often restores performance",
            "Check for interference sources: microwave ovens, cordless phones, "
            "and neighbouring networks all compete on 2.4 GHz",
        ],
        blockers=[
            "On a shared network, channel selection and AP placement "
            "may not be in your control",
        ],
    )
