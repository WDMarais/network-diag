# Glossary

Networking terms used throughout this tool and its documentation.

---

**APIPA**
169.254.x.x address your OS self-assigns when DHCP fails. Not a working
network address — means your machine could not reach a DHCP server.

**ARP** — Address Resolution Protocol
Maps IP addresses to MAC addresses on the local network. `arp -a` shows
the current table; two entries sharing a MAC address means an IP conflict.

**Band**
The radio frequency range a WiFi network uses. 2.4 GHz penetrates walls
better but is slower and more congested. 5 GHz is faster but shorter range.

**BSSID** — Basic Service Set Identifier
The MAC address of a specific access point radio. One SSID (network name)
can have multiple BSSIDs if the router has several radios or there are
multiple APs covering the same network.

**Channel**
A specific slice of a frequency band. In 2.4 GHz, only channels 1, 6, and
11 do not overlap — all nearby networks on the same channel compete for
airtime.

**dBm** — Decibels relative to milliwatt
The unit for WiFi signal strength (RSSI). Values are negative; closer to 0
is stronger. -50 is excellent, -85 is barely usable.

**DHCP** — Dynamic Host Configuration Protocol
Your router runs a DHCP server that assigns IP addresses, gateway, and DNS
settings to devices when they connect.

**DNS** — Domain Name System
Translates hostnames (google.com) to IP addresses. A failure here means
internet IPs work but no URLs do — every browser request fails even though
you are technically online.

**Gateway**
The router on your local network that forwards traffic toward the internet.
Usually the first hop in a traceroute and the first thing to ping when
diagnosing a connectivity problem.

**Hop**
A single router or device along the path from your machine to a destination.
Traceroute reveals each hop in order by exploiting TTL.

**ICMP** — Internet Control Message Protocol
Used by ping (echo request/reply) and traceroute (TTL exceeded messages).
Some networks block it, which can produce false "unreachable" results.

**ISP** — Internet Service Provider
The company providing your broadband connection. Problems beyond your
router's WAN port are usually ISP-side and require a support call.

**LAN** — Local Area Network
Your home or office network — everything behind your router. Contrast with
WAN, the internet-facing side.

**MAC address** — Media Access Control address
A hardware identifier unique to each network adapter. ARP uses it to map IP
addresses to physical devices on the local network.

**mDNS** — Multicast DNS
Resolves hostnames ending in .local (e.g. raspberrypi.local) on the local
network without needing a DNS server configured.

**NXDOMAIN** — Non-Existent Domain
DNS error meaning the hostname does not exist anywhere, as opposed to a DNS
server being unreachable or timing out.

**RSSI** — Received Signal Strength Indicator
WiFi signal strength in dBm. More negative means weaker. This tool converts
it to a percentage (0–100%) for display.

**SSID** — Service Set Identifier
The human-readable name of a WiFi network. Multiple access points can share
one SSID while each has its own BSSID.

**TTL** — Time to Live
A counter in each packet that decrements at every router hop. When it hits
zero the router drops the packet and sends back ICMP Time Exceeded.
Traceroute exploits this to map each hop along a path.

**VPN** — Virtual Private Network
Creates an encrypted tunnel adapter over your physical connection. For
diagnostics the physical adapter (WiFi/Ethernet) matters — the VPN sits
on top of it.

**WAN** — Wide Area Network
The internet-facing port of your router, as opposed to LAN (your local
network). Router admin pages show WAN status to indicate whether the ISP
link is up.
