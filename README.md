# network-utils

Offline-first network diagnostics and host-network utilities for WSL2/Windows.

The main `netdiag.py` command remains the layered connectivity diagnostic;
the `netutils` package is the shared implementation namespace, with room for
operational helpers such as the WSL MTU guard.

Runs layered connectivity checks (adapter → IP → gateway → internet → DNS),
surfaces what's broken and why, and gives actionable fix steps that work
*without* requiring an internet connection to follow.

## Usage

```bash
python3 netdiag.py              # full diagnostic
python3 netdiag.py --no-scan   # skip visible-networks scan (faster)
python3 netdiag.py --watch 30  # re-run every 30 seconds
python3 netdiag.py --fast      # fewer pings, quicker results
python3 netdiag.py --collect   # record one sample of every layer to SQLite
python3 netdiag.py --collect --interval 60   # keep recording (Ctrl-C to stop)
python3 netdiag.py --serve     # dashboard of collected samples on http://localhost:8080
```

`--collect` stores to `~/.local/share/netdiag/netdiag.db` (override with `--db`).
Each sample records pings to the gateway and public IPs, the system resolver
plus every configured DNS server, and one HTTPS request split into DNS /
connect / TLS / first-byte times, tagged with VPN state, interface and Wi-Fi.
`scripts/netdiag-collect.service` runs it as a systemd user service.

`--serve` shows a per-layer timeline (router, internet, DNS, HTTPS, plus VPN
state), an incident list that names the layer to blame, and the raw probes
behind any sample. Gaps with no samples are shown as "no data", not outages.
`--host 0.0.0.0` makes it reachable from other devices on the network.

### WSL MTU guard

If WSL's virtual interface is reset by a VPN, sleep/wake, or a Windows
networking restart, its MTU can return to 1500 and cause PMTU black holes.
The optional guard watches for those resets and can reapply a safe MTU (1350 by
default). It is generic WSL maintenance and is independent of any application.
Its mode is controlled with `WSL_MTU_MODE`: `enforce` (default), `observe`, or
`disabled`. A small status file at `/run/wsl-mtu-guard.status` is suitable for
local dashboards to read without granting them network privileges.

Install it from WSL:

```bash
sudo install -o root -g root -m 0755 scripts/wsl-mtu-guard /usr/local/sbin/wsl-mtu-guard
sudo install -o root -g root -m 0644 scripts/wsl-mtu-guard.service /etc/systemd/system/wsl-mtu-guard.service
sudo systemctl daemon-reload
sudo systemctl enable --now wsl-mtu-guard.service
```

Override the defaults with `WSL_MTU`, `WSL_MTU_INTERFACE`, and
`WSL_MTU_MODE` in the service if your path requires a different value,
interface, or operating mode. Check it with:

```bash
ip -o link show dev eth0
systemctl --no-pager status wsl-mtu-guard.service
cat /run/wsl-mtu-guard.status
```

## Structure

```
netutils/
  win.py          subprocess wrapper for Windows executables from WSL2
  display.py      colour helpers and ANSI formatting
  parsers/
    adapters.py   ipconfig /all parser → Adapter dataclasses
    wifi.py       netsh wlan parsers → WifiIface, Network dataclasses
  checks.py       ping and DNS probes → PingResult, DnsResult
  steps.py        offline troubleshooting step trees keyed by failure mode
  diagnose.py     orchestrates everything into a structured report
tests/
  ...             pure unit tests against parser fixture strings
docs/
  ...             plain-English explanations of the networking concepts surfaced
```

## Dev setup

No external dependencies. Run tests with the stdlib `unittest` runner:

```bash
python3 -m unittest discover -s tests -t . -v
```

`-s tests` sets the search directory; `-t .` sets the top-level directory added
to `sys.path`, making the `netutils` package importable without installation.
