# Network Layers — What Breaks Where

Networking problems are almost always at one specific layer. Knowing which
layer is broken tells you immediately what to check and what to ignore.

## The four layers that matter for home diagnostics

```
4. Application   DNS resolves, HTTP works, specific sites load
3. Internet      Can reach public IPs (8.8.8.8) — ISP connection is live
2. Gateway       Can reach your router — local network is working
1. Link          Adapter connected, valid IP assigned via DHCP
```

These nest: if layer 2 is broken, layers 3 and 4 are also broken regardless
of their own state. Diagnose from bottom up — fixing layer 1 may fix everything
above it automatically.

---

## Layer 1 — Link (adapter + DHCP)

**What it means:** your device has a physical or wireless connection to the
local network and has been assigned an IP address.

**How to check:** look at your IP address.
- Valid IP (e.g. `192.168.x.x`, `10.x.x.x`) → layer 1 is healthy
- `169.254.x.x` → APIPA address — DHCP failed, your device gave itself a
  fallback address. The adapter is connected but the router isn't responding
  to address requests.
- No IP at all → adapter disconnected or disabled

**APIPA explained:** Automatic Private IP Addressing. When a device can't
reach a DHCP server, Windows/Linux assign an address in the `169.254.0.0/16`
range so local communication is still possible. It's a fallback, not a
working network state. You'll see it on wired connections when a cable is
unplugged while the adapter is still "up", or when a router's DHCP pool is
exhausted.

**Common causes of layer 1 failure:**
- Cable unplugged / WiFi disconnected
- Router DHCP pool exhausted (too many devices, pool too small)
- Adapter driver issue
- IP conflict (two devices with the same IP — check with `arp -a`)

---

## Layer 2 — Gateway (local network)

**What it means:** your device can talk to the router. This confirms the
local network between you and the router is functional.

**How to check:** ping your default gateway (the router's LAN-side IP,
typically `192.168.0.1` or `192.168.1.1`).

**Packet loss matters here.** Consumer routers often deprioritise responding
to pings aimed at themselves, so some loss to the gateway is normal and
doesn't always indicate a problem — especially on WiFi. 100% loss is
significant; 10–30% loss is marginal but worth noting; 0% loss is ideal.

**Common causes of layer 2 failure:**
- Poor WiFi signal (see `docs/wifi-signals.md`)
- Router hung or crashed — needs cold reboot (power off, not just web UI restart)
- IP conflict on the local network
- Wrong default gateway configured

---

## Layer 3 — Internet (ISP connection)

**What it means:** your router can reach the public internet. Tested by
pinging a known public IP directly (e.g. `8.8.8.8` — Google's DNS server),
which bypasses DNS and tests raw IP connectivity.

**Why ping a specific IP rather than a hostname:** if you ping `google.com`
and it fails, you don't know if the internet is down or if DNS is broken.
Pinging `8.8.8.8` directly removes DNS from the equation — if this fails,
the internet itself is unreachable. If this works but `google.com` doesn't,
DNS is the problem (layer 4).

**Common causes of layer 3 failure:**
- ISP outage
- Router WAN configuration wrong (PPPoE credentials, etc.)
- Router needs reboot
- On shared/landlord networks: problem is in hardware you don't control —
  escalate or use an alternative connection

---

## Layer 4 — Application (DNS + specific services)

**What it means:** names resolve to IPs and specific services are reachable.
DNS is the most common failure here — internet works but nothing loads because
names can't be resolved.

**DNS explained:** the internet works on IP addresses, not names. When you
type `google.com`, your device asks a DNS server "what IP is google.com?"
before it can connect. If DNS fails, every URL fails even though the internet
is technically working.

**How to test DNS specifically:**
- Run `nslookup google.com` — if this works, DNS is fine
- Run `nslookup google.com 8.8.8.8` — if this works but the first didn't,
  your configured DNS server is broken but the internet is up
- If both fail, you're at layer 3 (no internet), not a DNS problem

**Common causes of DNS failure:**
- Router's DNS relay is broken (reboot the router)
- ISP's DNS servers are down (switch to `8.8.8.8` / `1.1.1.1` manually)
- Split DNS or VPN misconfiguration

---

## What netdiag checks at each layer

| Layer | Check | Tool used |
|-------|-------|-----------|
| 1 — Link | Valid IP, not APIPA | `ipconfig.exe` / `ip addr` |
| 2 — Gateway | Ping gateway, measure loss% | `ping.exe` / `ping` |
| 3 — Internet | Ping `8.8.8.8` | `ping.exe` / `ping` |
| 4 — DNS | Resolve `google.com` | `nslookup.exe` / `nslookup` |

Checks run in order and stop at the first failure — fixing a lower layer
often makes higher layer failures disappear on their own.

---

## Further reading

- RFC 1918 — private IP address ranges (`192.168.x.x`, `10.x.x.x`, `172.16–31.x.x`)
- RFC 3927 — APIPA / link-local addressing (`169.254.x.x`)
- "Computer Networking: A Top-Down Approach" (Kurose & Ross) — standard
  university text, good for building a mental model of the full stack
- `man ping`, `man nslookup`, `man ip` — the tools themselves, well documented
