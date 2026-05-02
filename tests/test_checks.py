import unittest
from netdiag.checks import _parse_windows_ping, _parse_linux_ping, _parse_nslookup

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

    def test_empty_input_warns(self):
        r = _parse_nslookup("google.com", "")
        self.assertFalse(r.resolved)
        self.assertTrue(len(r.warnings) > 0)


if __name__ == "__main__":
    unittest.main()
