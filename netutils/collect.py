"""
Continuous collection: one compact sample of every layer, stored to SQLite.

A one-off diagnostic keeps missing intermittent faults, so `collect` records
the same layers on a schedule and leaves the judging to `report`. Every
sample is tagged with its context (VPN on/off, interface, Wi-Fi, machine,
location) so "my ISP" and "the VPN" can be told apart afterwards, and so
samples from different machines and places line up in one database.

The location is a name given with --location, else the Wi-Fi SSID, else the
gateway address. Samples stored before the column existed read the same way.

Each sample runs its probes in parallel to stay within a few seconds. No
sample is written while the machine sleeps; `report` reads those as gaps,
not outages.
"""

import json
import re
import socket
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from netutils import checks, detect
from netutils.diagnose import _dns_candidates, _primary_adapter, _VPN_NAMES
from netutils.models import AdaptersResult
from netutils.parsers import adapters as adapters_parser
from netutils.parsers import wifi as wifi_parser


DEFAULT_DB      = Path.home() / ".local" / "share" / "netdiag" / "netdiag.db"
PING_TARGETS    = ("1.1.1.1", "8.8.8.8")
DNS_HOST        = "google.com"
HTTP_URL        = "https://www.google.com/generate_204"
_PING_COUNT     = 5      # Windows/Linux ping sends one per second → ~5s per sample

_SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    id          INTEGER PRIMARY KEY,
    ts          TEXT NOT NULL,          -- UTC, ISO 8601
    machine     TEXT NOT NULL,
    platform    TEXT NOT NULL,
    vpn         INTEGER NOT NULL,       -- 1 when a VPN adapter is connected
    iface       TEXT,
    gateway     TEXT,
    ssid        TEXT,
    signal_pct  INTEGER,
    location    TEXT                    -- --location, else SSID, else gateway
);
CREATE TABLE IF NOT EXISTS probes (
    sample_id   INTEGER NOT NULL REFERENCES samples(id),
    kind        TEXT NOT NULL,          -- ping | dns | http
    target      TEXT NOT NULL,          -- ping host, DNS server ('system'), or URL
    ok          INTEGER NOT NULL,
    ms          REAL,                   -- ping avg / DNS elapsed / HTTP total
    loss_pct    REAL,                   -- ping only
    extra       TEXT                    -- JSON: per-stage HTTP timings, answer, etc.
);
CREATE INDEX IF NOT EXISTS idx_samples_ts ON samples(ts);
CREATE INDEX IF NOT EXISTS idx_probes_sample ON probes(sample_id);
"""


# ── Data ──────────────────────────────────────────────────────────────────────

@dataclass
class Probe:
    kind: str
    target: str
    ok: bool
    ms: Optional[float] = None
    loss_pct: Optional[float] = None
    extra: dict = field(default_factory=dict)


@dataclass
class Sample:
    ts: str
    machine: str
    platform: str
    vpn: bool
    iface: Optional[str] = None
    gateway: Optional[str] = None
    ssid: Optional[str] = None
    signal_pct: Optional[int] = None
    location: Optional[str] = None
    probes: list[Probe] = field(default_factory=list)


# ── Gathering ─────────────────────────────────────────────────────────────────

def take_sample(location: Optional[str] = None) -> Sample:
    adapters = adapters_parser.get()
    wifi     = wifi_parser.get_interface()
    primary  = _primary_adapter(adapters)
    iface    = wifi.iface if primary and "Wi-Fi" in primary.name else None

    sample = Sample(
        ts=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        machine=socket.gethostname(),
        platform=detect.PLATFORM,
        vpn=vpn_active(adapters),
        iface=primary.name if primary else None,
        gateway=primary.gateway if primary else None,
        ssid=iface.ssid if iface else None,
        signal_pct=iface.signal_pct if iface else None,
    )
    sample.location = location or sample.ssid or sample.gateway

    ping_hosts = ([sample.gateway] if sample.gateway else []) + list(PING_TARGETS)
    with ThreadPoolExecutor(max_workers=len(ping_hosts) + 3) as pool:
        pings   = [pool.submit(checks.ping_host, h, _PING_COUNT) for h in ping_hosts]
        system  = pool.submit(checks.check_dns_system, DNS_HOST)
        servers = pool.submit(checks.probe_dns_servers, DNS_HOST, _dns_candidates(adapters))
        http    = pool.submit(check_http, HTTP_URL)

        for f in pings:
            p = f.result()
            sample.probes.append(Probe("ping", p.host, p.reachable, p.avg_ms, p.loss_pct,
                                       extra=_unread(p.no_output)))
        sample.probes.append(_dns_probe(system.result(), "system"))
        for r in servers.result():
            sample.probes.append(_dns_probe(r, r.server))
        sample.probes.append(http.result())

    return sample


def vpn_active(adapters: AdaptersResult) -> bool:
    return any(a.connected and any(v in a.name for v in _VPN_NAMES) for a in adapters.adapters)


def _unread(no_output: bool) -> dict:
    """WSL: a Windows tool that printed nothing (interop failed) measured nothing, so
    the probe is marked and the judge leaves it out instead of reading it as down."""
    return {"no_output": True} if no_output and detect.PLATFORM == "wsl2" else {}


def _dns_probe(r, target: str) -> Probe:
    extra = {"answer": r.address} if r.address else {}
    if r.blocked_on_windows:
        extra["blocked_on_windows"] = True
    extra.update(_unread(r.no_output))
    return Probe("dns", target, r.resolved, r.elapsed_ms, extra=extra)


# ── HTTP timing ───────────────────────────────────────────────────────────────

# curl's cumulative timers, in seconds from the start of the request.
_CURL_FORMAT = "code=%{http_code} dns=%{time_namelookup} connect=%{time_connect} tls=%{time_appconnect} ttfb=%{time_starttransfer} total=%{time_total}"


def check_http(url: str) -> Probe:
    """
    One HTTPS request, split into stages: DNS, TCP connect, TLS, first byte.
    Which stage is slow points at the layer: DNS → resolver, connect → path,
    TLS/TTFB → server or a middlebox. curl.exe ships with Windows 10+.
    """
    raw = detect.run(
        cmd_windows=["curl.exe", "-s", "-o", "NUL", "--max-time", "10", "-w", _CURL_FORMAT, url],
        cmd_linux=["curl", "-s", "-o", "/dev/null", "--max-time", "10", "-w", _CURL_FORMAT, url],
        timeout=15,
    )
    probe = _parse_curl_timing(url, raw)
    probe.extra.update(_unread(not raw.strip()))
    return probe


def _parse_curl_timing(url: str, raw: str) -> Probe:
    """
    Turn curl's cumulative timers into per-stage milliseconds.

    A failed request reports code=000 and zeros for the stages it never
    reached, so a stage only counts when its cumulative time is non-zero.
    """
    vals = dict(re.findall(r'(\w+)=([\d.]+)', raw))
    code = vals.get("code", "000")
    ok   = code not in ("000", "") and int(code) < 500

    def ms(key):
        v = float(vals.get(key, 0) or 0)
        return round(v * 1000, 1) if v > 0 else None

    dns, connect, tls, ttfb, total = (ms(k) for k in ("dns", "connect", "tls", "ttfb", "total"))
    stages = {"code": int(code) if code.isdigit() else 0}
    if dns is not None:
        stages["dns_ms"] = dns
    if connect is not None:
        stages["connect_ms"] = round(connect - (dns or 0), 1)
    if tls is not None and connect is not None:
        stages["tls_ms"] = round(tls - connect, 1)
    if ttfb is not None:
        stages["ttfb_ms"] = round(ttfb - (tls or connect or 0), 1)

    return Probe("http", url, ok, total if ok else None, extra=stages)


# ── Storage ───────────────────────────────────────────────────────────────────

def open_db(path) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(_SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(samples)")}
    if "location" not in cols:
        conn.execute("ALTER TABLE samples ADD COLUMN location TEXT")
    return conn


def store(conn: sqlite3.Connection, sample: Sample) -> int:
    with conn:
        cur = conn.execute(
            "INSERT INTO samples (ts, machine, platform, vpn, iface, gateway, ssid, signal_pct, location)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (sample.ts, sample.machine, sample.platform, int(sample.vpn),
             sample.iface, sample.gateway, sample.ssid, sample.signal_pct, sample.location),
        )
        sample_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO probes (sample_id, kind, target, ok, ms, loss_pct, extra) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(sample_id, p.kind, p.target, int(p.ok), p.ms, p.loss_pct,
              json.dumps(p.extra) if p.extra else None) for p in sample.probes],
        )
    return sample_id


# ── Display ───────────────────────────────────────────────────────────────────

def summary_line(sample: Sample) -> str:
    """One line per sample for the terminal: failures spelled out, successes compact."""
    local = datetime.fromisoformat(sample.ts).astimezone().strftime("%H:%M:%S")
    parts = [local, sample.location or "?", "VPN" if sample.vpn else "direct"]
    for p in sample.probes:
        if p.extra.get("no_output"):
            if p.kind != "dns" or p.target == "system":
                parts.append(f"{p.target if p.kind == 'ping' else p.kind} not read")
        elif p.kind == "ping":
            parts.append(f"{p.target} {p.loss_pct or 0:.0f}%/{p.ms or 0:.0f}ms" if p.ok else f"{p.target} DOWN")
        elif p.kind == "dns" and (p.target == "system" or not p.ok):
            parts.append(f"dns:{p.target} {p.ms}ms" if p.ok else f"dns:{p.target} FAIL")
        elif p.kind == "http":
            parts.append(f"https {p.ms:.0f}ms" if p.ok else "https FAIL")
    return "  ".join(parts)


def run(db_path=DEFAULT_DB, interval: Optional[int] = None, location: Optional[str] = None) -> None:
    """Take one sample (interval=None) or loop forever, storing each."""
    conn = open_db(db_path)
    while True:
        started = time.monotonic()
        sample = take_sample(location)
        store(conn, sample)
        print(summary_line(sample), flush=True)
        if interval is None:
            return
        time.sleep(max(0, interval - (time.monotonic() - started)))
