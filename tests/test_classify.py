import unittest
from netutils import classify
from netutils.classify import OK, WARN, BAD, NA, judge, incidents, gaps
from netutils.collect import Probe, Sample, open_db, store
from netutils import serve

GW = "192.168.0.1"


def _probes(gw_loss=0.0, pub_loss=0.0, pub_ms=4.0, dns_ok=True, dns_ms=150.0, http_ok=True, http_ms=300.0,
            gw_ok=True, pub_ok=True):
    return [
        {"kind": "ping", "target": GW, "ok": gw_ok, "ms": 1.0, "loss_pct": gw_loss},
        {"kind": "ping", "target": "1.1.1.1", "ok": pub_ok, "ms": pub_ms, "loss_pct": pub_loss},
        {"kind": "dns", "target": "system", "ok": dns_ok, "ms": dns_ms, "loss_pct": None},
        {"kind": "dns", "target": GW, "ok": True, "ms": 2400.0, "loss_pct": None},
        {"kind": "http", "target": "u", "ok": http_ok, "ms": http_ms if http_ok else None, "loss_pct": None},
    ]


def _j(ts="2026-10-19T20:00:00+00:00", vpn=False, sid=1, **kw):
    return judge(sid, ts, "m", vpn, "Ethernet", GW, _probes(**kw))


class TestJudge(unittest.TestCase):

    def test_all_ok(self):
        j = _j()
        self.assertEqual(j.layers, {"router": OK, "internet": OK, "dns": OK, "https": OK})
        self.assertIsNone(j.blame)

    def test_router_loss_takes_blame_over_layers_above(self):
        j = _j(gw_loss=60.0, pub_loss=60.0, dns_ok=False)
        self.assertEqual(j.layers["router"], BAD)
        self.assertEqual(j.blame, "router")

    def test_public_loss_with_vpn_blames_vpn(self):
        self.assertEqual(_j(pub_loss=30.0, vpn=True).blame, "vpn")

    def test_public_loss_without_vpn_blames_isp(self):
        self.assertEqual(_j(pub_loss=30.0).blame, "isp")

    def test_public_icmp_loss_with_https_reachable_is_not_isp_failure(self):
        j = _j(pub_loss=100.0, http_ok=True)
        self.assertEqual(j.layers["internet"], OK)
        self.assertIsNone(j.blame)

    def test_loss_thresholds(self):
        self.assertEqual(_j(pub_loss=10.0).layers["internet"], OK)
        self.assertEqual(_j(pub_loss=20.0).layers["internet"], WARN)
        self.assertEqual(_j(pub_loss=50.0, http_ok=False).layers["internet"], BAD)
        self.assertEqual(_j(pub_ok=False, pub_loss=100.0, http_ok=False).layers["internet"], BAD)

    def test_high_rtt_is_warn(self):
        self.assertEqual(_j(pub_ms=400.0).layers["internet"], WARN)

    def test_dns_judged_by_system_resolver_only(self):
        # the slow router resolver in the fixture must not degrade the layer
        self.assertEqual(_j().layers["dns"], OK)
        self.assertEqual(_j(dns_ok=False).blame, "dns")
        self.assertEqual(_j(dns_ms=5000.0).layers["dns"], WARN)

    def test_https(self):
        self.assertEqual(_j(http_ok=False).blame, "https")
        self.assertEqual(_j(http_ms=3000.0).layers["https"], WARN)

    def test_missing_probes_are_na(self):
        j = judge(1, "2026-10-19T20:00:00+00:00", "m", False, None, None, [])
        self.assertEqual(set(j.layers.values()), {NA})
        self.assertIsNone(j.blame)


def _series(spec, start_min=0, step_s=30):
    """spec: list of (pub_loss, vpn); one sample per step."""
    out = []
    for i, (loss, vpn) in enumerate(spec):
        total = start_min * 60 + i * step_s
        ts = f"2026-10-19T20:{total // 60:02d}:{total % 60:02d}+00:00"
        out.append(_j(ts=ts, vpn=vpn, sid=len(out) + 1, pub_loss=loss, http_ok=loss < 50))
    return out


