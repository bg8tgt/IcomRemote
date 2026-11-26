# -*- coding: utf-8 -*-
"""B 项取证探针：步进在扫描前后是否被改动 + 持久化残留值实证。

离屏运行，绝不读写用户真实配置（QSettings 被重定向到临时目录）。
不连接任何硬件：_start_sweep_once 用桩控制器满足前置条件。
"""
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication

# ---- 隔离 QSettings 域（必须在构造 MainWindow 之前）----
TMP = tempfile.mkdtemp(prefix="icom_probe_b_")
QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, TMP)


class StubController(object):
    """只满足 _start_sweep_once 所需接口的桩，不碰任何硬件/线程。"""

    def __init__(self):
        self.connected = True
        self.last_freq = 540000
        self.user_freq = 540000
        self.sweep_center = 540000
        self.sweep_span = 120000
        self.started = 0

    def supports_scope(self):
        return False

    def start_sweep(self, span, points=None, dwell_ms=0, fast=True, center_hz=0):
        self.started += 1
        self.sweep_center = center_hz or 540000
        self.sweep_span = span or 120000
        return True


def main():
    app = QApplication.instance() or QApplication([])

    # 预置“残留值”= 10 Hz：模拟用户真实配置里持久化下来的旧步进
    seed = QSettings(QSettings.IniFormat, QSettings.UserScope,
                     "IcomRemote", "IcomRemote")
    seed.setValue("freq/step", 10)
    seed.sync()
    print("[seed] 预置隔离域 freq/step = 10")

    from app.core.models import ModelDatabase
    from app.core.radio import RadioController
    from app.ui.main_window import MainWindow

    controller = RadioController(ModelDatabase())   # 只构造，不连接任何硬件
    mw = MainWindow(controller)
    fd = mw.freq_display
    qs = mw._settings                      # MainWindow 自己那份（同一隔离域）

    a = fd.step()
    b = qs.value("freq/step")
    print("a) 构造后 fd.step()            = %r" % (a,))
    print("b) 构造后 QSettings freq/step  = %r  (type=%s)" % (b, type(b).__name__))

    # 走一次扫描启动路径（真实控制器对象，但不连接硬件：只满足前置条件）
    ctl = mw.controller
    for name, val in (("connected", True), ("last_freq", 540000), ("user_freq", 540000)):
        try:
            setattr(ctl, name, val)
        except Exception as exc:  # noqa: BLE001
            print("   [sweep] 无法设置 %s: %r" % (name, exc))
    mw._spectrum_on = True
    mw._span = 120000
    mw._start_sweep_once()
    mw._start_sweep_once()
    print("   [sweep] _scope_active=%r, connected=%r, supports_scope=%r"
          % (getattr(mw, "_scope_active", None), getattr(ctl, "connected", None),
             ctl.supports_scope()))

    # 收尾：不残留扫描/线程状态
    mw._spectrum_on = False
    mw._scope_active = False
    # 保留 controller（closeEvent 会用到），进程退出即可

    c = fd.step()
    d = qs.value("freq/step")
    print("c) 扫描后 fd.step()            = %r" % (c,))
    print("d) 扫描后 QSettings freq/step  = %r  (type=%s)" % (d, type(d).__name__))

    print("--- 判定 ---")
    print("step_clamped = %r  (0=未钳制；非0=被纠正的原始残留值)" % (getattr(fd, "step_clamped", None),))
    print("扫描前后 step 一致: %s" % ("YES" if a == c else "NO"))
    print("QSettings 已被回写为 1000: %s" % ("YES" if int(d) == 1000 else "NO"))
    print("修复前旧行为（无钳制）推算: saved=10 -> findData(10)=index1 -> step()=10 Hz")

    mw._scope_active = False


if __name__ == "__main__":
    main()
