import io
# ---------- 1) 频谱控件：变化信号（便于持久化） ----------
P = r"E:\逆向rs\IcomRemote\app\ui\widgets\spectrum.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:70])
    s = s.replace(old, new)

rep('''    centerPanned = pyqtSignal(int)     # 拖动平移后的中心频率''',
'''    centerPanned = pyqtSignal(int)     # 拖动平移后的中心频率
    ampChanged = pyqtSignal(float)     # 波形幅度（Ctrl+滚轮）
    levelChanged = pyqtSignal(float)   # 电平偏移（Shift+滚轮）''')

rep('''        self._amp_scale = max(0.25, min(5.0, float(scale)))
        self.update()''',
'''        self._amp_scale = max(0.25, min(5.0, float(scale)))
        self.ampChanged.emit(self._amp_scale)
        self.update()''')

rep('''        self._level_offset = max(-60.0, min(60.0, float(db)))
        self.update()''',
'''        self._level_offset = max(-60.0, min(60.0, float(db)))
        self.levelChanged.emit(self._level_offset)
        self.update()''')
io.open(P, "w", encoding="utf-8").write(s)
print("signals added")

# ---------- 2) 设置对话框 ----------
P2 = r"E:\逆向rs\IcomRemote\app\ui\dialogs\settings.py"
s2 = io.open(P2, encoding="utf-8").read()

def rep2(old, new, count=1):
    global s2
    assert s2.count(old) == count, (s2.count(old), old[:70])
    s2 = s2.replace(old, new)

rep2('''        self.cmb_gamma = QComboBox()''',
'''        self.cmb_amp = QComboBox()
        for k in (0.5, 0.75, 1.0, 1.5, 2.0, 3.0):
            self.cmb_amp.addItem("幅度 %.2fx" % k, k)
        self.cmb_level = QComboBox()
        for db in (-30, -20, -10, 0, 10, 20, 30):
            self.cmb_level.addItem("电平 %+d dB" % db, db)
        self.cmb_gamma = QComboBox()''')

rep2('''        form.addRow("瀑布伽马", self.cmb_gamma)''',
'''        form.addRow("波形幅度", self.cmb_amp)
        form.addRow("电平高低", self.cmb_level)
        form.addRow("瀑布伽马", self.cmb_gamma)''')

rep2('''        "min_db": _as_int(s.value("display/min_db", -100), -100),''',
'''        "amp_scale": float(s.value("display/amp_scale", 1.0) or 1.0),
        "level_db": _as_int(s.value("display/level_db", 0), 0),
        "min_db": _as_int(s.value("display/min_db", -100), -100),''')

rep2('''        self.cmb_gamma.setCurrentIndex(max(0, self.cmb_gamma.findData(float(display.get("gamma", 1.0)))))''',
'''        self.cmb_amp.setCurrentIndex(max(0, self.cmb_amp.findData(float(display.get("amp_scale", 1.0)))))
        self.cmb_level.setCurrentIndex(max(0, self.cmb_level.findData(int(display.get("level_db", 0)))))
        self.cmb_gamma.setCurrentIndex(max(0, self.cmb_gamma.findData(float(display.get("gamma", 1.0)))))''')

rep2('''        s.setValue("display/gamma", float(self.cmb_gamma.currentData() or 1.0))''',
'''        s.setValue("display/amp_scale", float(self.cmb_amp.currentData() or 1.0))
        s.setValue("display/level_db", int(self.cmb_level.currentData() or 0))
        s.setValue("display/gamma", float(self.cmb_gamma.currentData() or 1.0))''')

rep2('''            "gamma": float(self.cmb_gamma.currentData() or 1.0),''',
'''            "amp_scale": float(self.cmb_amp.currentData() or 1.0),
            "level_db": int(self.cmb_level.currentData() or 0),
            "gamma": float(self.cmb_gamma.currentData() or 1.0),''')
io.open(P2, "w", encoding="utf-8").write(s2)
print("settings added")

# ---------- 3) main_window：应用 + 持久化 ----------
P3 = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s3 = io.open(P3, encoding="utf-8").read()

def rep3(old, new, count=1):
    global s3
    assert s3.count(old) == count, (s3.count(old), old[:70])
    s3 = s3.replace(old, new)

rep3('''        self.spectrum.set_gamma(float(conf.get("gamma", 1.0)))''',
'''        self.spectrum.set_amp_scale(float(conf.get("amp_scale", 1.0)))
        self.spectrum.set_level_offset(float(conf.get("level_db", 0)))
        self.spectrum.set_gamma(float(conf.get("gamma", 1.0)))''')

rep3('''        self.spectrum.centerPanned.connect(self._on_spectrum_panned)''',
'''        self.spectrum.centerPanned.connect(self._on_spectrum_panned)
        self.spectrum.ampChanged.connect(self._on_spectrum_amp)
        self.spectrum.levelChanged.connect(self._on_spectrum_level)''')

rep3('''    def _on_spectrum_panned(self, hz: int) -> None:''',
'''    def _on_spectrum_amp(self, value: float) -> None:
        try:
            self._settings.setValue("display/amp_scale", float(value))
            self._display_conf["amp_scale"] = float(value)
        except Exception:  # noqa: BLE001
            pass
        self._status("波形幅度 %.2fx（Ctrl+滚轮可继续调）" % float(value))

    def _on_spectrum_level(self, value: float) -> None:
        try:
            self._settings.setValue("display/level_db", int(round(value)))
            self._display_conf["level_db"] = int(round(value))
        except Exception:  # noqa: BLE001
            pass
        self._status("电平 %+d dB（Shift+滚轮可继续调）" % int(round(value)))

    def _on_spectrum_panned(self, hz: int) -> None:''')
io.open(P3, "w", encoding="utf-8").write(s3)
print("main wired")
