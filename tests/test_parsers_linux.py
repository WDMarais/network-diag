import unittest
from netutils.parsers.adapters import _parse_ip_addr
from netutils.parsers.wifi import (
    _find_wlan_iface, _parse_iw_link, _parse_iw_scan,
    _rssi_to_pct, _freq_to_band_channel,
)


IP_ADDR_FIXTURE = """\
1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue state UNKNOWN group default qlen 1000
    link/loopback 00:00:00:00:00:00 brd 00:00:00:00:00:00
    inet 127.0.0.1/8 scope host lo
       valid_lft forever preferred_lft forever
2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc mq state UP group default qlen 1000
    link/ether b8:27:eb:aa:bb:cc brd ff:ff:ff:ff:ff:ff
    inet 192.168.1.50/24 brd 192.168.1.255 scope global dynamic eth0
       valid_lft 86391sec preferred_lft 86391sec
3: wlan0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc mq state UP group default qlen 1000
    link/ether b8:27:eb:dd:ee:ff brd ff:ff:ff:ff:ff:ff
    inet 192.168.1.51/24 brd 192.168.1.255 scope global dynamic wlan0
       valid_lft 86391sec preferred_lft 86391sec
4: docker0: <NO-CARRIER,BROADCAST,MULTICAST,UP> mtu 1500 qdisc noqueue state DOWN group default
    link/ether 02:42:ab:cd:ef:00 brd ff:ff:ff:ff:ff:ff
    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0
       valid_lft forever preferred_lft forever
"""

IP_ROUTE_FIXTURE = """\
default via 192.168.1.1 dev wlan0 proto dhcp src 192.168.1.51 metric 303
192.168.1.0/24 dev eth0 proto kernel scope link src 192.168.1.50
192.168.1.0/24 dev wlan0 proto kernel scope link src 192.168.1.51
"""

IW_DEV_FIXTURE = """\
phy#0
\tInterface wlan0
\t\tifindex 3
\t\twdev 0x1
\t\taddr b8:27:eb:dd:ee:ff
\t\tssid HomeNetwork
\t\ttype managed
\t\tchannel 6 (2437 MHz), width: 20 MHz, center1: 2437 MHz
\t\ttxpower 20.00 dBm
"""

IW_LINK_FIXTURE = """\
Connected to aa:bb:cc:dd:ee:ff (on wlan0)
\tSSID: HomeNetwork
\tfreq: 2437
\tRX: 12345678 bytes (98765 packets)
\tTX: 1234567 bytes (12345 packets)
\tsignal: -65 dBm
\trx bitrate: 144.4 MBit/s MCS 15 short GI
\ttx bitrate: 130.0 MBit/s MCS 15
\tbss flags:\tshort-preamble short-slot-time
\tdtim period:\t2
\tbeacon int:\t100
"""

IW_SCAN_FIXTURE = """\
BSS aa:11:22:33:44:55(on wlan0)
\tlast seen: 1234.56s [boottime]
\tfreq: 2437
\tsignal: -58.00 dBm
\tSSID: HomeNetwork
BSS bb:22:33:44:55:66(on wlan0)
\tlast seen: 5678.90s [boottime]
\tfreq: 5180
\tsignal: -70.00 dBm
\tSSID: HomeNetwork
BSS cc:33:44:55:66:77(on wlan0)
\tlast seen: 9012.34s [boottime]
\tfreq: 2412
\tsignal: -85.00 dBm
\tSSID: NeighbourWifi
"""


class TestParseIpAddr(unittest.TestCase):

    def setUp(self):
        self.result = _parse_ip_addr(IP_ADDR_FIXTURE, IP_ROUTE_FIXTURE)
        self.names  = [a.name for a in self.result.adapters]

    def test_skips_loopback(self):
        self.assertNotIn("lo", self.names)

    def test_skips_docker(self):
        self.assertNotIn("docker0", self.names)

    def test_finds_eth0(self):
        self.assertIn("eth0", self.names)

    def test_finds_wlan0(self):
        self.assertIn("wlan0", self.names)

    def test_eth0_ip(self):
        eth0 = next(a for a in self.result.adapters if a.name == "eth0")
        self.assertEqual(eth0.ip, "192.168.1.50")

    def test_wlan0_ip(self):
        wlan0 = next(a for a in self.result.adapters if a.name == "wlan0")
        self.assertEqual(wlan0.ip, "192.168.1.51")

    def test_gateway_assigned_to_wlan0(self):
        wlan0 = next(a for a in self.result.adapters if a.name == "wlan0")
        self.assertEqual(wlan0.gateway, "192.168.1.1")

    def test_no_gateway_for_eth0(self):
        eth0 = next(a for a in self.result.adapters if a.name == "eth0")
        self.assertIsNone(eth0.gateway)

    def test_connected_when_ip_present(self):
        for adapter in self.result.adapters:
            self.assertTrue(adapter.connected)

    def test_no_warnings_on_valid_input(self):
        self.assertEqual(self.result.warnings, [])

    def test_empty_input_warns(self):
        result = _parse_ip_addr("")
        self.assertTrue(result.warnings)

    def test_no_route_raw_still_parses(self):
        result = _parse_ip_addr(IP_ADDR_FIXTURE)
        self.assertIn("wlan0", [a.name for a in result.adapters])


