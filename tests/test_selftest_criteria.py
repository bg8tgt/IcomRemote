# -*- coding: utf-8 -*-
"""自检判据单元测试（v1.7.8）：不依赖真机、不依赖硬件，纯数据驱动。

覆盖：
  (a) 中心完全稳定（drift=0）+ fps 达标 + 有帧 ⇒ 通过
  (b) 中心有任意漂移 ⇒ 不通过
  (c) S 表全帧恒定（lo==hi）⇒ 「无信号（正常）」，不算失败
  (d) 帧数为 0 或 fps < 8 ⇒ 不通过
另外验证报告里写入了 drift 与 echo_dropped。
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.core.selftest import (  # noqa: E402
    DEFAULT_SECONDS,
    FULL_SCALE,
    Selftest540,
    judge_frames,
)

CENTER = 540_000


def _frames(count, lo=590, hi=606):
    """构造 count 帧起伏的表值（保证 lo != hi，fps 可调）。"""
    span = max(1, hi - lo + 1)
    return [lo + (i % span) for i in range(count)]


class _FakeRadio(object):
    """假 radio：只提供 _evaluate/_write_report 需要的表面。"""

    def __init__(self, echo_dropped=0):
        self.echo_dropped = echo_dropped
        self.closed = False
        self.stopped = 0

    def stop_sweep(self, silent=True):
        self.stopped += 1

    def close(self):
        self.closed = True


class _FakeRadioQObject(object):
    """_evaluate 需要 QObject parent 时用的壳（Selftest540.__init__ 要求 parent 是 QObject）。"""


class TestJudgeFrames(unittest.TestCase):
    """纯判据函数：无 Qt、无硬件。"""

    def test_a_stable_center_passes(self):
        frames = _frames(150)               # 150 帧 / 15 s = 10 fps >= 8
        centers = [CENTER] * 150            # drift == 0
        res = judge_frames(frames, centers, DEFAULT_SECONDS)
        self.assertEqual(res["drift"], 0)
        self.assertGreaterEqual(res["fps"], 8.0)
        self.assertEqual(res["verdict"], "pass", res["reason"])

    def test_b_drift_fails(self):
        frames = _frames(150)
        centers = [CENTER] * 75 + [CENTER + 50] * 75    # 540000 与 540050 混着
        res = judge_frames(frames, centers, DEFAULT_SECONDS)
        self.assertEqual(res["drift"], 50)
        self.assertEqual(res["verdict"], "fail")
        self.assertIn("漂移", res["reason"])

    def test_c_constant_smeter_is_no_signal(self):
        frames = [597] * 200                # 本地无载波：S 表恒定 597
        res = judge_frames(frames, [CENTER] * 200, DEFAULT_SECONDS)
        self.assertEqual(res["verdict"], "no_signal", res["reason"])
        self.assertIn("无信号", res["reason"])

    def test_c2_constant_smeter_with_drift_still_fails(self):
        frames = [597] * 200
        centers = [CENTER] * 100 + [CENTER + 30] * 100
        res = judge_frames(frames, centers, DEFAULT_SECONDS)
        self.assertEqual(res["verdict"], "fail")
        self.assertEqual(res["drift"], 30)

    def test_d_zero_frames_fails(self):
        res = judge_frames([], [], DEFAULT_SECONDS)
        self.assertEqual(res["verdict"], "fail")
        self.assertEqual(res["frames"], 0)

    def test_d2_low_fps_fails(self):
        frames = _frames(60)                # 60 / 15 = 4 fps < 8
        res = judge_frames(frames, [CENTER] * 60, DEFAULT_SECONDS)
        self.assertEqual(res["verdict"], "fail")
        self.assertIn("刷新率过低", res["reason"])

    def test_full_scale_still_fails(self):
        res = judge_frames([FULL_SCALE] * 200, [CENTER] * 200, DEFAULT_SECONDS)
        self.assertEqual(res["verdict"], "fail")
        self.assertIn("满度", res["reason"])


class _Evaluator(Selftest540):
    """用假 QObject radio 驱动真实 _evaluate（不连硬件）。"""

    def __init__(self, frames, centers, echo_dropped=0, seconds=DEFAULT_SECONDS):
        from PyQt5.QtCore import QObject

        radio = QObject()
        radio.stop_sweep = lambda silent=True: None
        radio.close = lambda: None
        radio.echo_dropped = echo_dropped
        fd, self._report = tempfile.mkstemp(suffix=".log")
        os.close(fd)
        super(_Evaluator, self).__init__(radio, seconds=seconds,
                                         report_path=self._report,
                                         printer=lambda *a: None)
        self.frames = list(frames)
        self.centers = list(centers)
        self.samples = [(i * 0.1, v) for i, v in enumerate(frames)]

    def report_text(self):
        with open(self._report, "r", encoding="utf-8") as fh:
            return fh.read()

    def cleanup(self):
        try:
            os.remove(self._report)
        except OSError:
            pass


class TestEvaluateIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt5.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])

    def test_pass_writes_drift_and_echo(self):
        ev = _Evaluator(_frames(150), [CENTER] * 150, echo_dropped=7)
        try:
            ev._evaluate()
            self.assertEqual(ev._result, 0)
            text = ev.report_text()
            self.assertIn("drift=0", text)
            self.assertIn("扫描回声丢弃：7 次", text)
            self.assertIn("逐帧原始表值", text)
        finally:
            ev.cleanup()

    def test_drift_verdict_is_fail(self):
        ev = _Evaluator(_frames(150), [CENTER] * 75 + [CENTER + 50] * 75)
        try:
            ev._evaluate()
            self.assertEqual(ev._result, 1)
            self.assertIn("漂移 50 Hz", ev.report_text())
            self.assertIn("drift=50", ev.report_text())
        finally:
            ev.cleanup()

    def test_no_signal_is_normal_not_failure(self):
        ev = _Evaluator([597] * 200, [CENTER] * 200, echo_dropped=3)
        try:
            ev._evaluate()
            self.assertEqual(ev._result, 0)
            text = ev.report_text()
            self.assertIn("无信号（正常）", text)
            self.assertNotIn("结论：未通过", text)
        finally:
            ev.cleanup()

    def test_low_fps_is_failure(self):
        ev = _Evaluator(_frames(60), [CENTER] * 60)
        try:
            ev._evaluate()
            self.assertEqual(ev._result, 1)
            self.assertIn("刷新率过低", ev.report_text())
        finally:
            ev.cleanup()

    def test_missing_echo_field_does_not_crash(self):
        from PyQt5.QtCore import QObject

        radio = QObject()            # 故意不提供 echo_dropped
        radio.stop_sweep = lambda silent=True: None
        radio.close = lambda: None
        fd, path = tempfile.mkstemp(suffix=".log")
        os.close(fd)
        ev = Selftest540(radio, report_path=path, printer=lambda *a: None)
        try:
            ev.frames = _frames(150)
            ev.centers = [CENTER] * 150
            ev._evaluate()
            self.assertEqual(ev._result, 0)
            with open(path, "r", encoding="utf-8") as fh:
                self.assertIn("扫描回声丢弃：0 次", fh.read())
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
