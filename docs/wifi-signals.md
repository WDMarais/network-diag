# WiFi Signals — What the Numbers Mean

## RSSI (Received Signal Strength Indicator)

RSSI is measured in **dBm** (decibel-milliwatts) and is always negative.
The scale is logarithmic: every 3 dBm halves the signal power.

| RSSI          | Quality   | Typical experience                  |
|---------------|-----------|-------------------------------------|
| -50 or better | Excellent | Fast, reliable, close to AP         |
| -55 to -67    | Good      | Normal usage, most things work well |
| -67 to -75    | Fair      | Usable but you may notice drops     |
| -75 to -85    | Poor      | Frequent drops, slow speeds         |
| -85 or worse  | Unusable  | Barely connected                    |

A reading of **-55 dBm** is good; **-81 dBm** is poor and will cause packet
loss even when the OS still reports "connected".

## Signal % (Windows)

Windows converts RSSI to a 0–100% scale, but the mapping is non-linear and
differs between the `show interfaces` and `show networks` commands — which is
why you'll sometimes see them disagree for the same AP. **RSSI is the ground
truth**; the percentage is a convenience approximation.

A rough guide: 100% ≈ -50 dBm, 50% ≈ -75 dBm, 0% ≈ -100 dBm.

## Reading SSID names

SSIDs (network names) are arbitrary, but common patterns give you useful clues:

**Prefix/suffix patterns:**
- `AP_` — "Access Point"; often a separate extender or secondary router rather
  than the main gateway device
- `_2G` / `2.4G` / `_2.4` — the 2.4 GHz radio of a dual-band device
- `5G_` / `_5G` / `_5` — the 5 GHz radio of the same device
- A number suffix like `_9565` — usually the last digits of the device's MAC
  address, auto-generated to make the name unique

When you see two SSIDs with the same base name and `_2G` / `_5G` variants,
they are the same physical device with two radios. Same internet connection,
different bands — pick based on distance and wall count (see below).

**ISP-branded names:**
Some ISPs (Rain, Vodafone, Afrihost, etc.) ship routers or LTE/5G devices
with SSIDs pre-set to include the ISP name. This tells you the device was
provisioned by that ISP — it's their hardware on their network plan. You
typically have less control over it than a self-purchased router, and
troubleshooting goes through the ISP's support rather than a device admin page.

**Shared / landlord networks:**
An SSID shared across a building (flat/house managed by someone else) means
you don't control the upstream router. Rebooting the AP — even if you have
access to it — may not fix an internet outage if the problem is in the router
or ISP link upstream. Getting your own dedicated connection (your own SIM/device)
removes this dependency entirely.

## 2.4 GHz vs 5 GHz

|                | 2.4 GHz                              | 5 GHz                             |
|----------------|--------------------------------------|-----------------------------------|
| Range          | Further — penetrates walls better    | Shorter — walls hurt it more      |
| Max throughput | Lower (~150–600 Mbps theoretical)    | Higher (~1+ Gbps theoretical)     |
| Congestion     | Only 3 non-overlapping channels      | Many more channels, less crowded  |
| Latency        | Similar in practice                  | Similar in practice               |

**Rule of thumb:** same room as the AP → 5 GHz is faster. Through walls or at
distance → 2.4 GHz wins on reliability. If you see a `_5G` variant at poor
signal and a `_2G` variant of the same device at good signal, the 2.4 GHz band
will almost always give better real-world throughput despite lower theoretical
speeds.

## Channels and Interference

On 2.4 GHz there are only **3 non-overlapping channels: 1, 6, 11**.
Every other channel partially overlaps with neighbours, causing interference.
In a dense building you'll often see many APs all on channel 11 — visible in
the `Channel Utilization` field from `show networks`. High utilization on a
shared channel degrades everyone's performance even with strong signal.

On 5 GHz there are many more non-overlapping channels (36, 40, 44, 48...),
so congestion is less of a problem, though range and wall penetration are worse.

## What netdiag surfaces

- **Signal %** and **RSSI** — from the connected interface; RSSI is the reliable one
- **Band** and **Channel** — lets you spot congestion and band-switching opportunities
- **Connected Stations** — from the visible network scan; a loaded AP causes
  slowdowns even with good signal
- **Multiple BSSIDs** on one SSID — mesh networks or dual-radio APs;
  `best_signal()` picks the strongest BSSID for display purposes
