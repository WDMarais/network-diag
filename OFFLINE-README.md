# OFFLINE-README

Reference document for when you have no internet. No links, no "search for X" —
everything here works without a connection.

---

## Run the tool

```bash
python3 netdiag.py          # full diagnostic
python3 netdiag.py --fast   # quicker, fewer pings
python3 netdiag.py --watch 30  # re-run every 30s
```

---

## What the status means

| Status | Meaning |
|--------|---------|
| CONNECTED | All layers working |
| CONNECTED — degraded | Internet works but signal/loss/latency is poor |
| OFFLINE | Something in the stack is broken — see failure layer |

---

## Failure layers — what to do

### Link (no IP / APIPA 169.254.x.x)
Your adapter is up but got no address from the router.

1. `ipconfig /release` then `ipconfig /renew`
2. Forget the WiFi network and rejoin
3. Reboot the router (power off 30s, back on)
4. If nothing works: assign a static IP manually in the same subnet

### Gateway unreachable
You have a valid IP but can't reach the router itself.

1. Check signal — below 40% is marginal, try moving closer or switching to 2.4 GHz
2. On ethernet: reseat the cable, try a different port
3. Cold reboot the router (power off, not web-UI restart)
4. Run `arp -a` and look for two entries sharing a MAC — that's an IP conflict

### Upstream device unreachable (hop 2+ dead)
Your local AP is alive but something behind it isn't responding.
Common in shared/landlord setups: AP downstairs → router upstairs → ISP.

1. The tool will show the last reachable IP — try opening `http://<that-ip>/` in a browser
2. Check if you can reach the upstream router's admin page
3. Cold reboot the upstream device if you have physical access
4. If it's not your device: escalate to whoever owns it
5. Use mobile hotspot in the meantime

### Internet unreachable (generic — no trace data)
Gateway responds but nothing beyond it does.

1. Check router WAN/internet indicator light
2. Cold reboot the router
3. Log into router admin page → WAN/internet status tab
4. Run `tracert 8.8.8.8` manually to see which hop goes dark

### DNS failed
Internet IPs work but names don't resolve — every URL will fail.

1. `ipconfig /flushdns`
2. Test: `nslookup google.com 8.8.8.8` — if this works, your DNS server is broken
3. Set DNS manually to `8.8.8.8` / `1.1.1.1`:
   Settings → Network → Adapter → IPv4 Properties → DNS
4. Reboot the router — DNS relay may have crashed while internet stayed up

---

## Quick command reference

```
ipconfig /all              show all adapters, IPs, gateways, DNS
ipconfig /release          drop current DHCP lease
ipconfig /renew            request new DHCP lease
ipconfig /flushdns         clear DNS cache

ping 192.168.0.1           test gateway (replace with your gateway IP)
ping 8.8.8.8               test internet without DNS
ping google.com            test DNS + internet together

tracert 8.8.8.8            trace path hop by hop — shows where it breaks
tracert -d 8.8.8.8         same but faster (skip hostname lookups)

nslookup google.com        test DNS resolution
nslookup google.com 8.8.8.8  test against a specific DNS server

arp -a                     show devices on local network, spot IP conflicts

netsh wlan show interfaces         current WiFi connection details
netsh wlan show networks mode=bssid  all visible networks with signal
```

---

## Signal quality reference

| RSSI | Signal% | Meaning |
|------|---------|---------|
| -50 or better | ~100% | Excellent |
| -55 to -67 | ~70–90% | Good |
| -67 to -75 | ~40–70% | Fair — may notice drops |
| -75 to -85 | ~10–40% | Poor — expect drops |
| -85 or worse | <10% | Unusable |

**2.4 GHz vs 5 GHz:** 5 GHz is faster in the same room; 2.4 GHz penetrates
walls better. If you see a `_5G` variant at poor signal, try the `_2G` version
of the same router — same internet, better range.

**Non-overlapping 2.4 GHz channels:** 1, 6, 11 only.
If all your neighbours are on channel 11, you're all competing.

---

## Shared / landlord networks

If you don't own the upstream router:
- You can reboot APs you have access to, but that won't fix an upstream problem
- The tool's traceroute will show you which hop is dead — if it's hop 2+,
  the problem is upstream of your AP
- Getting your own dedicated connection (your own SIM/device) removes this
  dependency entirely — you own the reboot, you own the support call

---

## Further reading (for when you're back online)

- `docs/network-layers.md` — what breaks at each layer and why
- `docs/wifi-signals.md` — RSSI, bands, channels, SSID naming conventions
- `~/notes/python-tooling-research.md` — tooling notes from building this
