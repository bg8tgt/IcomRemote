import io
P = r"E:\逆向rs\IcomRemote\app\ui\widgets\spectrum.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:70])
    s = s.replace(old, new)

rep('''        self._pending_update = False''',
'''        self._pending_update = False
        self._smoothing_alpha = 0.0
        self._smoothed: List[int] = []
        self._wf_rate = 20.0
        self._wf_next_row = 0.0''')

rep('''    def set_amp_scale(self, scale: float) -> None:''',
'''    def set_smoothing_alpha(self, alpha: float) -> None:
        """帧间平滑（SDR# 的 Smoothing）：alpha 越大越平滑，0 = 关闭。"""
        self._smoothing_alpha = max(0.0, min(0.95, float(alpha)))
        self._smoothed = []

    def set_waterfall_rate(self, rows_per_sec: float) -> None:
        self._wf_rate = max(1.0, min(60.0, float(rows_per_sec)))

    def set_amp_scale(self, scale: float) -> None:''')

# 平滑在 set_data 中应用
rep('''        self._data = row
        if self._peak_hold:''',
'''        if self._smoothing_alpha > 0.0:
            if len(self._smoothed) != len(row):
                self._smoothed = list(row)
            else:
                a = self._smoothing_alpha
                self._smoothed = [int(b + (a_ - b) * (1.0 - a))
                                  for a_, b in zip(row, self._smoothed)]
            row = list(self._smoothed)
        self._data = row
        if self._peak_hold:''')

# 瀑布按设定速率追加（插值 tick 与整帧共用）
rep('''        # 瀑布每 2 个 tick 追加一行（≈15 行/秒），曲线仍然 30 fps 平滑
        self._blend_tick += 1
        if self._blend_tick % 2 == 0:
            self._waterfall.appendleft(row)
            self._wf_dirty = True''',
'''        interval = 1.0 / max(1.0, self._wf_rate)
        if now >= self._wf_next_row:
            self._wf_next_row = now + interval
            self._waterfall.appendleft(row)
            self._wf_dirty = True''')

# 峰值标记
rep('''        if self._peak_hold and self._peak and len(self._peak) == n:''',
'''        if self._data:
            peak_v = max(self._data)
            if peak_v > 0:
                idx = self._data.index(peak_v)
                px = rect.left() + idx / (n - 1.0) * rect.width()
                db = self._db_of(peak_v)
                py = rect.bottom() - self._norm_of(db, lo, hi) * rect.height()
                p.setPen(QPen(QColor(theme.WARN), 1.4))
                p.drawLine(QPointF(px, py), QPointF(px, rect.top() + 2))
                p.drawText(QPointF(min(rect.right() - 120, px + 4), rect.top() + 12),
                           "%.4f MHz" % ((self._center - self._span // 2 +
                                          idx / (n - 1.0) * self._span) / 1e6))
        if self._peak_hold and self._peak and len(self._peak) == n:''')
io.open(P, "w", encoding="utf-8").write(s)
print("display improvements")

# 设置：平滑 / 瀑布速度
P2 = r"E:\逆向rs\IcomRemote\app\ui\dialogs\settings.py"
s2 = io.open(P2, encoding="utf-8").read()

def rep2(old, new, count=1):
    global s2
    assert s2.count(old) == count, (s2.count(old), old[:70])
    s2 = s2.replace(old, new)

if "cmb_smooth_alpha" not in s2:
    rep2('''        self.cmb_amp = QComboBox()''',
'''        self.cmb_smooth_alpha = QComboBox()
        for a, label in ((0.0, "关闭"), (0.3, "轻（0.3）"), (0.6, "中（0.6）"), (0.8, "重（0.8）")):
            self.cmb_smooth_alpha.addItem(label, a)
        self.cmb_wf_rate = QComboBox()
        for r in (5, 10, 20, 30):
            self.cmb_wf_rate.addItem("%d 行/秒" % r, r)
        self.cmb_amp = QComboBox()''')
    rep2('''        form.addRow("波形幅度", self.cmb_amp)''',
'''        form.addRow("波形平滑", self.cmb_smooth_alpha)
        form.addRow("瀑布速度", self.cmb_wf_rate)
        form.addRow("波形幅度", self.cmb_amp)''')
    rep2('''        "amp_scale": float(s.value("display/amp_scale", 1.0) or 1.0),''',
'''        "smooth_alpha": float(s.value("display/smooth_alpha", 0.0) or 0.0),
        "wf_rate": _as_int(s.value("display/wf_rate", 20), 20),
        "amp_scale": float(s.value("display/amp_scale", 1.0) or 1.0),''')
    rep2('''        self.cmb_amp.setCurrentIndex(max(0, self.cmb_amp.findData(float(display.get("amp_scale", 1.0)))))''',
'''        self.cmb_smooth_alpha.setCurrentIndex(max(0, self.cmb_smooth_alpha.findData(float(display.get("smooth_alpha", 0.0)))))
        self.cmb_wf_rate.setCurrentIndex(max(0, self.cmb_wf_rate.findData(int(display.get("wf_rate", 20)))))
        self.cmb_amp.setCurrentIndex(max(0, self.cmb_amp.findData(float(display.get("amp_scale", 1.0)))))''')
    rep2('''        s.setValue("display/amp_scale", float(self.cmb_amp.currentData() or 1.0))''',
'''        s.setValue("display/smooth_alpha", float(self.cmb_smooth_alpha.currentData() or 0.0))
        s.setValue("display/wf_rate", int(self.cmb_wf_rate.currentData() or 20))
        s.setValue("display/amp_scale", float(self.cmb_amp.currentData() or 1.0))''')
    io.open(P2, "w", encoding="utf-8").write(s2)
print("settings smooth/rate")

# main window 应用
P3 = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s3 = io.open(P3, encoding="utf-8").read()
if "set_smoothing_alpha" not in s3:
    s3 = s3.replace('''        self.spectrum.set_amp_scale(float(conf.get("amp_scale", 1.0)))''',
'''        self.spectrum.set_smoothing_alpha(float(conf.get("smooth_alpha", 0.0) or 0.0))
        self.spectrum.set_waterfall_rate(float(conf.get("wf_rate", 20) or 20))
        self.spectrum.set_amp_scale(float(conf.get("amp_scale", 1.0)))''', 1)
    io.open(P3, "w", encoding="utf-8").write(s3)
print("main apply")
