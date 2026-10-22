import unittest
from netutils.checks import _parse_windows_ping, _parse_linux_ping, _parse_nslookup, _parse_tracert, _parse_traceroute

# ── Windows ping fixtures ─────────────────────────────────────────────────────

WIN_PING_OK = """\
Pinging 8.8.8.8 with 32 bytes of data:
Reply from 8.8.8.8: bytes=32 time=95ms TTL=118
Reply from 8.8.8.8: bytes=32 time=64ms TTL=118
Reply from 8.8.8.8: bytes=32 time=137ms TTL=118
Reply from 8.8.8.8: bytes=32 time=91ms TTL=118

Ping statistics for 8.8.8.8:
    Packets: Sent = 4, Received = 4, Lost = 0 (0% loss),
Approximate round trip times in milli-seconds:
    Minimum = 64ms, Maximum = 137ms, Average = 96ms
"""

WIN_PING_PARTIAL_LOSS = """\
Pinging 192.168.0.1 with 32 bytes of data:
Reply from 192.168.0.1: bytes=32 time=5ms TTL=64
Request timed out.
Request timed out.
Reply from 192.168.0.1: bytes=32 time=10ms TTL=64

Ping statistics for 192.168.0.1:
    Packets: Sent = 4, Received = 2, Lost = 2 (50% loss),
Approximate round trip times in milli-seconds:
    Minimum = 5ms, Maximum = 10ms, Average = 7ms
"""

WIN_PING_ALL_LOST = """\
Pinging 10.0.0.1 with 32 bytes of data:
Request timed out.
Request timed out.
Request timed out.
Request timed out.

Ping statistics for 10.0.0.1:
    Packets: Sent = 4, Received = 0, Lost = 4 (100% loss),
"""

# ── Linux ping fixtures ───────────────────────────────────────────────────────

NIX_PING_OK = """\
PING 8.8.8.8 (8.8.8.8) 56(84) bytes of data.
64 bytes from 8.8.8.8: icmp_seq=1 ttl=118 time=95.3 ms
64 bytes from 8.8.8.8: icmp_seq=2 ttl=118 time=64.1 ms
64 bytes from 8.8.8.8: icmp_seq=3 ttl=118 time=137.7 ms
64 bytes from 8.8.8.8: icmp_seq=4 ttl=118 time=91.2 ms

--- 8.8.8.8 ping statistics ---
4 packets transmitted, 4 received, 0% packet loss, time 3004ms
rtt min/avg/max/mdev = 64.123/97.075/137.789/27.123 ms
"""

NIX_PING_PARTIAL_LOSS = """\
PING 192.168.0.1 (192.168.0.1) 56(84) bytes of data.
64 bytes from 192.168.0.1: icmp_seq=1 ttl=64 time=5.1 ms
64 bytes from 192.168.0.1: icmp_seq=3 ttl=64 time=10.2 ms

--- 192.168.0.1 ping statistics ---
4 packets transmitted, 2 received, 50% packet loss, time 3001ms
rtt min/avg/max/mdev = 5.100/7.650/10.200/2.550 ms
"""

NIX_PING_ALL_LOST = """\
PING 10.0.0.1 (10.0.0.1) 56(84) bytes of data.

--- 10.0.0.1 ping statistics ---
4 packets transmitted, 0 received, 100% packet loss, time 3000ms
"""

# ── nslookup fixtures ─────────────────────────────────────────────────────────

NSLOOKUP_OK = """\
Server:  dns.google
Address:  8.8.8.8

Non-authoritative answer:
Name:    google.com
Addresses:  2404:6800:4004:823::200e
          142.250.182.46
"""

NSLOOKUP_FAILED = """\
Server:  192.168.0.1
Address:  192.168.0.1

** server can't find google.com: SERVFAIL
"""

NSLOOKUP_NXDOMAIN = """\
Server:  8.8.8.8
Address:  8.8.8.8

** server can't find definitelynotarealdomain.xyz: NXDOMAIN
"""


class TestWindowsPing(unittest.TestCase):

    def test_all_received(self):
        r = _parse_windows_ping("8.8.8.8", WIN_PING_OK)
        self.assertEqual(r.sent, 4)
        self.assertEqual(r.received, 4)
        self.assertEqual(r.loss_pct, 0.0)
        self.assertTrue(r.reachable)

    def test_average_latency(self):
        r = _parse_windows_ping("8.8.8.8", WIN_PING_OK)
        self.assertEqual(r.avg_ms, 96.0)

    def test_partial_loss(self):
        r = _parse_windows_ping("192.168.0.1", WIN_PING_PARTIAL_LOSS)
        self.assertEqual(r.loss_pct, 50.0)
        self.assertTrue(r.reachable)

    def test_all_lost_not_reachable(self):
        r = _parse_windows_ping("10.0.0.1", WIN_PING_ALL_LOST)
        self.assertFalse(r.reachable)
        self.assertEqual(r.loss_pct, 100.0)
        self.assertIsNone(r.avg_ms)

    def test_host_preserved(self):
        r = _parse_windows_ping("8.8.8.8", WIN_PING_OK)
        self.assertEqual(r.host, "8.8.8.8")

    def test_empty_input_warns(self):
        r = _parse_windows_ping("8.8.8.8", "")
        self.assertFalse(r.reachable)
        self.assertTrue(len(r.warnings) > 0)

    def test_no_warnings_on_valid_input(self):
        r = _parse_windows_ping("8.8.8.8", WIN_PING_OK)
        self.assertEqual(r.warnings, [])


