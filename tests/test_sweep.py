# -*- coding: utf-8 -*-
"""S 表扫描频谱测试（针对没有内置频谱的型号，如 IC-7100）。"""
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app.main as entry  # noqa: E402,F401

from PyQt5.QtWidgets import QApplication  # noqa: E402

from app.core.models import ModelDatabase  # noqa: E402
from app.core.radio import RadioController  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.theme import apply_theme  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
apply_theme(app)


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


class TestSweepSpectrum(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = ModelDatabase()
        cls.radio = RadioController(cls.db)
        cls.radio.set_model("IC-7100")          # 无内置频谱的型号
        cls.win = MainWindow(cls.radio)
        cls.win.resize(1280, 800)
        cls.win.show()
        cls.radio.open_demo()
        end = time.time() + 20
        while time.time() < end and not cls.radio.connected:
            app.processEvents()
            time.sleep(0.03)
        pump(1.5)

    @classmethod
    def tearDownClass(cls):
        cls.radio.close()
        cls.win.close()

    def test_01_no_internal_scope(self):
        self.assertFalse(self.radio.supports_scope(), "IC-7100 不应支持内置频谱")

    def test_02_sweep_produces_frames(self):
        frames = []
        self.radio.spectrumReceived.connect(lambda v: frames.append(len(v)))
        # 开频谱：应自动走 S 表扫描
        self.win._spectrum_source = "sweep"      # v1.2.0 起无内置频谱默认音频频谱
        self.win.act_spectrum.setChecked(True)
        self.win._on_spectrum_action(True)
        deadline = time.time() + 25
        while time.time() < deadline and not frames:
            app.processEvents()
            time.sleep(0.05)
        self.assertTrue(frames, "S 表扫描没有产生频谱数据")
        self.assertEqual(self.radio.spectrum_mode, "sweep")
        self.assertGreaterEqual(frames[0], 8)
        # 扫描结束应恢复原频率
        pump(3)
        self.assertGreater(self.radio.last_freq, 0)

    def test_03_stop_sweep(self):
        self.win.act_spectrum.setChecked(False)
        self.win._on_spectrum_action(False)
        pump(1.5)
        self.assertFalse(self.radio.sweeping())


if __name__ == "__main__":
    unittest.main(verbosity=2)
