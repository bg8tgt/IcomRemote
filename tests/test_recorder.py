# -*- coding: utf-8 -*-
"""录音 / 回放测试（演示模式）。"""
import os, sys, tempfile, time, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app.main as entry  # noqa
from PyQt5.QtWidgets import QApplication
from app.core.models import ModelDatabase
from app.core.radio import RadioController
from app.ui.main_window import MainWindow
from app.ui.theme import apply_theme
from app.core.recorder import WavRecorder, WavPlayer, RATE

app = QApplication.instance() or QApplication(sys.argv)
apply_theme(app)


def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents(); time.sleep(0.02)


class TestRecorder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.radio = RadioController(ModelDatabase())
        cls.radio.set_model("IC-7300")
        cls.win = MainWindow(cls.radio)
        cls.radio.open_demo()
        end = time.time() + 20
        while time.time() < end and not cls.radio.connected:
            app.processEvents(); time.sleep(0.03)
        pump(1.0)

    @classmethod
    def tearDownClass(cls):
        cls.radio.close(); cls.win.close()

    def test_01_record_and_play(self):
        path = os.path.join(tempfile.gettempdir(), "rigdeck_rec_test.wav")
        if os.path.exists(path):
            os.remove(path)
        self.win._recorder.start(path)
        pump(1.5)
        saved, seconds = self.win._recorder.stop()
        self.assertTrue(os.path.isfile(saved))
        self.assertGreater(os.path.getsize(saved), 44, "WAV 只有文件头")
        self.assertGreater(seconds, 0.1)
        # 回放：加载并取块
        player = WavPlayer()
        dur = player.load(saved)
        self.assertGreater(dur, 0.1)
        chunk = player.next_chunk()
        self.assertTrue(chunk)
        os.remove(saved)

    def test_02_ui_actions(self):
        self.win.start_recording()
        pump(1.0)
        self.assertTrue(self.win.act_rec_stop.isEnabled())
        self.win.stop_recording()
        pump(0.3)
        self.assertTrue(self.win.act_rec_play.isEnabled())
        self.win.play_recording()
        pump(0.5)
        self.win._play_timer.stop()
        self.win._player.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
