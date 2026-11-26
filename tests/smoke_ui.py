# -*- coding: utf-8 -*-
"""界面/链路冒烟测试：演示模式下验证连接、频率、S 表、频谱与截图。

运行（Windows，真实渲染）：
  QT_PLUGIN_PATH=<venv>/Lib/site-packages/PyQt5/Qt5/plugins python tests/smoke_ui.py
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# 复用入口里的 Qt 插件路径修复
import app.main as entry  # noqa: E402,F401

from PyQt5.QtWidgets import QApplication  # noqa: E402

from app.core.models import ModelDatabase  # noqa: E402
from app.core.radio import RadioController  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.theme import apply_theme  # noqa: E402

app = QApplication(sys.argv)
apply_theme(app)
db = ModelDatabase()
radio = RadioController(db)
win = MainWindow(radio)
win.resize(1280, 800)
win.show()
app.processEvents()

state = {"freq": 0, "meter": 0, "spectrum": 0, "connected": False}
radio.frequencyChanged.connect(lambda hz: state.update(freq=hz))
radio.meterChanged.connect(lambda raw: state.update(meter=raw))
radio.spectrumReceived.connect(lambda f: state.update(spectrum=state["spectrum"] + 1))
radio.connectedChanged.connect(lambda ok: state.update(connected=bool(ok)))

radio.open_demo()
end = time.time() + 8
last_meter = None
meter_values = set()
while time.time() < end:
    app.processEvents()
    time.sleep(0.02)
    if state["meter"]:
        meter_values.add(state["meter"] // 200)

# 操作一遍：改频、切模式、PTT
radio.set_frequency(14_074_000)
radio.set_mode("USB", 2)
app.processEvents()
time.sleep(0.4)
radio.set_ptt(True)
app.processEvents()
time.sleep(0.4)
radio.set_ptt(False)
app.processEvents()
time.sleep(0.4)

out_dir = os.path.join(ROOT, "docs", "screens")
os.makedirs(out_dir, exist_ok=True)
shot = os.path.join(out_dir, "smoke.png")
win.grab().save(shot)

checks = {
    "已连接": state["connected"],
    "收到频率": state["freq"] > 0,
    "S 表有变化": len(meter_values) >= 2,
    "收到频谱帧": state["spectrum"] > 0,
    "截图已保存": os.path.isfile(shot) and os.path.getsize(shot) > 5000,
}
ok = all(checks.values())
for name, val in checks.items():
    print(("[通过] " if val else "[失败] ") + name)
print("freq=%s meter_samples=%d spectrum=%d 截图=%s" %
      (state["freq"], len(meter_values), state["spectrum"], shot))
radio.close()
sys.exit(0 if ok else 1)
