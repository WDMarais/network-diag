"""diagnose.run's verdict when a Windows tool prints nothing.

Under load a WSL→Windows interop call can fail outright (empty stdout), which is not the
network being down. Only the subprocess boundary is faked (win.run / nix.run); the real
parsers and diagnose.run do the rest.
"""

import contextlib
import io
import unittest
from unittest import mock

from netutils import detect, diagnose
from netutils.checks import _parse_ps_dns, _parse_windows_ping
from netutils.classify import NA, OK, judge
from netutils.collect import summary_line, take_sample
from netutils.parsers.adapters import _parse_ipconfig

from tests.test_checks import NIX_PING_ALL_LOST, NIX_PING_OK, WIN_PING_ALL_LOST, WIN_PING_OK
from tests.test_parsers_adapters import IPCONFIG_FIXTURE

PS_SYSTEM_OK = "system\t12\t142.250.1.1\n"
CURL_OK = "code=200 dns=0.012 connect=0.030 tls=0.080 ttfb=0.150 total=0.200"


def _windows(outputs: dict[str, str]):
    """A win.run that answers by program name; anything not listed prints nothing."""
    def run(cmd, timeout=15):
        return outputs.get(cmd[0], "")
    return run


def _diagnose(outputs: dict[str, str], linux_ping: str = NIX_PING_OK, platform: str = "wsl2"):
    healthy = {"ipconfig.exe": IPCONFIG_FIXTURE, "ping.exe": WIN_PING_OK,
               "powershell.exe": PS_SYSTEM_OK}
    with mock.patch.object(detect, "PLATFORM", platform), \
         mock.patch.object(detect, "IS_WINDOWS_STACK", True), \
         mock.patch("netutils.win.run", _windows({**healthy, **outputs})), \
         mock.patch("netutils.nix.run", lambda cmd, timeout=15: linux_ping):
        return diagnose.run(skip_scan=True, fast=True)


class TestVerdicts(unittest.TestCase):
    """A Windows tool that printed nothing proves nothing about the network: on WSL the
    verdict is "Windows tools didn't answer", cross-checked from Linux, never OFFLINE."""

    def test_healthy_tools_say_connected(self):
        r = _diagnose({})
        self.assertEqual((r.status, r.failure_layer), ("connected", None))

    def test_real_packet_loss_is_offline_at_the_gateway(self):
        r = _diagnose({"ping.exe": WIN_PING_ALL_LOST})
        self.assertEqual((r.status, r.failure_layer), ("offline", "gateway"))

    def test_empty_ipconfig_is_interop_not_no_adapter(self):
        r = _diagnose({"ipconfig.exe": ""})
        self.assertEqual((r.status, r.failure_layer), ("interop", "link"))
        self.assertEqual(r.guidance.title, "Windows tools didn't answer")
        self.assertIn("ipconfig.exe printed nothing", r.guidance.diagnosis)
        self.assertIn("Linux reaches 8.8.8.8", r.guidance.diagnosis)

    def test_empty_ping_is_interop_not_gateway_down(self):
        r = _diagnose({"ping.exe": ""})
        self.assertEqual((r.status, r.failure_layer), ("interop", "gateway"))
        self.assertIn("ping.exe printed nothing", r.guidance.diagnosis)

    def test_empty_powershell_is_interop_not_dns_down(self):
        r = _diagnose({"powershell.exe": ""})
        self.assertEqual((r.status, r.failure_layer), ("interop", "dns"))
        self.assertIn("powershell.exe printed nothing", r.guidance.diagnosis)

    def test_linux_offline_too_is_still_not_a_windows_verdict(self):
        # Linux failing is evidence, so it is said; but the Windows view was never seen.
        r = _diagnose({"ipconfig.exe": ""}, linux_ping=NIX_PING_ALL_LOST)
        self.assertEqual(r.status, "interop")
        self.assertIn("Linux can't reach 8.8.8.8 either", r.guidance.diagnosis)

    def test_native_windows_keeps_todays_verdict(self):
        # No interop there: an empty ipconfig is something else, and not this item.
        r = _diagnose({"ipconfig.exe": ""}, platform="windows")
        self.assertEqual((r.status, r.failure_layer), ("offline", "link"))

    def test_footer_names_the_status(self):
        r = _diagnose({"ping.exe": ""})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            diagnose._render_footer(r)
        self.assertIn("WINDOWS TOOLS DIDN'T ANSWER", out.getvalue())
        self.assertNotIn("OFFLINE", out.getvalue())

    def test_connectivity_claims_nothing_about_layers_not_read(self):
        for tool, layer in (("ipconfig.exe", "link"), ("ping.exe", "gateway"),
                            ("powershell.exe", "dns")):
            with self.subTest(layer=layer):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    diagnose._render_connectivity(_diagnose({tool: ""}))
                for claim in ("unreachable", "none", "failed to resolve"):
                    self.assertNotIn(claim, out.getvalue())
                self.assertIn("not read", out.getvalue())


