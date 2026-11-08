"""
Judging stored samples: per-layer status, which layer to blame, and incidents.

`collect` only records; this module decides what the records mean, so the
thresholds can change without re-collecting. Layers are judged bottom-up and
the lowest bad layer takes the blame: if the router is dropping packets, the
internet and DNS failures above it are consequences, not separate faults.

When public pings fail but the router is clean, the blame goes to "vpn" if a
VPN was up for that sample and "isp" otherwise. That split is the reason
every sample carries its VPN flag.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

OK, WARN, BAD, NA = "ok", "warn", "bad", "na"

LAYERS = ("router", "internet", "dns", "https")

_LOSS_WARN    = 10      # % ping loss
_LOSS_BAD     = 50
_RTT_WARN     = 150     # ms, public ping average
_DNS_WARN     = 3000    # ms, the query alone (timed inside PowerShell on the Windows stack)
_HTTPS_WARN   = 2000    # ms total
_GAP_FACTOR   = 2.5     # a gap is > this many median intervals with no sample
_GAP_MIN_S    = 120


@dataclass
class Judged:
    id: int
    ts: str
    machine: str
    vpn: bool
    iface: Optional[str]
    layers: dict                     # layer -> OK | WARN | BAD | NA
    blame: Optional[str]             # None when every layer is ok
    detail: dict = field(default_factory=dict)   # layer -> short human text
    location: Optional[str] = None


@dataclass
class Incident:
    machine: str
    start: str
    end: str
    blame: str
    worst: str                       # WARN or BAD
    sample_ids: list[int] = field(default_factory=list)
    location: Optional[str] = None


def _loss_status(loss: Optional[float], ok: bool) -> str:
    if not ok or loss is None or loss >= _LOSS_BAD:
        return BAD
    return WARN if loss > _LOSS_WARN else OK


def _worst(*statuses: str) -> str:
    for s in (BAD, WARN, OK):
        if s in statuses:
            return s
    return NA


def judge(sample_id: int, ts: str, machine: str, vpn: bool, iface: Optional[str],
          gateway: Optional[str], probes: list[dict], location: Optional[str] = None) -> Judged:
    """probes: dicts with kind, target, ok, ms, loss_pct (as stored).

    A probe marked no_output (a Windows tool that printed nothing: WSL interop failed)
    measured nothing, so it is left out; a layer with only such probes stays na."""
    layers = dict.fromkeys(LAYERS, NA)
    detail = {}
    unread = [p for p in probes if p.get("extra", {}).get("no_output")]
    probes = [p for p in probes if p not in unread]

    pings = [p for p in probes if p["kind"] == "ping"]
    gw    = next((p for p in pings if p["target"] == gateway), None)
    pub   = [p for p in pings if p["target"] != gateway]

    if gw:
        layers["router"] = _loss_status(gw["loss_pct"], gw["ok"])
        detail["router"] = f"{gw['loss_pct'] or 0:.0f}% loss" if gw["ok"] else "unreachable"

    http = next((p for p in probes if p["kind"] == "http"), None)
    if pub:
        statuses = []
        for p in pub:
            s = _loss_status(p["loss_pct"], p["ok"])
            if s == OK and p["ms"] is not None and p["ms"] > _RTT_WARN:
                s = WARN
            statuses.append(s)
        layers["internet"] = _worst(*statuses)
        detail["internet"] = ", ".join(
            f"{p['target']} {p['loss_pct'] or 0:.0f}%/{p['ms'] or 0:.0f}ms" if p["ok"] else f"{p['target']} down"
            for p in pub)
        # ICMP is useful evidence but is commonly filtered.  A successful
        # HTTPS probe is stronger evidence that the internet is reachable; do
        # not report an ISP outage merely because public pings are blocked.
        if http and http["ok"] and layers["internet"] == BAD:
            layers["internet"] = WARN if http["ms"] and http["ms"] > _HTTPS_WARN else OK
            detail["internet"] += "; ICMP unavailable, HTTPS reachable"

    system = next((p for p in probes if p["kind"] == "dns" and p["target"] == "system"), None)
    if system:
        if not system["ok"]:
            layers["dns"] = BAD
        elif system["ms"] is not None and system["ms"] > _DNS_WARN:
            layers["dns"] = WARN
        else:
            layers["dns"] = OK
        silent = [p for p in probes if p["kind"] == "dns" and p["target"] != "system" and not p["ok"]]
        blocked = [p["target"] for p in silent if p.get("extra", {}).get("blocked_on_windows")]
        failed = [p["target"] for p in silent if p["target"] not in blocked]
        detail["dns"] = ("failed" if not system["ok"] else f"{system['ms']:.0f}ms") + \
                        (f"; no answer from {', '.join(failed)}" if failed else "") + \
                        (f"; blocked on Windows: {', '.join(blocked)}" if blocked else "")

    if http:
        if not http["ok"]:
            layers["https"] = BAD
            detail["https"] = "failed"
        else:
            layers["https"] = WARN if http["ms"] > _HTTPS_WARN else OK
            detail["https"] = f"{http['ms']:.0f}ms"

    for p in unread:
        layer = _layer_of(p, gateway)
        if layer and layers[layer] == NA:
            detail[layer] = "not read (Windows tools didn't answer)"

    return Judged(sample_id, ts, machine, vpn, iface, layers, _blame(layers, vpn), detail, location)


def _layer_of(probe: dict, gateway: Optional[str]) -> Optional[str]:
    """The layer a probe would have been judged under (None: it informs no layer alone)."""
    if probe["kind"] == "ping":
        return "router" if probe["target"] == gateway else "internet"
    if probe["kind"] == "dns":
        return "dns" if probe["target"] == "system" else None
    return "https" if probe["kind"] == "http" else None


def _blame(layers: dict, vpn: bool) -> Optional[str]:
    for layer in LAYERS:
        if layers[layer] in (BAD, WARN):
            if layer == "internet":
                return "vpn" if vpn else "isp"
            return layer
    return None


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s)


def gaps(judged: list[Judged]) -> list[tuple[str, str]]:
    """Stretches with no samples (sleep, collector off), per the typical interval."""
    if len(judged) < 3:
        return []
    deltas = sorted((_ts(b.ts) - _ts(a.ts)).total_seconds() for a, b in zip(judged, judged[1:]))
    limit = max(_GAP_MIN_S, deltas[len(deltas) // 2] * _GAP_FACTOR)
    return [(a.ts, b.ts) for a, b in zip(judged, judged[1:])
            if (_ts(b.ts) - _ts(a.ts)).total_seconds() > limit]


def incidents(judged: list[Judged]) -> list[Incident]:
    """
    Merge consecutive non-ok samples with the same blame into incidents.
    A gap or a change of blame or location ends an incident. `judged` must be one
    machine's samples in time order.
    """
    gap_starts = {start for start, _ in gaps(judged)}
    out: list[Incident] = []
    cur: Optional[Incident] = None
    for j in judged:
        if j.blame is None:
            cur = None
        else:
            worst = _worst(*j.layers.values())
            if cur and cur.blame == j.blame and cur.location == j.location:
                cur.end = j.ts
                cur.sample_ids.append(j.id)
                cur.worst = _worst(cur.worst, worst)
            else:
                cur = Incident(j.machine, j.ts, j.ts, j.blame, worst, [j.id], j.location)
                out.append(cur)
        if j.ts in gap_starts:
            cur = None
    return out


# Rows stored before the location column existed fall back the same way new ones do.
LOCATION_SQL = "COALESCE(location, ssid, gateway)"


def load(conn, since_iso: str, machine: Optional[str] = None, location: Optional[str] = None) -> list[Judged]:
    """Judge every stored sample since `since_iso`, in time order."""
    q = f"SELECT id, ts, machine, vpn, iface, gateway, {LOCATION_SQL} FROM samples WHERE ts >= ?"
    args: list = [since_iso]
    if machine:
        q += " AND machine = ?"
        args.append(machine)
    if location:
        q += f" AND {LOCATION_SQL} = ?"
        args.append(location)
    rows = conn.execute(q + " ORDER BY ts", args).fetchall()
    if not rows:
        return []

    probes: dict[int, list[dict]] = {}
    for sid, kind, target, ok, ms, loss, extra in conn.execute(
            "SELECT sample_id, kind, target, ok, ms, loss_pct, extra FROM probes WHERE sample_id >= ?",
            (rows[0][0],)):
        probes.setdefault(sid, []).append({
            "kind": kind, "target": target, "ok": bool(ok), "ms": ms, "loss_pct": loss,
            "extra": json.loads(extra) if extra else {},
        })

    return [judge(sid, ts, m, bool(vpn), iface, gw, probes.get(sid, []), loc)
            for sid, ts, m, vpn, iface, gw, loc in rows]