class TestFindWlanIface(unittest.TestCase):

    def test_finds_wlan0(self):
        self.assertEqual(_find_wlan_iface(IW_DEV_FIXTURE), "wlan0")

    def test_returns_none_on_empty(self):
        self.assertIsNone(_find_wlan_iface(""))

    def test_returns_none_when_no_interface(self):
        self.assertIsNone(_find_wlan_iface("phy#0\n\tno interface here\n"))


class TestParseIwLink(unittest.TestCase):

    def setUp(self):
        self.result = _parse_iw_link("wlan0", IW_LINK_FIXTURE)
        self.iface  = self.result.iface

    def test_iface_present(self):
        self.assertIsNotNone(self.iface)

    def test_ssid_parsed(self):
        self.assertEqual(self.iface.ssid, "HomeNetwork")

    def test_bssid_parsed(self):
        self.assertEqual(self.iface.bssid, "aa:bb:cc:dd:ee:ff")

    def test_rssi_parsed(self):
        self.assertEqual(self.iface.rssi, -65)

    def test_signal_pct_computed(self):
        # -65 dBm → 2 * (-65 + 100) = 70%
        self.assertEqual(self.iface.signal_pct, 70)

    def test_band_from_freq(self):
        self.assertEqual(self.iface.band, "2.4 GHz")

    def test_channel_from_freq(self):
        # 2437 MHz → ch 6
        self.assertEqual(self.iface.channel, 6)

    def test_rx_mbps_parsed(self):
        self.assertAlmostEqual(self.iface.rx_mbps, 144.4)

    def test_connected_true(self):
        self.assertTrue(self.iface.connected)

    def test_not_connected_returns_no_iface(self):
        result = _parse_iw_link("wlan0", "Not connected.")
        self.assertIsNone(result.iface)
        self.assertTrue(result.warnings)

    def test_no_warnings_on_valid_input(self):
        self.assertEqual(self.result.warnings, [])


class TestParseIwScan(unittest.TestCase):

    def setUp(self):
        self.result   = _parse_iw_scan(IW_SCAN_FIXTURE)
        self.networks = self.result.networks
        self.ssids    = [n.ssid for n in self.networks]

    def test_two_distinct_networks(self):
        self.assertEqual(len(self.networks), 2)

    def test_homenetwork_present(self):
        self.assertIn("HomeNetwork", self.ssids)

    def test_neighbour_present(self):
        self.assertIn("NeighbourWifi", self.ssids)

    def test_homenetwork_has_two_bssids(self):
        home = next(n for n in self.networks if n.ssid == "HomeNetwork")
        self.assertEqual(len(home.bssids), 2)

    def test_signal_pct_computed(self):
        # -58 dBm → 2 * 42 = 84%
        home  = next(n for n in self.networks if n.ssid == "HomeNetwork")
        best  = max(home.bssids, key=lambda b: b.signal_pct or 0)
        self.assertEqual(best.signal_pct, 84)

    def test_band_2_4ghz(self):
        home = next(n for n in self.networks if n.ssid == "HomeNetwork")
        bssid_2g = next(b for b in home.bssids if b.band == "2.4 GHz")
        self.assertIsNotNone(bssid_2g)

    def test_band_5ghz(self):
        home = next(n for n in self.networks if n.ssid == "HomeNetwork")
        bssid_5g = next(b for b in home.bssids if b.band == "5 GHz")
        self.assertIsNotNone(bssid_5g)

    def test_channel_from_freq(self):
        # 2412 MHz → ch 1
        neighbour = next(n for n in self.networks if n.ssid == "NeighbourWifi")
        self.assertEqual(neighbour.bssids[0].channel, 1)

    def test_empty_warns_with_sudo_hint(self):
        result = _parse_iw_scan("")
        self.assertTrue(any("root" in w or "sudo" in w for w in result.warnings))

    def test_no_warnings_on_valid_input(self):
        self.assertEqual(self.result.warnings, [])


class TestHelpers(unittest.TestCase):

    def test_rssi_to_pct_good_signal(self):
        self.assertEqual(_rssi_to_pct(-50), 100)

    def test_rssi_to_pct_typical(self):
        self.assertEqual(_rssi_to_pct(-65), 70)

    def test_rssi_to_pct_poor(self):
        self.assertEqual(_rssi_to_pct(-85), 30)

    def test_rssi_to_pct_clamps_at_zero(self):
        self.assertEqual(_rssi_to_pct(-110), 0)

    def test_rssi_to_pct_clamps_at_hundred(self):
        self.assertEqual(_rssi_to_pct(-10), 100)

    def test_freq_2_4ghz_band(self):
        band, _ = _freq_to_band_channel(2437)
        self.assertEqual(band, "2.4 GHz")

    def test_freq_2_4ghz_channel(self):
        _, ch = _freq_to_band_channel(2437)
        self.assertEqual(ch, 6)

    def test_freq_5ghz_band(self):
        band, _ = _freq_to_band_channel(5180)
        self.assertEqual(band, "5 GHz")

    def test_freq_5ghz_channel(self):
        _, ch = _freq_to_band_channel(5180)
        self.assertEqual(ch, 36)


if __name__ == "__main__":
    unittest.main()
