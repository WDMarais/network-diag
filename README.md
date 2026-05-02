# netdiag

Offline-first network diagnostic tool for WSL2/Windows.

Runs layered connectivity checks (adapter → IP → gateway → internet → DNS),
surfaces what's broken and why, and gives actionable fix steps that work
*without* requiring an internet connection to follow.

## Usage

```bash
python3 netdiag.py              # full diagnostic
python3 netdiag.py --no-scan   # skip visible-networks scan (faster)
python3 netdiag.py --watch 30  # re-run every 30 seconds
python3 netdiag.py --fast      # fewer pings, quicker results
```

## Structure

```
netdiag/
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
to `sys.path`, making the `netdiag` package importable without installation.