class TestIncidents(unittest.TestCase):

    def test_consecutive_bad_samples_merge(self):
        js = _series([(0, True), (30, True), (60, True), (0, True)])
        inc = incidents(js)
        self.assertEqual(len(inc), 1)
        self.assertEqual((inc[0].blame, inc[0].worst, inc[0].sample_ids), ("vpn", BAD, [2, 3]))

    def test_blame_change_splits(self):
        js = _series([(30, True), (30, False)])
        self.assertEqual([i.blame for i in incidents(js)], ["vpn", "isp"])

    def test_ok_sample_splits(self):
        js = _series([(30, False), (0, False), (30, False)])
        self.assertEqual(len(incidents(js)), 2)

    def test_location_change_splits(self):
        js = _series([(30, False), (30, False)])
        js[1].location = "elsewhere"
        self.assertEqual(len(incidents(js)), 2)

    def test_gap_splits(self):
        js = _series([(0, False), (30, False), (30, False)]) + _series([(30, False), (0, False)], start_min=30)
        for i, j in enumerate(js):
            j.id = i + 1
        self.assertEqual(len(gaps(js)), 1)
        self.assertEqual(len(incidents(js)), 2)


class TestGaps(unittest.TestCase):

    def test_regular_series_has_no_gaps(self):
        self.assertEqual(gaps(_series([(0, False)] * 10)), [])

    def test_sleep_is_a_gap(self):
        js = _series([(0, False)] * 5) + _series([(0, False)] * 5, start_min=20)
        self.assertEqual(gaps(js), [(js[4].ts, js[5].ts)])


class TestLoadAndServeData(unittest.TestCase):

    def test_round_trip_through_db(self):
        conn = open_db(":memory:")
        for i, loss in enumerate((0.0, 40.0)):
            s = Sample(ts=f"2099-01-01T00:00:{i * 30:02d}+00:00", machine="pi", platform="linux",
                       vpn=False, iface="eth0", gateway=GW)
            s.probes = [Probe("ping", GW, True, 1.0, 0.0), Probe("ping", "1.1.1.1", True, 5.0, loss),
                        Probe("dns", "system", True, 20.0), Probe("http", "u", True, 200.0)]
            store(conn, s)
        js = classify.load(conn, "2098-01-01T00:00:00+00:00")
        self.assertEqual([j.blame for j in js], [None, "isp"])

        d = serve.data(conn, hours=24 * 365 * 100)
        self.assertEqual(d["machines"], ["pi"])
        self.assertEqual(len(d["samples"]), 2)
        self.assertEqual(len(d["incidents"]), 1)

        self.assertEqual(d["locations"], [GW])          # no SSID or --location: the gateway
        self.assertEqual([j.location for j in js], [GW, GW])

        detail = serve.sample(conn, js[1].id)
        self.assertEqual(detail["machine"], "pi")
        self.assertEqual(len(detail["probes"]), 4)
        self.assertEqual(serve.sample(conn, 999), {})

    def test_location_filter_and_fallback(self):
        conn = open_db(":memory:")
        for i, (loc, ssid) in enumerate(((None, "h4h"), ("home", None), (None, None))):
            s = Sample(ts=f"2099-01-01T00:00:{i * 20:02d}+00:00", machine="pi", platform="linux",
                       vpn=False, iface="eth0", gateway=GW, ssid=ssid, location=loc)
            s.probes = [Probe("ping", GW, True, 1.0, 0.0)]
            store(conn, s)
        since = "2098-01-01T00:00:00+00:00"
        self.assertEqual([j.location for j in classify.load(conn, since)], ["h4h", "home", GW])
        self.assertEqual([j.id for j in classify.load(conn, since, location="h4h")], [1])
        self.assertEqual(set(serve.data(conn, hours=24 * 365 * 100)["locations"]), {"h4h", "home", GW})
        self.assertEqual(serve.sample(conn, 1)["location"], "h4h")


if __name__ == "__main__":
    unittest.main()
