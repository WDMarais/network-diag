import json
import sqlite3
import unittest
import unittest.mock
from netutils.collect import (
    Probe, Sample, _SCHEMA, _parse_curl_timing, vpn_active, open_db, store, summary_line,
)
from netutils.models import Adapter, AdaptersResult

URL = "https://www.google.com/generate_204"

CURL_OK     = "code=204 dns=0.031712 connect=0.038812 tls=0.291700 ttfb=0.299193 total=0.299500"
CURL_FAILED = "code=000 dns=0.000000 connect=0.000000 tls=0.000000 ttfb=0.000000 total=10.001234"
CURL_HTTP   = "code=200 dns=0.010000 connect=0.020000 tls=0.000000 ttfb=0.050000 total=0.051000"


class TestCurlTiming(unittest.TestCase):

    def test_stages_are_per_stage_not_cumulative(self):
        p = _parse_curl_timing(URL, CURL_OK)
        self.assertTrue(p.ok)
        self.assertEqual(p.ms, 299.5)
        self.assertEqual(p.extra, {"code": 204, "dns_ms": 31.7, "connect_ms": 7.1,
                                   "tls_ms": 252.9, "ttfb_ms": 7.5})

    def test_failed_request(self):
        p = _parse_curl_timing(URL, CURL_FAILED)
        self.assertFalse(p.ok)
        self.assertIsNone(p.ms)
        self.assertEqual(p.extra, {"code": 0})

    def test_plain_http_has_no_tls_stage(self):
        p = _parse_curl_timing(URL, CURL_HTTP)
        self.assertNotIn("tls_ms", p.extra)
        self.assertEqual(p.extra["ttfb_ms"], 30.0)

    def test_empty_output(self):
        p = _parse_curl_timing(URL, "")
        self.assertFalse(p.ok)

    def test_server_error_not_ok(self):
        self.assertFalse(_parse_curl_timing(URL, CURL_OK.replace("204", "503")).ok)


class TestVpnActive(unittest.TestCase):

    def test_connected_nordlynx(self):
        ar = AdaptersResult(adapters=[Adapter(name="Unknown adapter NordLynx", connected=True)])
        self.assertTrue(vpn_active(ar))

    def test_disconnected_nordlynx(self):
        ar = AdaptersResult(adapters=[Adapter(name="Unknown adapter NordLynx", connected=False),
                                      Adapter(name="Ethernet adapter Ethernet", connected=True)])
        self.assertFalse(vpn_active(ar))


def _sample(**kw) -> Sample:
    s = Sample(ts="2026-10-19T19:37:31+00:00", machine="m", platform="wsl2", vpn=False,
               iface="Ethernet", gateway="192.168.0.1")
    s.probes = [
        Probe("ping", "192.168.0.1", True, 1.0, 0.0),
        Probe("ping", "1.1.1.1", False, None, 100.0),
        Probe("dns", "system", True, 120.0, extra={"answer": "142.251.47.14"}),
        Probe("dns", "192.168.0.1", False, 2400.0),
        Probe("http", URL, True, 299.5, extra={"code": 204}),
    ]
    for k, v in kw.items():
        setattr(s, k, v)
    return s


class TestStore(unittest.TestCase):

    def test_round_trip(self):
        conn = open_db(":memory:")
        sid = store(conn, _sample(vpn=True))
        row = conn.execute("SELECT ts, vpn, iface FROM samples WHERE id=?", (sid,)).fetchone()
        self.assertEqual(row, ("2026-10-19T19:37:31+00:00", 1, "Ethernet"))
        probes = conn.execute("SELECT kind, target, ok, extra FROM probes WHERE sample_id=?", (sid,)).fetchall()
        self.assertEqual(len(probes), 5)
        self.assertEqual(json.loads(probes[2][3]), {"answer": "142.251.47.14"})
        self.assertIsNone(probes[0][3])

    def test_location_stored(self):
        conn = open_db(":memory:")
        sid = store(conn, _sample(location="home"))
        self.assertEqual(conn.execute("SELECT location FROM samples WHERE id=?", (sid,)).fetchone()[0], "home")

    def test_old_database_gains_location_column(self):
        conn = sqlite3.connect(":memory:")
        conn.executescript(_SCHEMA.replace(",\n    location    TEXT                    -- --location, else SSID, else gateway", ""))
        self.assertNotIn("location", {r[1] for r in conn.execute("PRAGMA table_info(samples)")})
        conn.execute("INSERT INTO samples (ts, machine, platform, vpn) VALUES ('t', 'm', 'wsl2', 0)")
        with unittest.mock.patch.object(sqlite3, "connect", return_value=conn):
            conn = open_db(":memory:")
        self.assertIn("location", {r[1] for r in conn.execute("PRAGMA table_info(samples)")})
        self.assertEqual(conn.execute("SELECT count(*) FROM samples").fetchone()[0], 1)

    def test_schema_is_idempotent(self):
        conn = open_db(":memory:")
        store(conn, _sample())
        conn.executescript(_SCHEMA)
        self.assertEqual(conn.execute("SELECT count(*) FROM samples").fetchone()[0], 1)


class TestSummaryLine(unittest.TestCase):

    def test_failures_spelled_out(self):
        line = summary_line(_sample())
        self.assertIn("1.1.1.1 DOWN", line)
        self.assertIn("dns:192.168.0.1 FAIL", line)
        self.assertIn("direct", line)

    def test_successful_servers_omitted(self):
        line = summary_line(_sample())
        self.assertIn("dns:system 120.0ms", line)
        self.assertEqual(line.count("dns:"), 2)


if __name__ == "__main__":
    unittest.main()
