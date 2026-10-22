import unittest
from netutils.parsers.adapters import _parse_ipconfig

# Trimmed but representative ipconfig /all fixture
IPCONFIG_FIXTURE = """\
Windows IP Configuration

   Host Name . . . . . . . . . . . . : DESKTOP-TEST

Ethernet adapter Ethernet:

   Media State . . . . . . . . . . . : Media disconnected
   Description . . . . . . . . . . . : Realtek PCIe GbE Family Controller
   Physical Address. . . . . . . . . : 8C-8C-AA-6F-C2-2A
   DHCP Enabled. . . . . . . . . . . : Yes

Wireless LAN adapter Wi-Fi:

   Description . . . . . . . . . . . : Realtek 8822CE Wireless LAN 802.11ac PCI-E NIC
   Physical Address. . . . . . . . . : 30-C9-AB-DE-3A-51
   DHCP Enabled. . . . . . . . . . . : Yes
   IPv4 Address. . . . . . . . . . . : 192.168.0.113(Preferred)
   Subnet Mask . . . . . . . . . . . : 255.255.255.0
   Default Gateway . . . . . . . . . : 192.168.0.1
   DNS Servers . . . . . . . . . . . : 192.168.0.1

Unknown adapter NordLynx:

   IPv4 Address. . . . . . . . . . . : 10.5.0.2(Preferred)
   Subnet Mask . . . . . . . . . . . : 255.255.0.0
   Default Gateway . . . . . . . . . :

Ethernet adapter vEthernet (WSL (Hyper-V firewall)):

   IPv4 Address. . . . . . . . . . . : 172.28.128.1(Preferred)
   Subnet Mask . . . . . . . . . . . : 255.255.240.0
   Default Gateway . . . . . . . . . :
"""

IPCONFIG_MULTI_DNS = """\
Wireless LAN adapter Wi-Fi:

   DHCP Enabled. . . . . . . . . . . : Yes
   IPv4 Address. . . . . . . . . . . : 10.0.0.5(Preferred)
   Default Gateway . . . . . . . . . : 10.0.0.1
   DNS Servers . . . . . . . . . . . : 103.86.96.100
                                       103.86.99.100
"""


class TestParseIpconfig(unittest.TestCase):

    def setUp(self):
        self.result = _parse_ipconfig(IPCONFIG_FIXTURE)

    def test_no_warnings_on_valid_input(self):
        self.assertEqual(self.result.warnings, [])

    def test_finds_all_adapter_blocks(self):
        names = [a.name for a in self.result.adapters]
        self.assertIn("Wireless LAN adapter Wi-Fi", names)
        self.assertIn("Ethernet adapter Ethernet", names)
        self.assertIn("Unknown adapter NordLynx", names)

    def test_skips_wsl_adapter(self):
        names = [a.name for a in self.result.adapters]
        self.assertFalse(any("WSL" in n for n in names))

    def test_wifi_adapter_ip(self):
        wifi = self._adapter("Wi-Fi")
        self.assertEqual(wifi.ip, "192.168.0.113")

    def test_wifi_adapter_gateway(self):
        wifi = self._adapter("Wi-Fi")
        self.assertEqual(wifi.gateway, "192.168.0.1")

    def test_wifi_adapter_connected(self):
        wifi = self._adapter("Wi-Fi")
        self.assertTrue(wifi.connected)

    def test_wifi_adapter_dns(self):
        wifi = self._adapter("Wi-Fi")
        self.assertIn("192.168.0.1", wifi.dns)

    def test_ethernet_disconnected(self):
        eth = self._adapter("Ethernet")
        self.assertFalse(eth.connected)

    def test_nordlynx_no_gateway(self):
        nord = self._adapter("NordLynx")
        self.assertIsNone(nord.gateway)

    def test_apipa_detection(self):
        from netutils.models import Adapter
        a = Adapter(name="test", ip="169.254.1.1")
        self.assertTrue(a.is_apipa())
        a.ip = "192.168.1.1"
        self.assertFalse(a.is_apipa())

    def test_multi_dns_servers(self):
        result = _parse_ipconfig(IPCONFIG_MULTI_DNS)
        wifi = next(a for a in result.adapters if "Wi-Fi" in a.name)
        self.assertEqual(len(wifi.dns), 2)
        self.assertIn("103.86.96.100", wifi.dns)
        self.assertIn("103.86.99.100", wifi.dns)

    def test_empty_input_produces_warning(self):
        result = _parse_ipconfig("")
        self.assertTrue(len(result.warnings) > 0)

    def _adapter(self, name_fragment: str):
        match = [a for a in self.result.adapters if name_fragment in a.name]
        self.assertEqual(len(match), 1, f"expected 1 adapter matching '{name_fragment}'")
        return match[0]


if __name__ == "__main__":
    unittest.main()
