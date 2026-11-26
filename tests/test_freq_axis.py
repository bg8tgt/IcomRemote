# -*- coding: utf-8 -*-
"""频谱坐标换算回归测试：center=540000 / span=250000（中波 540 kHz 测试约定）。"""
import unittest

from app.core import freq_axis


class TestFreqAxis(unittest.TestCase):
    CENTER = 540000
    SPAN = 250000

    def test_bounds(self):
        self.assertEqual(freq_axis.axis_bounds(self.CENTER, self.SPAN), (415000, 665000))

    def test_ticks_inside_range(self):
        lo, hi = freq_axis.axis_bounds(self.CENTER, self.SPAN)
        ticks = freq_axis.tick_values(self.CENTER, self.SPAN)
        self.assertTrue(ticks, "刻度不能为空")
        for t in ticks:
            self.assertGreaterEqual(t, lo)
            self.assertLessEqual(t, hi)

    def test_500k_tick_roundtrip(self):
        ticks = freq_axis.tick_values(self.CENTER, self.SPAN)
        self.assertIn(500000, ticks)
        frac = freq_axis.fraction_at_freq(self.CENTER, self.SPAN, 500000)
        self.assertAlmostEqual(frac, 0.34, places=6)
        self.assertEqual(freq_axis.freq_at_fraction(self.CENTER, self.SPAN, frac), 500000)

    def test_edges(self):
        self.assertEqual(freq_axis.freq_at_fraction(self.CENTER, self.SPAN, 0.0), 415000)
        self.assertEqual(freq_axis.freq_at_fraction(self.CENTER, self.SPAN, 1.0), 665000)

    def test_format_units(self):
        self.assertEqual(freq_axis.format_freq(500000), "500.0 kHz")
        self.assertEqual(freq_axis.format_freq(434400), "434.4 kHz")
        self.assertEqual(freq_axis.format_freq(144000000), "144.0000 MHz")
        self.assertEqual(freq_axis.format_freq(500000, decimals=0), "500 kHz")


if __name__ == "__main__":
    unittest.main()