class TestEmptyOutputIsMarked(unittest.TestCase):
    """A Windows tool that printed nothing leaves `no_output` on its result: no output is
    no evidence either way, unlike output that reports a failure."""

    def test_empty_ipconfig(self):
        self.assertTrue(_parse_ipconfig("").no_output)
        self.assertFalse(_parse_ipconfig(IPCONFIG_FIXTURE).no_output)

    def test_empty_ping(self):
        self.assertTrue(_parse_windows_ping("8.8.8.8", "").no_output)
        self.assertFalse(_parse_windows_ping("8.8.8.8", WIN_PING_ALL_LOST).no_output)

    def test_empty_powershell(self):
        rs = _parse_ps_dns("google.com", ["system", "1.1.1.1"], "")
        self.assertEqual([r.no_output for r in rs], [True, True])

    def test_powershell_that_answered_for_some_servers(self):
        # One line missing is that query timing out, not interop failing.
        rs = _parse_ps_dns("google.com", ["system", "1.1.1.1"], PS_SYSTEM_OK)
        self.assertEqual([r.no_output for r in rs], [False, False])


def _sample(outputs: dict[str, str]):
    healthy = {"ipconfig.exe": IPCONFIG_FIXTURE, "ping.exe": WIN_PING_OK,
               "powershell.exe": PS_SYSTEM_OK, "curl.exe": CURL_OK}
    with mock.patch.object(detect, "PLATFORM", "wsl2"), \
         mock.patch.object(detect, "IS_WINDOWS_STACK", True), \
         mock.patch("netutils.win.run", _windows({**healthy, **outputs})), \
         mock.patch("netutils.nix.run", lambda cmd, timeout=15: ""):
        return take_sample()


def _judge(sample):
    probes = [{"kind": p.kind, "target": p.target, "ok": p.ok, "ms": p.ms,
               "loss_pct": p.loss_pct, "extra": p.extra} for p in sample.probes]
    return judge(1, sample.ts, "m", sample.vpn, sample.iface, sample.gateway, probes)


class TestCollector(unittest.TestCase):
    """The collector stores a silent Windows tool as not read, and the judge leaves that
    layer na with no blame: no incident from interop failing."""

    def test_healthy_sample_is_all_ok(self):
        j = _judge(_sample({}))
        self.assertEqual(set(j.layers.values()), {OK})

    def test_silent_ping_is_stored_as_not_read(self):
        pings = [p for p in _sample({"ping.exe": ""}).probes if p.kind == "ping"]
        self.assertTrue(pings and all(p.extra.get("no_output") for p in pings))

    def test_silent_ping_blames_nothing(self):
        # HTTPS still answered, so the internet is judged OK from it alone.
        j = _judge(_sample({"ping.exe": ""}))
        self.assertEqual(j.layers["router"], NA)
        self.assertEqual(j.detail["router"], "not read (Windows tools didn't answer)")
        self.assertIsNone(j.blame)

    def test_every_windows_tool_silent_blames_nothing(self):
        j = _judge(_sample({"ping.exe": "", "powershell.exe": "", "curl.exe": ""}))
        self.assertEqual(set(j.layers.values()), {NA})
        self.assertIsNone(j.blame)
        self.assertEqual(j.detail["dns"], "not read (Windows tools didn't answer)")

    def test_a_real_failure_still_blames(self):
        j = _judge(_sample({"ping.exe": WIN_PING_ALL_LOST, "curl.exe": ""}))
        self.assertEqual(j.blame, "router")

    def test_summary_line_says_not_read(self):
        line = summary_line(_sample({"ping.exe": ""}))
        self.assertIn("not read", line)
        self.assertNotIn("DOWN", line)


class TestBusyMachine(unittest.TestCase):
    """Load above the core count starves Windows too, so timings (and interop) suffer."""

    def _notes(self, load: float, cores: int = 12) -> list[str]:
        with mock.patch("os.getloadavg", lambda: (load, 0.0, 0.0)), \
             mock.patch("os.cpu_count", lambda: cores):
            return _diagnose({}).warnings

    def test_busy_machine_is_noted(self):
        self.assertIn("machine busy (load 24.5 on 12 cores): timings may be inflated",
                      self._notes(24.5))

    def test_normal_load_says_nothing(self):
        self.assertFalse([n for n in self._notes(6.0) if "busy" in n])


if __name__ == "__main__":
    unittest.main()
