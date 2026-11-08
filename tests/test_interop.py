"""diagnose.run's verdict when a Windows tool prints nothing.

Under load a WSL→Windows interop call can fail outright (empty stdout), which is not the
network being down. Only the subprocess boundary is faked (win.run / nix.run); the real
parsers and diagnose.run do the rest.
"""

import unittest
from unittest import mock

from netutils import detect, diagnose

from tests.test_checks import WIN_PING_ALL_LOST, WIN_PING_OK
from tests.test_parsers_adapters import IPCONFIG_FIXTURE

PS_SYSTEM_OK = "system\t12\t142.250.1.1\n"


def _windows(outputs: dict[str, str]):
    """A win.run that answers by program name; anything not listed prints nothing."""
    def run(cmd, timeout=15):
        return outputs.get(cmd[0], "")
    return run


def _diagnose(outputs: dict[str, str]):
    healthy = {"ipconfig.exe": IPCONFIG_FIXTURE, "ping.exe": WIN_PING_OK,
               "powershell.exe": PS_SYSTEM_OK}
    with mock.patch.object(detect, "PLATFORM", "wsl2"), \
         mock.patch.object(detect, "IS_WINDOWS_STACK", True), \
         mock.patch("netutils.win.run", _windows({**healthy, **outputs})):
        return diagnose.run(skip_scan=True, fast=True)


class TestTodaysVerdicts(unittest.TestCase):
    """Characterization: what diagnose.run says today, before interop failures are told apart."""

    def test_healthy_tools_say_connected(self):
        r = _diagnose({})
        self.assertEqual((r.status, r.failure_layer), ("connected", None))

    def test_real_packet_loss_is_offline_at_the_gateway(self):
        r = _diagnose({"ping.exe": WIN_PING_ALL_LOST})
        self.assertEqual((r.status, r.failure_layer), ("offline", "gateway"))

    def test_empty_ipconfig_reads_as_no_adapter(self):
        r = _diagnose({"ipconfig.exe": ""})
        self.assertEqual((r.status, r.failure_layer), ("offline", "link"))

    def test_empty_ping_reads_as_gateway_down(self):
        r = _diagnose({"ping.exe": ""})
        self.assertEqual((r.status, r.failure_layer), ("offline", "gateway"))

    def test_empty_powershell_reads_as_dns_down(self):
        r = _diagnose({"powershell.exe": ""})
        self.assertEqual((r.status, r.failure_layer), ("offline", "dns"))


if __name__ == "__main__":
    unittest.main()
