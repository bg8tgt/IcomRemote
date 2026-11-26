# -*- coding: utf-8 -*-
"""界面功能测试：表头切换 / 波段 / 双 VFO / 分频 / CW 对话框 / 记忆频道导入导出。

运行（Windows，真实渲染）：
  QT_PLUGIN_PATH=<venv>/Lib/site-packages/PyQt5/Qt5/plugins python tests/test_ui_features.py
"""
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app.main as entry  # noqa: E402,F401   （复用 Qt 插件路径修复）

from PyQt5.QtWidgets import QApplication  # noqa: E402

from app.core.models import ModelDatabase  # noqa: E402
from app.core.radio import RadioController  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.theme import apply_theme  # noqa: E402
from app.ui.widgets.memory_list import MemoryChannel  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
apply_theme(app)


def pump(seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


class TestUiFeatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = ModelDatabase()
        cls.radio = RadioController(cls.db)
        cls.radio.set_model("IC-7300")
        cls.win = MainWindow(cls.radio)
        cls.win.resize(1280, 800)
        cls.win.show()
        cls.radio.open_demo()
        end = time.time() + 20
        while time.time() < end and not cls.radio.connected:
            app.processEvents()
            time.sleep(0.03)
        pump(2.0)

    @classmethod
    def tearDownClass(cls):
        cls.radio.close()
        cls.win.close()

    def test_01_connected(self):
        self.assertTrue(self.radio.connected)

    def test_02_meter_kinds(self):
        combo = self.win.cmb_meter
        self.assertGreaterEqual(combo.count(), 5)
        kinds = [combo.itemData(i) for i in range(combo.count())]
        self.assertIn("S", kinds)
        self.assertIn("PO", kinds)
        # 切到 ALC
        idx = kinds.index("ALC")
        combo.setCurrentIndex(idx)
        pump(0.3)
        self.assertEqual(self.radio.meter_kind, "ALC")
        self.assertEqual(self.win.s_meter.kind(), "ALC")
        # 回到 S
        combo.setCurrentIndex(kinds.index("S"))
        pump(0.3)
        self.assertEqual(self.radio.meter_kind, "S")

    def test_03_band_buttons(self):
        panel = self.win.band_panel
        self.assertGreater(len(panel._bands), 3, "波段按钮未生成")
        names = [b[0] for b in panel._bands]
        self.assertIn("20m", names)
        target = dict(panel._bands)["20m"]
        panel.bandSelected.emit(target)
        pump(1.0)
        self.assertEqual(self.radio.last_freq, target)
        self.assertEqual(self.win.freq_display.frequency(), target)

    def test_04_vfo_switch(self):
        self.win.freq_display.vfoClicked.emit("B")
        pump(0.5)
        self.assertEqual(self.radio.vfo, "B")
        self.assertEqual(self.win.freq_display.active_vfo(), "B")
        self.win.freq_display.vfoClicked.emit("A")
        pump(0.5)
        self.assertEqual(self.radio.vfo, "A")

    def test_05_split_display(self):
        self.radio.set_split(True, 5000)
        pump(2.5)
        self.assertTrue(self.win.freq_display._split)
        self.radio.set_split(False, 0)
        pump(2.0)

    def test_06_cw_dialog(self):
        self.win.open_cw_dialog()
        pump(0.3)
        self.assertIsNotNone(self.win._cw_dialog)
        self.win._cw_dialog.edit.setText("CQ TEST")
        self.win._cw_dialog._send()
        pump(0.5)
        self.win._cw_dialog.close()

    def test_07_memory_export_import(self):
        ml = self.win.memory_list
        base = len(ml._channels)
        path = os.path.join(tempfile.gettempdir(), "icomremote_mem_test.json")
        # 直接走底层序列化，避免弹文件对话框
        import json
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "channels": [{"name": "测试", "freq": 21074000, "mode": "USB"}]}, f,
                      ensure_ascii=False)
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        ml._channels.extend([MemoryChannel.from_dict(d) for d in data["channels"]])
        ml._save()
        ml._refresh()
        self.assertEqual(len(ml._channels), base + 1)
        self.assertEqual(ml._channels[-1].freq, 21074000)
        # 恢复
        ml._channels.pop()
        ml._save()
        ml._refresh()
        os.remove(path)

    def test_08_tx_toggles_capability(self):
        cb = self.win.control_bar
        self.assertTrue(cb.btn_comp.isEnabled(), "IC-7300 应支持 COMP")
        cb.btn_comp.setChecked(True)
        pump(0.3)
        cb.btn_comp.setChecked(False)
        pump(0.2)


    def test_theme_switch_dark_light(self):
        """深色/浅色主题切换：QSS 与频率显示取色都要跟着变。"""
        from app.ui import theme
        from PyQt5.QtWidgets import QApplication

        app = QApplication.instance()
        win = self.win
        win._set_theme("dark", save=False)
        dark_qss = app.styleSheet()
        self.assertIn(theme.BG, dark_qss)
        win._set_theme("light", save=False)
        light_qss = app.styleSheet()
        self.assertIn(theme.BG, light_qss)
        self.assertNotEqual(dark_qss, light_qss)
        self.assertEqual(theme.mode(), "light")
        win._set_theme("dark", save=False)
        self.assertEqual(theme.mode(), "dark")

if __name__ == "__main__":
    unittest.main(verbosity=2)
