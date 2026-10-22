import unittest
from netutils.checks import (
    _search_path_mtu, _finish_pmtu, _parse_iface_linux, _parse_iface_mtu_linux,
    _df_ping_passed_linux, _df_ping_passed_windows, _parse_subinterface_mtu_windows,
)
from netutils.models import PmtuResult
from netutils.steps import for_mtu_blackhole

# ── Fixtures ──────────────────────────────────────────────────────────────────

IP_ROUTE_GET = "8.8.8.8 via 172.28.128.1 dev eth0 src 172.28.135.12 uid 1000 \\    cache "
IP_LINK_SHOW = "2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1420 qdisc mq state UP mode DEFAULT group default qlen 1000\\    link/ether 00:15:5d:aa:bb:cc brd ff:ff:ff:ff:ff:ff"

LINUX_DF_OK = """\
PING 8.8.8.8 (8.8.8.8) 1372(1400) bytes of data.
1380 bytes from 8.8.8.8: icmp_seq=1 ttl=117 time=23.1 ms

--- 8.8.8.8 ping statistics ---
1 packets transmitted, 1 received, 0% packet loss, time 0ms
"""

LINUX_DF_TOO_BIG = """\
PING 8.8.8.8 (8.8.8.8) 1472(1500) bytes of data.
ping: local error: message too long, mtu=1420

--- 8.8.8.8 ping statistics ---
1 packets transmitted, 0 received, +1 errors, 100% packet loss, time 0ms
"""

LINUX_DF_TIMEOUT = """\
PING 8.8.8.8 (8.8.8.8) 1442(1470) bytes of data.

--- 8.8.8.8 ping statistics ---
1 packets transmitted, 0 received, 100% packet loss, time 0ms
"""

WIN_DF_OK = """\
Pinging 8.8.8.8 with 1372 bytes of data:
Reply from 8.8.8.8: bytes=1372 time=24ms TTL=117
"""

WIN_DF_FRAGMENT = """\
Pinging 8.8.8.8 with 1472 bytes of data:
Packet needs to be fragmented but DF set.
"""

WIN_DF_TIMEOUT = """\
Pinging 8.8.8.8 with 1442 bytes of data:
Request timed out.
"""

WIN_SUBINTERFACES = """\

   MTU  MediaSenseState   Bytes In  Bytes Out  Interface
------  ---------------  ---------  ---------  -------------
4294967295                1          0     123456  Loopback Pseudo-Interface 1
  1500                1  987654321   12345678  Ethernet
  1420                1   55555555    4444444  NordLynx
  1500                1      12345      67890  vEthernet (WSL (Hyper-V firewall))
"""


# ── Binary search ─────────────────────────────────────────────────────────────

class TestSearchPathMtu(unittest.TestCase):

    def _limit(self, limit):
        return lambda mtu: mtu <= limit

    def test_finds_exact_limit(self):
        for limit in (1200, 1201, 1372, 1420, 1499):
            self.assertEqual(_search_path_mtu(self._limit(limit), 1200, 1500), limit)

    def test_ceil_passes_returns_ceil(self):
        self.assertEqual(_search_path_mtu(self._limit(9000), 1200, 1500), 1500)

    def test_floor_fails_returns_none(self):
        self.assertIsNone(_search_path_mtu(self._limit(1000), 1200, 1500))

    def test_floor_above_ceil_clamps(self):
        self.assertEqual(_search_path_mtu(self._limit(9000), 1300, 1280), 1280)

    def test_probe_count_is_logarithmic(self):
        calls = []
        def ok(mtu):
            calls.append(mtu)
            return mtu <= 1372
        _search_path_mtu(ok, 1200, 1500)
        self.assertLessEqual(len(calls), 2 + 9)   # floor + ceil + log2(300)


# ── Verdict ───────────────────────────────────────────────────────────────────

class TestFinishPmtu(unittest.TestCase):

    def test_blackhole_when_path_below_configured(self):
        r = PmtuResult(host="8.8.8.8", configured_mtu=1500, path_mtu=1420)
        _finish_pmtu(r)
        self.assertTrue(r.reachable)
        self.assertTrue(r.blackhole)
        self.assertEqual(r.wasted(), 80)

    def test_no_blackhole_when_matching(self):
        r = PmtuResult(host="8.8.8.8", configured_mtu=1420, path_mtu=1420)
        _finish_pmtu(r)
        self.assertTrue(r.reachable)
        self.assertFalse(r.blackhole)

    def test_no_blackhole_when_configured_unknown(self):
        r = PmtuResult(host="8.8.8.8", path_mtu=1400)
        _finish_pmtu(r)
        self.assertFalse(r.blackhole)
        self.assertIsNone(r.wasted())

    def test_unmeasured_warns_and_unreachable(self):
        r = PmtuResult(host="8.8.8.8", configured_mtu=1500)
        _finish_pmtu(r)
        self.assertFalse(r.reachable)
        self.assertFalse(r.blackhole)
        self.assertEqual(len(r.warnings), 1)


# ── Parsers ───────────────────────────────────────────────────────────────────

class TestLinuxParsers(unittest.TestCase):

    def test_iface_from_route_get(self):
        self.assertEqual(_parse_iface_linux(IP_ROUTE_GET), "eth0")

    def test_iface_missing(self):
        self.assertIsNone(_parse_iface_linux(""))

    def test_mtu_from_link_show(self):
        self.assertEqual(_parse_iface_mtu_linux(IP_LINK_SHOW), 1420)

    def test_mtu_missing(self):
        self.assertIsNone(_parse_iface_mtu_linux(""))

    def test_df_ok(self):        self.assertTrue(_df_ping_passed_linux(LINUX_DF_OK))
    def test_df_too_big(self):   self.assertFalse(_df_ping_passed_linux(LINUX_DF_TOO_BIG))
    def test_df_timeout(self):   self.assertFalse(_df_ping_passed_linux(LINUX_DF_TIMEOUT))


class TestWindowsParsers(unittest.TestCase):

    def test_df_ok(self):        self.assertTrue(_df_ping_passed_windows(WIN_DF_OK))
    def test_df_fragment(self):  self.assertFalse(_df_ping_passed_windows(WIN_DF_FRAGMENT))
    def test_df_timeout(self):   self.assertFalse(_df_ping_passed_windows(WIN_DF_TIMEOUT))

    def test_subinterface_takes_smallest_non_loopback(self):
        self.assertEqual(_parse_subinterface_mtu_windows(WIN_SUBINTERFACES), 1420)

    def test_subinterface_empty(self):
        self.assertIsNone(_parse_subinterface_mtu_windows(""))


# ── Guidance ──────────────────────────────────────────────────────────────────

class TestMtuBlackholeGuidance(unittest.TestCase):

    def test_names_iface_and_path_mtu(self):
        g = for_mtu_blackhole(PmtuResult(host="8.8.8.8", iface="eth0",
                                         configured_mtu=1500, path_mtu=1420))
        self.assertTrue(g.title)
        self.assertIn("eth0", g.diagnosis)
        self.assertIn("1420", g.steps[0])

    def test_unknown_configured_still_valid(self):
        g = for_mtu_blackhole(PmtuResult(host="8.8.8.8", path_mtu=1420))
        self.assertIn("a larger value", g.diagnosis)
        self.assertGreater(len(g.steps), 0)


if __name__ == "__main__":
    unittest.main()