class TestLinuxPing(unittest.TestCase):

    def test_all_received(self):
        r = _parse_linux_ping("8.8.8.8", NIX_PING_OK)
        self.assertEqual(r.sent, 4)
        self.assertEqual(r.received, 4)
        self.assertEqual(r.loss_pct, 0.0)
        self.assertTrue(r.reachable)

    def test_average_latency(self):
        r = _parse_linux_ping("8.8.8.8", NIX_PING_OK)
        self.assertAlmostEqual(r.avg_ms, 97.075)

    def test_partial_loss(self):
        r = _parse_linux_ping("192.168.0.1", NIX_PING_PARTIAL_LOSS)
        self.assertEqual(r.loss_pct, 50.0)
        self.assertTrue(r.reachable)

    def test_all_lost_not_reachable(self):
        r = _parse_linux_ping("10.0.0.1", NIX_PING_ALL_LOST)
        self.assertFalse(r.reachable)
        self.assertEqual(r.loss_pct, 100.0)

    def test_empty_input_warns(self):
        r = _parse_linux_ping("8.8.8.8", "")
        self.assertTrue(len(r.warnings) > 0)

    def test_no_warnings_on_valid_input(self):
        r = _parse_linux_ping("8.8.8.8", NIX_PING_OK)
        self.assertEqual(r.warnings, [])


class TestNslookup(unittest.TestCase):

    def test_resolves_successfully(self):
        r = _parse_nslookup("google.com", NSLOOKUP_OK)
        self.assertTrue(r.resolved)
        self.assertEqual(r.address, "142.250.182.46")

    def test_host_preserved(self):
        r = _parse_nslookup("google.com", NSLOOKUP_OK)
        self.assertEqual(r.host, "google.com")

    def test_no_warnings_on_success(self):
        r = _parse_nslookup("google.com", NSLOOKUP_OK)
        self.assertEqual(r.warnings, [])

    def test_server_fail_not_resolved(self):
        r = _parse_nslookup("google.com", NSLOOKUP_FAILED)
        self.assertFalse(r.resolved)
        self.assertTrue(len(r.warnings) > 0)

    def test_nxdomain_not_resolved(self):
        r = _parse_nslookup("definitelynotarealdomain.xyz", NSLOOKUP_NXDOMAIN)
        self.assertFalse(r.resolved)
        self.assertTrue(len(r.warnings) > 0)

    def test_server_parsed(self):
        self.assertEqual(_parse_nslookup("google.com", NSLOOKUP_OK).server, "8.8.8.8")

    def test_server_parsed_on_failure(self):
        self.assertEqual(_parse_nslookup("google.com", NSLOOKUP_FAILED).server, "192.168.0.1")

    def test_empty_input_warns(self):
        r = _parse_nslookup("google.com", "")
        self.assertFalse(r.resolved)
        self.assertTrue(len(r.warnings) > 0)


# ── Traceroute fixtures ───────────────────────────────────────────────────────

# AP alive (hop 1), upstream router dead (hop 2) — the TP-Link scenario
WIN_TRACE_UPSTREAM_DEAD = """\
Tracing route to 8.8.8.8 over a maximum of 15 hops:

  1     2 ms     3 ms     2 ms  192.168.0.1
  2     *        *        *     Request timed out.
  3     *        *        *     Request timed out.

Trace complete.
"""

WIN_TRACE_OK = """\
Tracing route to 8.8.8.8 over a maximum of 15 hops:

  1     2 ms     2 ms     2 ms  192.168.0.1
  2    10 ms    11 ms    10 ms  196.20.1.1
  3    32 ms    31 ms    33 ms  8.8.8.8

Trace complete.
"""

NIX_TRACE_UPSTREAM_DEAD = """\
traceroute to 8.8.8.8 (8.8.8.8), 15 hops max, 60 byte packets
 1  192.168.0.1  2.345 ms  2.123 ms  2.456 ms
 2  * * *
 3  * * *
"""

NIX_TRACE_OK = """\
traceroute to 8.8.8.8 (8.8.8.8), 15 hops max, 60 byte packets
 1  192.168.0.1  2.3 ms  2.1 ms  2.4 ms
 2  196.20.1.1  10.1 ms  10.3 ms  10.2 ms
 3  8.8.8.8  32.5 ms  31.9 ms  33.1 ms
"""


