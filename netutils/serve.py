"""
Local dashboard for collected samples: `netdiag.py --serve`.

Stdlib only (http.server), so it runs offline and unchanged on a Pi. The page
in web/index.html fetches JSON from two endpoints:

  /api/data?hours=N&machine=M&location=L   judged samples, gaps and incidents
  /api/sample/<id>              raw probes for one sample

The database is opened per request, so the collector can keep writing to it.
"""

import json
import os
import sqlite3
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from netutils import classify

_PAGE = Path(__file__).parent / "web" / "index.html"
_GUARD_STATUS = Path("/run/wsl-mtu-guard.status")


def data(conn, hours: float, machine=None, location=None) -> dict:
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    machines = [r[0] for r in conn.execute("SELECT DISTINCT machine FROM samples ORDER BY machine")]
    if machine is None and machines:
        machine = machines[0]
    locations = [r[0] for r in conn.execute(
        f"SELECT {classify.LOCATION_SQL} AS loc FROM samples WHERE machine = ? AND loc IS NOT NULL"
        " GROUP BY loc ORDER BY max(ts) DESC", (machine,))]
    judged = classify.load(conn, since, machine, location)
    return {
        "now": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "since": since,
        "machine": machine,
        "machines": machines,
        "location": location,
        "locations": locations,
        "layers": list(classify.LAYERS),
        "samples": [asdict(j) for j in judged],
        "gaps": classify.gaps(judged),
        "incidents": [asdict(i) for i in classify.incidents(judged)],
    }


def sample(conn, sample_id: int) -> dict:
    cols = ("id", "ts", "machine", "platform", "vpn", "iface", "gateway", "ssid", "signal_pct", "location")
    exprs = [classify.LOCATION_SQL if c == "location" else c for c in cols]
    row = conn.execute(f"SELECT {', '.join(exprs)} FROM samples WHERE id = ?", (sample_id,)).fetchone()
    if row is None:
        return {}
    probes = [
        {"kind": k, "target": t, "ok": bool(ok), "ms": ms, "loss_pct": loss,
         "extra": json.loads(extra) if extra else {}}
        for k, t, ok, ms, loss, extra in conn.execute(
            "SELECT kind, target, ok, ms, loss_pct, extra FROM probes WHERE sample_id = ?", (sample_id,))
    ]
    return {**dict(zip(cols, row)), "probes": probes}


def _collector_running() -> bool:
    """Return whether a netdiag collection process is visible locally."""
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            raw = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except (OSError, UnicodeError):
            continue
        if "netdiag.py" in raw and "--collect" in raw:
            return True
    return False


def system_status() -> dict:
    guard = {"available": False}
    try:
        values = {}
        for line in _GUARD_STATUS.read_text().splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                values[key] = value
        if values:
            guard = {"available": True, **values}
    except OSError:
        pass
    if not guard["available"]:
        # The status file is written by the optional privileged watcher.  Still
        # expose the kernel's current value when the watcher is absent or has
        # not started, rather than claiming that the interface is unavailable.
        for iface_path in (Path("/sys/class/net/eth0/mtu"),):
            try:
                guard = {
                    "available": True,
                    "mode": "not reporting",
                    "interface": iface_path.parent.name,
                    "current_mtu": iface_path.read_text().strip(),
                    "desired_mtu": "1350",
                    "updated_at": None,
                    "source": "kernel",
                }
                break
            except OSError:
                pass
    return {"collector": {"running": _collector_running()}, "mtu_guard": guard, "pid": os.getpid()}


def _handler(db_path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            q = parse_qs(url.query)
            try:
                if url.path == "/":
                    return self._send(200, "text/html; charset=utf-8", _PAGE.read_bytes())
                if url.path == "/api/data":
                    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
                        body = data(conn, float(q.get("hours", ["6"])[0]), q.get("machine", [None])[0],
                                    q.get("location", [None])[0] or None)
                    return self._json(body)
                if url.path == "/api/system":
                    return self._json(system_status())
                if url.path.startswith("/api/sample/"):
                    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
                        body = sample(conn, int(url.path.rsplit("/", 1)[1]))
                    return self._json(body) if body else self._send(404, "text/plain", b"no such sample")
                self._send(404, "text/plain", b"not found")
            except (ValueError, sqlite3.Error) as e:
                self._send(400, "text/plain", str(e).encode())

        def _json(self, body):
            self._send(200, "application/json", json.dumps(body).encode())

        def _send(self, code, ctype, body: bytes):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


def run(db_path, host: str = "127.0.0.1", port: int = 8080) -> None:
    if not Path(db_path).exists():
        raise SystemExit(f"no database at {db_path}; run --collect first")
    server = ThreadingHTTPServer((host, port), _handler(db_path))
    print(f"  netdiag dashboard on http://{'localhost' if host == '127.0.0.1' else host}:{port}  (Ctrl-C to stop)")
    server.serve_forever()
