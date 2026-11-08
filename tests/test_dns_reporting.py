"""How DNS results are reported: the CONNECTIVITY lines and the collector's dns detail."""

import contextlib
import io
import re
import unittest

from netutils import classify
from netutils.diagnose import _render_connectivity
from netutils.models import (
    Adapter, AdaptersResult, DiagnosticReport, DnsResult, PingResult, WifiIfaceResult,
)

GW = "192.168.0.1"


def _report(dns_servers):
    return DiagnosticReport(
        timestamp="2026-11-08 08:44:46", platform="wsl2", status="connected", failure_layer=None,
        adapters=AdaptersResult(adapters=[Adapter("Ethernet adapter Ethernet", ip="192.168.0.137",
                                                  gateway=GW, connected=True)]),
        wifi=WifiIfaceResult(), networks=None,
        gateway_ping=PingResult(GW, sent=6, received=6, loss_pct=0.0, avg_ms=2.0, reachable=True),
        internet_ping=PingResult("8.8.8.8", sent=6, received=6, loss_pct=0.0, avg_ms=6.0, reachable=True),
        dns=DnsResult("google.com", resolved=True, address="192.0.0.88", elapsed_ms=5018),
        trace=None, guidance=None, dns_servers=dns_servers)


def _dns_lines(report) -> list[str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        _render_connectivity(report)
    plain = re.sub(r"\033\[[0-9;]*m", "", out.getvalue())
    return [l.rstrip() for l in plain.splitlines() if "DNS" in l or "via" in l]


class TestDnsLines(unittest.TestCase):

    def test_answering_and_silent_servers(self):
        report = _report([
            DnsResult("google.com", resolved=True, address="192.0.0.88", server="103.86.96.100", elapsed_ms=1340),
            DnsResult("google.com", server="1.1.1.1", elapsed_ms=6019),
        ])
        self.assertEqual(_dns_lines(report), [
            "  ✓  DNS             google.com → 192.0.0.88  (system, 5018ms)",
            "  ✓    via 103.86.96.100   1340ms",
            "  ⚠    via 1.1.1.1         no answer (6019ms)",
        ])


def _probes(*servers):
    return [{"kind": "dns", "target": "system", "ok": True, "ms": 150.0, "loss_pct": None}] + [
        {"kind": "dns", "target": t, "ok": ok, "ms": 20.0, "loss_pct": None} for t, ok in servers]


class TestCollectorDnsDetail(unittest.TestCase):

    def test_silent_servers_are_named(self):
        j = classify.judge(1, "2026-11-08T06:44:46+00:00", "m", True, "Ethernet", GW,
                           _probes(("103.86.96.100", True), ("1.1.1.1", False), ("8.8.8.8", False)))
        self.assertEqual(j.layers["dns"], classify.OK)
        self.assertEqual(j.detail["dns"], "150ms; no answer from 1.1.1.1, 8.8.8.8")


if __name__ == "__main__":
    unittest.main()
