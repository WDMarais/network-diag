import unittest
from netutils.parsers.wifi import _parse_netsh_interfaces, _parse_netsh_networks

INTERFACES_CONNECTED = """\
There is 1 interface on the system:

    Name                   : Wi-Fi
    Description            : Realtek 8822CE Wireless LAN 802.11ac PCI-E NIC
    GUID                   : 7f8ea9db-1b70-4e58-854b-5e82e834953d
    Physical address       : 30:c9:ab:de:3a:51
    State                  : connected
    SSID                   : AP_XMS_2
    AP BSSID               : 60:32:b1:2c:61:1c
    Band                   : 2.4 GHz
    Channel                : 11
    Receive rate (Mbps)    : 130
    Transmit rate (Mbps)   : 130
    Signal                 : 100%
    Rssi                   : -55
    Profile                : AP_XMS_2
"""

INTERFACES_POOR_SIGNAL = """\
There is 1 interface on the system:

    State                  : connected
    SSID                   : 5G_rain_9565
    AP BSSID               : b0:0a:d5:c5:95:65
    Band                   : 5 GHz
    Channel                : 36
    Receive rate (Mbps)    : 130
    Signal                 : 16%
    Rssi                   : -81
"""

NETWORKS_SINGLE = """\
There are 1 networks currently visible.

SSID 1 : AP_XMS_2
    Network type            : Infrastructure
    Authentication          : WPA2-Personal
    Encryption              : CCMP
    BSSID 1                 : 60:32:b1:2c:61:1c
         Signal             : 100%
         Radio type         : 802.11n
         Band               : 2.4 GHz
         Channel            : 11
         Bss Load:
             Connected Stations:         2
"""

NETWORKS_MULTI = """\
There are 3 networks currently visible.

SSID 1 : 5G_rain_9565
    BSSID 1                 : b0:0a:d5:c5:95:65
         Signal             : 45%
         Band               : 5 GHz
         Channel            : 36

SSID 2 : 9565_2G
    BSSID 1                 : b0:0a:d5:c4:95:65
         Signal             : 100%
         Band               : 2.4 GHz
         Channel            : 11

SSID 3 :
    BSSID 1                 : 42:77:46:83:dd:b7
         Signal             : 10%
         Band               : 5 GHz
         Channel            : 100
"""

NETWORKS_MULTI_BSSID = """\
SSID 1 : MeshNetwork
    BSSID 1                 : aa:bb:cc:dd:ee:01
         Signal             : 80%
         Band               : 5 GHz
         Channel            : 36
    BSSID 2                 : aa:bb:cc:dd:ee:02
         Signal             : 60%
         Band               : 2.4 GHz
         Channel            : 6
"""


class TestParseNetshInterfaces(unittest.TestCase):

    def test_ssid_parsed(self):
        r = _parse_netsh_interfaces(INTERFACES_CONNECTED)
        self.assertEqual(r.iface.ssid, "AP_XMS_2")

    def test_bssid_parsed(self):
        r = _parse_netsh_interfaces(INTERFACES_CONNECTED)
        self.assertEqual(r.iface.bssid, "60:32:b1:2c:61:1c")

    def test_signal_parsed(self):
        r = _parse_netsh_interfaces(INTERFACES_CONNECTED)
        self.assertEqual(r.iface.signal_pct, 100)

    def test_rssi_parsed(self):
        r = _parse_netsh_interfaces(INTERFACES_CONNECTED)
        self.assertEqual(r.iface.rssi, -55)

    def test_band_parsed(self):
        r = _parse_netsh_interfaces(INTERFACES_CONNECTED)
        self.assertEqual(r.iface.band, "2.4 GHz")

    def test_channel_parsed(self):
        r = _parse_netsh_interfaces(INTERFACES_CONNECTED)
        self.assertEqual(r.iface.channel, 11)

    def test_rx_mbps_parsed(self):
        r = _parse_netsh_interfaces(INTERFACES_CONNECTED)
        self.assertEqual(r.iface.rx_mbps, 130.0)

    def test_connected_state(self):
        r = _parse_netsh_interfaces(INTERFACES_CONNECTED)
        self.assertTrue(r.iface.connected)

    def test_poor_signal_rssi(self):
        r = _parse_netsh_interfaces(INTERFACES_POOR_SIGNAL)
        self.assertEqual(r.iface.rssi, -81)
        self.assertEqual(r.iface.signal_pct, 16)

    def test_no_warnings_on_valid_input(self):
        r = _parse_netsh_interfaces(INTERFACES_CONNECTED)
        self.assertEqual(r.warnings, [])

    def test_empty_input_warns_and_returns_no_iface(self):
        r = _parse_netsh_interfaces("")
        self.assertIsNone(r.iface)
        self.assertTrue(len(r.warnings) > 0)


class TestParseNetshNetworks(unittest.TestCase):

    def test_single_network_found(self):
        r = _parse_netsh_networks(NETWORKS_SINGLE)
        self.assertEqual(len(r.networks), 1)

    def test_network_ssid(self):
        r = _parse_netsh_networks(NETWORKS_SINGLE)
        self.assertEqual(r.networks[0].ssid, "AP_XMS_2")

    def test_bssid_signal(self):
        r = _parse_netsh_networks(NETWORKS_SINGLE)
        self.assertEqual(r.networks[0].bssids[0].signal_pct, 100)

    def test_bssid_stations(self):
        r = _parse_netsh_networks(NETWORKS_SINGLE)
        self.assertEqual(r.networks[0].bssids[0].stations, 2)

    def test_multiple_networks(self):
        r = _parse_netsh_networks(NETWORKS_MULTI)
        self.assertEqual(len(r.networks), 3)

    def test_hidden_network_empty_ssid(self):
        r = _parse_netsh_networks(NETWORKS_MULTI)
        ssids = [n.ssid for n in r.networks]
        self.assertIn("", ssids)

    def test_multiple_bssids_on_one_network(self):
        r = _parse_netsh_networks(NETWORKS_MULTI_BSSID)
        self.assertEqual(len(r.networks[0].bssids), 2)

    def test_best_signal_picks_strongest(self):
        r = _parse_netsh_networks(NETWORKS_MULTI_BSSID)
        self.assertEqual(r.networks[0].best_signal(), 80)

    def test_no_warnings_on_valid_input(self):
        r = _parse_netsh_networks(NETWORKS_SINGLE)
        self.assertEqual(r.warnings, [])

    def test_empty_input_warns(self):
        r = _parse_netsh_networks("")
        self.assertTrue(len(r.warnings) > 0)


if __name__ == "__main__":
    unittest.main()