class TestTracert(unittest.TestCase):

    def test_hop_count(self):
        r = _parse_tracert("8.8.8.8", WIN_TRACE_UPSTREAM_DEAD)
        self.assertEqual(len(r.hops), 3)

    def test_first_hop_ip(self):
        r = _parse_tracert("8.8.8.8", WIN_TRACE_UPSTREAM_DEAD)
        self.assertEqual(r.hops[0].ip, "192.168.0.1")

    def test_first_hop_not_timed_out(self):
        r = _parse_tracert("8.8.8.8", WIN_TRACE_UPSTREAM_DEAD)
        self.assertFalse(r.hops[0].timed_out)

    def test_second_hop_timed_out(self):
        r = _parse_tracert("8.8.8.8", WIN_TRACE_UPSTREAM_DEAD)
        self.assertTrue(r.hops[1].timed_out)

    def test_first_unreachable_is_hop_2(self):
        r = _parse_tracert("8.8.8.8", WIN_TRACE_UPSTREAM_DEAD)
        self.assertEqual(r.first_unreachable(), 2)

    def test_last_reachable_ip(self):
        r = _parse_tracert("8.8.8.8", WIN_TRACE_UPSTREAM_DEAD)
        self.assertEqual(r.last_reachable_ip(), "192.168.0.1")

    def test_full_trace_no_timeouts(self):
        r = _parse_tracert("8.8.8.8", WIN_TRACE_OK)
        self.assertIsNone(r.first_unreachable())
        self.assertEqual(r.last_reachable_ip(), "8.8.8.8")

    def test_latency_averaged(self):
        r = _parse_tracert("8.8.8.8", WIN_TRACE_OK)
        self.assertAlmostEqual(r.hops[0].avg_ms, 2.0)

    def test_empty_input_warns(self):
        r = _parse_tracert("8.8.8.8", "")
        self.assertTrue(len(r.warnings) > 0)


class TestTraceroute(unittest.TestCase):

    def test_second_hop_timed_out(self):
        r = _parse_traceroute("8.8.8.8", NIX_TRACE_UPSTREAM_DEAD)
        self.assertTrue(r.hops[1].timed_out)

    def test_first_unreachable_is_hop_2(self):
        r = _parse_traceroute("8.8.8.8", NIX_TRACE_UPSTREAM_DEAD)
        self.assertEqual(r.first_unreachable(), 2)

    def test_last_reachable_ip(self):
        r = _parse_traceroute("8.8.8.8", NIX_TRACE_UPSTREAM_DEAD)
        self.assertEqual(r.last_reachable_ip(), "192.168.0.1")

    def test_full_trace_reaches_destination(self):
        r = _parse_traceroute("8.8.8.8", NIX_TRACE_OK)
        self.assertIsNone(r.first_unreachable())
        self.assertEqual(r.last_reachable_ip(), "8.8.8.8")

    def test_empty_input_warns(self):
        r = _parse_traceroute("8.8.8.8", "")
        self.assertTrue(len(r.warnings) > 0)


if __name__ == "__main__":
    unittest.main()


# ── System resolver / candidate servers ───────────────────────────────────────

from netutils.checks import _parse_first_ipv4
from netutils.diagnose import _dns_candidates
from netutils.models import Adapter, AdaptersResult

GETENT_AHOSTSV4 = """\
142.251.47.14   STREAM google.com
142.251.47.14   DGRAM
142.251.47.14   RAW
"""


class TestFirstIpv4(unittest.TestCase):

    def test_resolve_dnsname_single_line(self):
        r = _parse_first_ipv4("google.com", "142.251.47.14\r\n")
        self.assertTrue(r.resolved)
        self.assertEqual(r.address, "142.251.47.14")

    def test_getent(self):
        self.assertEqual(_parse_first_ipv4("google.com", GETENT_AHOSTSV4).address, "142.251.47.14")

    def test_empty_warns(self):
        r = _parse_first_ipv4("google.com", "")
        self.assertFalse(r.resolved)
        self.assertEqual(len(r.warnings), 1)

    def test_server_is_none_for_system(self):
        self.assertIsNone(_parse_first_ipv4("google.com", "1.2.3.4").server)


class TestDnsCandidates(unittest.TestCase):

    def test_connected_adapters_then_public_deduped(self):
        ar = AdaptersResult(adapters=[
            Adapter(name="Ethernet", connected=True, dns=["192.168.0.1", "196.43.38.190"]),
            Adapter(name="NordLynx", connected=True, dns=["103.86.96.100", "1.1.1.1"]),
            Adapter(name="Wi-Fi", connected=False, dns=["9.9.9.9"]),
        ])
        self.assertEqual(_dns_candidates(ar),
                         ["192.168.0.1", "196.43.38.190", "103.86.96.100", "1.1.1.1", "8.8.8.8"])

    def test_no_adapters_gives_public(self):
        self.assertEqual(_dns_candidates(AdaptersResult()), ["1.1.1.1", "8.8.8.8"])
