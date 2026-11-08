"""How DNS results are reported: the CONNECTIVITY lines and the collector's dns detail."""

import contextlib
import io
import re
import unittest

from netutils import classify
from netutils.checks import _mark_blocked, _parse_ps_dns, _ps_dns_script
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


    def test_server_blocked_on_windows_is_dim_not_a_warning(self):
        report = _report([DnsResult("google.com", server="1.1.1.1", elapsed_ms=7012,
                                    blocked_on_windows=True)])
        self.assertEqual(_dns_lines(report)[1:], [
            "  ·    via 1.1.1.1         blocked on Windows (VPN leak protection?)",
        ])

    def test_no_time_means_no_figure(self):
        report = _report([DnsResult("google.com", server="8.8.8.8")])
        self.assertEqual(_dns_lines(report)[1:], ["  ⚠    via 8.8.8.8         no answer"])


def _probes(*servers, blocked=()):
    return [{"kind": "dns", "target": "system", "ok": True, "ms": 150.0, "loss_pct": None}] + [
        {"kind": "dns", "target": t, "ok": ok, "ms": 20.0, "loss_pct": None,
         "extra": {"blocked_on_windows": True} if t in blocked else {}} for t, ok in servers]


class TestCollectorDnsDetail(unittest.TestCase):

    def test_silent_servers_are_named(self):
        j = classify.judge(1, "2026-11-08T06:44:46+00:00", "m", True, "Ethernet", GW,
                           _probes(("103.86.96.100", True), ("1.1.1.1", False), ("8.8.8.8", False)))
        self.assertEqual(j.layers["dns"], classify.OK)
        self.assertEqual(j.detail["dns"], "150ms; no answer from 1.1.1.1, 8.8.8.8")

    def test_blocked_servers_are_not_counted_as_silent(self):
        j = classify.judge(1, "2026-11-08T06:44:46+00:00", "m", True, "Ethernet", GW,
                           _probes(("1.1.1.1", False), ("8.8.8.8", False), blocked={"1.1.1.1"}))
        self.assertEqual(j.detail["dns"], "150ms; no answer from 8.8.8.8; blocked on Windows: 1.1.1.1")


class TestBlockedOnWindows(unittest.TestCase):
    """A server Windows gets no answer from is asked again from Linux, which the
    Windows firewall (a VPN's leak protection) doesn't filter."""

    def test_linux_answer_marks_it_blocked(self):
        win = [DnsResult("google.com", server="1.1.1.1", elapsed_ms=7012)]
        linux = {"1.1.1.1": DnsResult("google.com", resolved=True, address="142.251.47.14", server="1.1.1.1")}
        [r] = _mark_blocked(win, linux)
        self.assertEqual((r.resolved, r.blocked_on_windows, r.elapsed_ms), (False, True, 7012))

    def test_silent_on_both_sides_stays_unanswered(self):
        win = [DnsResult("google.com", server="8.8.8.8", elapsed_ms=7012)]
        [r] = _mark_blocked(win, {"8.8.8.8": DnsResult("google.com", server="8.8.8.8")})
        self.assertEqual((r.resolved, r.blocked_on_windows), (False, False))

    def test_answered_servers_are_left_alone(self):
        win = [DnsResult("google.com", resolved=True, address="192.0.0.88", server="103.86.96.100")]
        [r] = _mark_blocked(win, {})
        self.assertEqual((r.resolved, r.blocked_on_windows), (True, False))


class TestWindowsDnsTiming(unittest.TestCase):
    """On the Windows stack the timer runs inside PowerShell: one line per server,
    `server<TAB>ms<TAB>address`, the address empty when nothing answered."""

    def test_lines_become_results_in_the_order_asked(self):
        raw = "1.1.1.1\t7026\t\r\n103.86.96.100\t12\t192.0.0.88\r\n"
        rs = _parse_ps_dns("google.com", ["103.86.96.100", "1.1.1.1"], raw)
        self.assertEqual([(r.server, r.resolved, r.address, r.elapsed_ms) for r in rs], [
            ("103.86.96.100", True, "192.0.0.88", 12),
            ("1.1.1.1", False, None, 7026),
        ])

    def test_system_line_has_no_server(self):
        [r] = _parse_ps_dns("google.com", ["system"], "system\t14\t142.251.47.14\n")
        self.assertEqual((r.server, r.resolved, r.elapsed_ms), (None, True, 14))

    def test_missing_line_is_unanswered_with_no_time(self):
        [r] = _parse_ps_dns("google.com", ["8.8.8.8"], "")
        self.assertEqual((r.server, r.resolved, r.elapsed_ms), ("8.8.8.8", False, None))
        self.assertTrue(r.warnings)

    def test_script_queries_every_server_in_parallel(self):
        script = _ps_dns_script("google.com", ["system", "1.1.1.1"])
        self.assertIn("RunspacePool", script)
        self.assertIn("'system','1.1.1.1'", script)
        self.assertNotIn("\n", script)

    def test_script_refuses_odd_names(self):
        with self.assertRaises(ValueError):
            _ps_dns_script("google.com'; rm", ["1.1.1.1"])


if __name__ == "__main__":
    unittest.main()
