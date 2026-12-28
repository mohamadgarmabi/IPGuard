"""Unit tests for the speed meter (no network needed): python tests/speed_test.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipguard import speed  # noqa: E402
from ipguard.speed import Speed, SpeedMeter, format_speed  # noqa: E402


class FormatTest(unittest.TestCase):
    def test_units(self):
        for value, text in [(-5, "0 KB/s"), (0, "0 KB/s"), (499, "0 KB/s"), (1500, "2 KB/s"), (999_400, "999 KB/s"),
                            (999_600, "1.0 MB/s"), (2_440_000, "2.4 MB/s"), (99_960_000, "100 MB/s"),
                            (118e6, "118 MB/s"), (999.6e6, "1.0 GB/s"), (1.25e9, "1.2 GB/s")]:
            self.assertEqual(format_speed(value), text, value)


class MeterTest(unittest.TestCase):
    def meter(self, *samples):
        m = SpeedMeter()
        for now, counters in samples:
            m.add(now, counters)
        return m.speed

    def test_needs_two_samples(self):
        self.assertIsNone(self.meter((0, {"eth0": (10, 10)})))

    def test_sums_adapters_and_divides_by_time(self):
        self.assertEqual(self.meter((0, {"eth0": (0, 0), "wlan0": (100, 0)}),
                                    (2, {"eth0": (4000, 200), "wlan0": (1100, 0)})), Speed(2500, 100))

    def test_new_adapter_does_not_spike(self):
        self.assertEqual(self.meter((0, {"eth0": (0, 0)}), (1, {"eth0": (5, 5), "usb0": (10**9, 10**9)})), Speed(5, 5))

    def test_reset_keeps_previous_value(self):
        self.assertEqual(self.meter((0, {"eth0": (0, 0)}), (1, {"eth0": (50, 20)}), (2, {"eth0": (3, 1)})), Speed(50, 20))

    def test_sleep_and_clock_changes_start_over(self):
        first = [(0, {"eth0": (0, 0)}), (1, {"eth0": (50, 20)})]
        self.assertIsNone(self.meter(*first, (3600, {"eth0": (10**9, 0)})))
        self.assertIsNone(self.meter(*first, (-3600, {"eth0": (60, 30)})))


class AdapterTest(unittest.TestCase):
    def test_fallback_skips_tunnels_and_bridges(self):
        real = speed.sys.platform
        speed.sys.platform = "other"
        try:
            self.assertEqual(speed.physical_adapters(["lo", "eth0", "wlp3s0", "tun0", "wg0", "docker0", "veth1a", "Wi-Fi",
                                                      "vEthernet (WSL)", "nordlynx"]), {"eth0", "wlp3s0", "Wi-Fi"})
        finally:
            speed.sys.platform = real

    def test_live_sample(self):
        m = SpeedMeter()
        m.sample()
        self.assertTrue(m._physical, "no adapter found on this machine")


if __name__ == "__main__":
    unittest.main()
