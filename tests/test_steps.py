import unittest
from netutils.models import TraceResult, Hop
from netutils.models import Guidance
from netutils.steps import (
    for_no_adapter, for_no_ip, for_gateway_unreachable,
    for_internet_unreachable, for_dns_failed, for_degraded,
)


def _trace(hops: list[tuple]) -> TraceResult:
    """Build a TraceResult from (number, ip_or_None) tuples."""
    result = TraceResult(host="8.8.8.8")
    for number, ip in hops:
        timed_out = ip is None
        result.hops.append(Hop(number=number, ip=ip, timed_out=timed_out))
    return result


class TestGuidanceShape(unittest.TestCase):
    """All guidance functions return a Guidance with non-empty required fields."""

    def _assert_valid(self, g: Guidance):
        self.assertIsInstance(g, Guidance)
        self.assertTrue(g.title)
        self.assertTrue(g.diagnosis)
        self.assertGreater(len(g.steps), 0)

    def test_no_adapter(self):       self._assert_valid(for_no_adapter())
    def test_no_ip(self):            self._assert_valid(for_no_ip())
    def test_gateway_unreachable(self): self._assert_valid(for_gateway_unreachable())
    def test_internet_no_trace(self):   self._assert_valid(for_internet_unreachable())
    def test_dns_failed(self):       self._assert_valid(for_dns_failed())
    def test_degraded(self):         self._assert_valid(for_degraded())


class TestInternetUnreachableRouting(unittest.TestCase):
    """for_internet_unreachable() picks the right guidance based on trace data."""

    def test_no_trace_returns_generic(self):
        g = for_internet_unreachable(trace=None)
        self.assertIn("router", g.diagnosis.lower())

    def test_hop1_dead_returns_gateway_guidance(self):
        trace = _trace([(1, None), (2, None)])
        g = for_internet_unreachable(trace=trace)
        # Should escalate to gateway guidance
        self.assertIn("local network", g.diagnosis.lower())

    def test_hop2_dead_returns_upstream_guidance(self):
        trace = _trace([(1, "192.168.0.1"), (2, None), (3, None)])
        g = for_internet_unreachable(trace=trace, gateway_ip="192.168.0.1")
        self.assertIn("hop 2", g.title.lower())

    def test_upstream_guidance_names_last_alive_ip(self):
        trace = _trace([(1, "192.168.0.1"), (2, None)])
        g = for_internet_unreachable(trace=trace, gateway_ip="192.168.0.1")
        self.assertIn("192.168.0.1", g.diagnosis)

    def test_upstream_guidance_has_shared_network_blocker(self):
        trace = _trace([(1, "192.168.0.1"), (2, None)])
        g = for_internet_unreachable(trace=trace)
        blocker_text = " ".join(g.blockers).lower()
        self.assertIn("shared", blocker_text)

    def test_full_trace_no_dead_hops_returns_generic(self):
        trace = _trace([(1, "192.168.0.1"), (2, "10.0.0.1"), (3, "8.8.8.8")])
        g = for_internet_unreachable(trace=trace)
        # No dead hops → generic guidance
        self.assertIn("router", g.diagnosis.lower())


class TestDegradedReasons(unittest.TestCase):

    def test_weak_signal_mentioned(self):
        g = for_degraded(signal_pct=25)
        self.assertIn("25%", g.diagnosis)

    def test_high_loss_mentioned(self):
        g = for_degraded(gateway_loss_pct=40.0)
        self.assertIn("40%", g.diagnosis)

    def test_high_latency_mentioned(self):
        g = for_degraded(avg_ms=200.0)
        self.assertIn("200ms", g.diagnosis)

    def test_no_args_still_valid(self):
        g = for_degraded()
        self.assertTrue(g.diagnosis)


if __name__ == "__main__":
    unittest.main()
