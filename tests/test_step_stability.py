# -*- coding: utf-8 -*-
"""B/C 判据测试：步进稳定性（10 Hz 步进实证与钳制）、set_step 公开接口。

严禁污染真实用户配置：全部用独立 IniFormat 作用域 + 临时目录。
"""
import os
import shutil
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication

from app.ui.widgets.freq_display import STEPS, FreqDisplay

_app = QApplication.instance() or QApplication([])


class StepStabilityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="icom_step_")
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, self.tmp)
        QSettings.setDefaultFormat(QSettings.IniFormat)
        self.qs = QSettings(QSettings.IniFormat, QSettings.UserScope,
                            "IcomRemoteTest", "stepstab")

    def tearDown(self):
        self.qs.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _widget(self):
        fd = FreqDisplay(settings=self.qs)
        self.addCleanup(fd.deleteLater)
        return fd

    def test_defaults_to_1khz(self):
        self.assertEqual(self._widget().step(), 1000)

    def test_10hz_setting_is_clamped_on_startup(self):
        self.qs.setValue("freq/step", 10)
        self.qs.sync()
        fd = self._widget()
        self.assertEqual(fd.step(), 1000)
        self.assertEqual(int(self.qs.value("freq/step")), 1000)

    def test_clamp_records_original_value(self):
        self.qs.setValue("freq/step", 1)
        self.qs.sync()
        self.assertEqual(self._widget().step_clamped, 1)

    def test_no_clamp_for_legal_step(self):
        self.qs.setValue("freq/step", 5000)
        self.qs.sync()
        fd = self._widget()
        self.assertEqual(fd.step(), 5000)
        self.assertEqual(fd.step_clamped, 0)

    def test_set_step_valid_persists(self):
        fd = self._widget()
        self.assertTrue(fd.set_step(25000))
        self.assertEqual(fd.step(), 25000)
        self.assertEqual(int(self.qs.value("freq/step")), 25000)

    def test_set_step_invalid_rejected(self):
        fd = self._widget()
        self.assertFalse(fd.set_step(10))      # 10 Hz 非法（<1 kHz）
        self.assertEqual(fd.step(), 1000)

    def test_step_stable_across_tunable_toggle(self):
        """扫描期间可调谐状态会来回切换，步进必须完全一致（核心判据）。"""
        fd = self._widget()
        fd.set_step(1000)
        self.qs.sync()   # 跨 QSettings 实例读前必须 sync，否则读到缓存空值
        before, before_qs = fd.step(), int(self.qs.value("freq/step", 1000))
        for _ in range(5):
            fd.set_tunable(True)
            fd.set_tunable(False)
        self.assertEqual(fd.step(), before)
        # 跨实例读需兜底：set_step(1000) 在已是 1000 时是 no-op，不会新建该键
        self.assertEqual(int(self.qs.value("freq/step", before_qs)), before_qs)

    def test_all_steps_at_least_1khz(self):
        """STEPS 表允许保留低档，但任何 <1 kHz 档位必须被拒绝；
        且扫描结束（可调谐开关复位）后 step 必须精确等于 1000 Hz。

        原断言形如 assertGreaterEqual(hz, 1000 if hz >= 1000 else hz) 恒为真，
        属于同义反复，无法发现回归；这里换成可失败的实断言。
        """
        fd = self._widget()
        for hz, _label in STEPS:
            if hz < 1000:
                self.assertFalse(fd.set_step(hz), "%d Hz 低档必须被拒绝" % hz)
        fd.set_step(1000)
        for _ in range(3):                 # 模拟扫描期间可调谐开关反复切换
            fd.set_tunable(True)
            fd.set_tunable(False)
        self.assertEqual(fd.step(), 1000)  # 扫描结束后步进恰好 1 kHz
        self.assertIn((1, "1 Hz"), STEPS)  # 表本身保留低档，仅启动钳制


if __name__ == "__main__":
    unittest.main()
