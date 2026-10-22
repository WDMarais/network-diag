import re
import unittest
from netutils import display as d


def strip_ansi(s: str) -> str:
    return re.sub(r"\033\[[0-9;]*m", "", s)


class TestPrefixHelpers(unittest.TestCase):
    def test_ok_has_checkmark(self):
        self.assertIn("✓", d.ok("good"))

    def test_warn_has_warning_sign(self):
        self.assertIn("⚠", d.warn("meh"))

    def test_err_has_cross(self):
        self.assertIn("✗", d.err("bad"))

    def test_message_preserved_through_ansi(self):
        for fn in (d.ok, d.warn, d.err):
            with self.subTest(fn=fn.__name__):
                self.assertIn("hello", strip_ansi(fn("hello")))


class TestSignal(unittest.TestCase):
    def test_none_returns_question_mark(self):
        self.assertIn("?", strip_ansi(d.signal(None)))

    def test_high_signal_is_green(self):
        self.assertIn(d.GREEN, d.signal(80))

    def test_mid_signal_is_yellow(self):
        self.assertIn(d.YELLOW, d.signal(50))

    def test_low_signal_is_red(self):
        self.assertIn(d.RED, d.signal(20))

    def test_boundaries(self):
        self.assertIn(d.GREEN,  d.signal(70))   # 70 = green threshold
        self.assertIn(d.YELLOW, d.signal(69))
        self.assertIn(d.YELLOW, d.signal(40))   # 40 = yellow threshold
        self.assertIn(d.RED,    d.signal(39))


class TestLoss(unittest.TestCase):
    def test_zero_loss_shows_zero(self):
        self.assertIn("0%", strip_ansi(d.loss(0)))

    def test_moderate_loss_shows_value(self):
        self.assertIn("20%", strip_ansi(d.loss(20)))

    def test_high_loss_is_red(self):
        self.assertIn(d.RED, d.loss(50))

    def test_zero_loss_is_green(self):
        self.assertIn(d.GREEN, d.loss(0))


class TestLatency(unittest.TestCase):
    def test_none_returns_empty_string(self):
        self.assertEqual(d.latency(None), "")

    def test_fast_is_green(self):
        self.assertIn(d.GREEN, d.latency(10))

    def test_moderate_is_yellow(self):
        self.assertIn(d.YELLOW, d.latency(60))

    def test_slow_is_red(self):
        self.assertIn(d.RED, d.latency(200))

    def test_value_appears_in_output(self):
        self.assertIn("42", strip_ansi(d.latency(42)))


if __name__ == "__main__":
    unittest.main()
