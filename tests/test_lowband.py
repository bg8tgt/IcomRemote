# -*- coding: utf-8 -*-
"""540 kHz AM 测试：频率显示、记忆频道、波段、演示模式收发、扫描。"""
import os
import sys
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.core import models as models_mod  # noqa: E402
from app.core.models import ModelDatabase, bands_for  # noqa: E402
from app.core.radio import RadioController  # noqa: E402
from app.ui.widgets.freq_display import format_frequency  # noqa: E402
from app.ui.widgets.memory_list import MemoryChannel  # noqa: E402

MW = 540_000


class TestLowBandAM(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt5.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication(sys.argv)
        cls.db = ModelDatabase()
        cls.radio = RadioController(cls.db)
        cls.radio.set_model("IC-7100")
        cls.radio.open_demo()
        end = time.time() + 15
        while time.time() < end and not cls.radio.connected:
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.radio.close()

    def test_01_format_540k(self):
        self.assertEqual(format_frequency(MW), "0.540.000")
        self.assertEqual(format_frequency(198_000), "0.198.000")

    def test_02_bands_include_mw(self):
        spec = self.db.get("IC-7100")
        bands = dict(bands_for(spec))
        self.assertIn("中波", bands)
        self.assertEqual(bands["中波"], MW)
        self.assertIn("长波", bands)

    def test_03_set_540k_am(self):
        self.radio.set_frequency(MW)
        self.radio.set_mode("AM")
        time.sleep(0.4)
        self.assertEqual(int(self.radio.last_freq), MW)
        self.assertEqual(str(self.radio.last_mode[0]).upper(), "AM")
        # 1 kHz 上调后仍在中波
        self.radio.set_frequency(MW + 1000)
        time.sleep(0.3)
        self.assertEqual(int(self.radio.last_freq), MW + 1000)

    def test_04_memory_channel_roundtrip(self):
        ch = MemoryChannel(name="中波 540", freq=MW, mode="AM",
                           tone_hz=0.0, offset_hz=0)
        data = ch.to_dict()
        back = MemoryChannel.from_dict(data)
        self.assertEqual(back.freq, MW)
        self.assertEqual(back.mode, "AM")
        self.assertEqual(back.tone_hz, 0.0)
        self.assertEqual(back.offset_hz, 0)

    def test_05_sweep_around_540k(self):
        got = {"n": 0}

        def _on_partial(_pts):
            got["n"] += 1

        self.radio.spectrumPartial.connect(_on_partial)
        self.radio.set_frequency(MW)
        self.radio.set_mode("AM")
        self.radio.start_sweep(span=120_000, points=24, center_hz=MW)
        end = time.time() + 20
        while time.time() < end and self.radio.sweeping():
            time.sleep(0.02)
        # 扫描线程结束后，把排队中的 partial 信号派发完
        from PyQt5.QtWidgets import QApplication
        app = QApplication.instance()
        for _ in range(60):
            if app is not None:
                app.processEvents()
            time.sleep(0.02)
        self.assertFalse(self.radio.sweeping())
        self.radio.spectrumPartial.disconnect(_on_partial)
        self.assertGreater(got["n"], 0, "540 kHz 附近应至少返回一帧扫描数据")
        self.assertLessEqual(self.radio.last_sweep_ms(), 60_000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
