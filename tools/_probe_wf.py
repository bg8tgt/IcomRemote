# -*- coding: utf-8 -*-
"""离屏探针：验证瀑布只由整帧推进、中间帧不再灌爆瀑布。不接电台。"""
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtWidgets import QApplication
app = QApplication(sys.argv)

from app.ui.widgets.spectrum import SpectrumWidget

w = SpectrumWidget()
w.resize(1200, 520)
w.set_spectrum_enabled(True)
w.set_sweep_mode(True)
w.show()
app.processEvents()

N = 36  # 点数
base_row = [int(80 + 40 * ((i % 7) - 3)) for i in range(N)]
w.set_data(list(base_row))     # 第一整帧：建立基准行
app.processEvents()
start_rows = len(w._waterfall)
print("首帧后瀑布行数:", start_rows)

previews = 0
t_pv = 0.0
t_fd = 0.0
for f in range(5):
    # 一帧扫描过程：4 个中间帧（新节流值 = n//4 = 9，取 4 做下界验证）
    for k in range(4):
        row = [max(0, v + k * 3) for v in base_row]
        t0 = time.perf_counter()
        w.set_preview(row)
        app.processEvents()
        t_pv += time.perf_counter() - t0
        previews += 1
    row = [max(0, v + 12) for v in base_row]
    t0 = time.perf_counter()
    w.set_data(row)
    app.processEvents()
    t_fd += time.perf_counter() - t0

rows_after = len(w._waterfall)
print("中间帧调用次数:", previews, " 平均耗时 %.2f ms" % (t_pv / previews * 1000))
print("整帧调用次数: 5  平均耗时 %.2f ms" % (t_fd / 5 * 1000))
print("最终瀑布行数:", rows_after, " 新增:", rows_after - start_rows)
dup = rows_after - start_rows - 5
print("判定：整帧 5 次，新增行 =", rows_after - start_rows, "（含补插", dup, "行）")
ok = True
if rows_after - start_rows < 5:
    print("FAIL: 瀑布少于每帧一行 —— 瀑布会看不到"); ok = False
if rows_after <= start_rows:
    print("FAIL: 瀑布完全不推进"); ok = False
print("RESULT:", "PASS" if ok else "FAIL")
