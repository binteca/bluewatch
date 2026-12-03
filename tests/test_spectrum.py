"""Spectrum sweep and waterfall (spectrum.py): receive-only commands, the
shared CSV parser and the rows the page draws."""

import unittest
from datetime import datetime, timedelta

from bluewatch import sdr, spectrum


def dev(kind, serial=None, index=0):
    return sdr.SdrDevice(kind, serial, index)


class CommandTest(unittest.TestCase):
    def test_sweep_tools_are_receive_only_and_per_kind(self):
        self.assertEqual(spectrum.sweep_command(dev("rtl", "1", 2), 400, 500)[:3], ["rtl_power", "-f", "400M:500M:208333"])
        self.assertIn("2", spectrum.sweep_command(dev("rtl", "1", 2), 400, 500))
        hackrf = spectrum.sweep_command(dev("hackrf", "abcd"), 1, 6000)
        self.assertEqual(hackrf, ["hackrf_sweep", "-f", "1:6000", "-w", "1000000", "-d", "abcd"])
        soapy = spectrum.sweep_command(dev("sdrplay"), 1, 2000)
        self.assertEqual(soapy[:3], ["soapy_power", "-d", "driver=sdrplay"])
        for tool in ("rtl_power", "hackrf_sweep", "soapy_power"):
            self.assertIn(tool, sdr.RX_ONLY_TOOLS)
        self.assertNotIn("hackrf_transfer", sdr.RX_ONLY_TOOLS)

    def test_range_is_kept_inside_what_the_radio_tunes(self):
        self.assertEqual(spectrum.clamp_range("rtl", 1, 9000), (24, 1700))
        self.assertEqual(spectrum.clamp_range("rtl", 900, 400), (400, 900))
        self.assertEqual(spectrum.clamp_range("hackrf", "x", None), (1, 6000))
        self.assertEqual(spectrum.clamp_range("rtl", 500, 500), (24, 1700))
        d = dev("sdrplay")
        self.assertEqual(spectrum.range_for(d, {d.key: [88, 108]}), (88, 108))
        self.assertEqual(spectrum.range_for(d, {d.key: "junk"}), (1, 2000))
        self.assertEqual(spectrum.load_ranges("not json"), {})
        self.assertIn("spectrum", sdr.ROLES)


class WaterfallTest(unittest.TestCase):
    def test_lines_become_rows(self):
        w = spectrum.Waterfall(100, 110, columns=10, row_seconds=5)
        t = datetime(2026, 12, 3, 12, 0, 0)
        # 100-105 MHz in 1 MHz bins, then 105-110; one loud bin at 107.5 MHz
        self.assertTrue(w.feed("2026-12-03, 12:00:00, 100000000, 105000000, 1000000, 10, -60, -61, -62, -63, -64", t))
        self.assertTrue(w.feed("2026-12-03, 12:00:01, 105000000, 110000000, 1000000, 10, -60, -60, -20, -60, nan", t))
        self.assertFalse(w.feed("garbage", t))
        self.assertEqual(len(w.rows), 0)
        w.feed("2026-12-03, 12:00:06, 100000000, 105000000, 1000000, 10, -70, -70, -70, -70, -70", t + timedelta(seconds=6))
        self.assertEqual(len(w.rows), 1)
        row = w.rows[0]["db"]
        # the loudest value per column in the row wins; the nan column stays unknown
        self.assertEqual(row, [-60, -61, -62, -63, -64, -60, -60, -20, -60, None])
        self.assertEqual(w.column_mhz(7), 107.5)

    def test_slow_sweep_rows_keep_the_last_known_value(self):
        w = spectrum.Waterfall(100, 110, columns=10, row_seconds=5)
        t = datetime(2026, 12, 3, 12, 0, 0)
        w.feed("d, t, 100000000, 105000000, 1000000, 1, -50, -50, -50, -50, -50", t)
        w.flush(t + timedelta(seconds=5))
        w.feed("d, t, 105000000, 110000000, 1000000, 1, -40, -40, -40, -40, -40", t + timedelta(seconds=6))
        w.flush(t + timedelta(seconds=10))
        self.assertEqual(w.rows[1]["db"], [-50] * 5 + [-40] * 5)
        snap = w.snapshot(since=1)
        self.assertEqual([r["seq"] for r in snap["rows"]], [2])
        self.assertEqual((snap["lo"], snap["hi"], snap["columns"]), (100.0, 110.0, 10))

    def test_signals_are_the_humps_above_the_floor(self):
        w = spectrum.Waterfall(400, 500, columns=100, row_seconds=5)
        t = datetime(2026, 12, 3, 12, 0, 0)
        values = [-80.0] * 100
        values[33], values[34], values[35] = -60.0, -40.0, -55.0
        values[70] = -75.0     # not far enough above the floor
        w.feed("d, t, 400000000, 500000000, 1000000, 1, " + ", ".join(str(v) for v in values), t)
        w.flush(t + timedelta(seconds=5))
        self.assertEqual(w.signals(), [{"mhz": 434.5, "db": -40, "above": 40.0}])


if __name__ == "__main__":
    unittest.main()
