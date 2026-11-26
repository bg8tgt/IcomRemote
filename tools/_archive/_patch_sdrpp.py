import io
P = r"E:\逆向rs\IcomRemote\app\ui\dialogs\settings.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:60])
    s = s.replace(old, new)

# 色图换成 SDR++ 同款
rep('''        for name in ("青绿", "冰蓝", "琥珀"):
            self.cmb_palette.addItem(name, name)''',
'''        for name in ("Classic", "Classic Green", "Inferno", "Viridis", "GQRX",
                     "Electric", "Greyscale"):
            self.cmb_palette.addItem(name, name)''')

# 新增：自动量程 / 最小最大 dB / gamma / 亮度
rep('''        self.chk_peak = QCheckBox("显示峰值保持线")''',
'''        self.chk_peak = QCheckBox("显示峰值保持线")
        self.chk_auto_range = QCheckBox("自动量程（按当前帧 dB 分布）")
        self.spin_min_db = QComboBox()
        for db in (-140, -120, -100, -90, -80, -60):
            self.spin_min_db.addItem("%d dB" % db, db)
        self.spin_max_db = QComboBox()
        for db in (0, -10, -20, -30, -40):
            self.spin_max_db.addItem("%d dB" % db, db)
        self.spin_gamma = QComboBox()
        for g in (0.6, 0.8, 1.0, 1.3, 1.6, 2.0):
            self.spin_gamma.addItem("伽马 %.1f" % g, g)
        self.spin_bright = QComboBox()
        for v in (0.7, 0.85, 1.0, 1.2, 1.4):
            self.spin_bright.addItem("亮度 %.2f" % v, v)''')

rep('''        form.addRow("配色方案", self.cmb_palette)''',
'''        form.addRow("配色方案（SDR++）", self.cmb_palette)
        form.addRow("", self.chk_auto_range)
        form.addRow("量程下限", self.spin_min_db)
        form.addRow("量程上限", self.spin_max_db)
        form.addRow("瀑布伽马", self.spin_gamma)
        form.addRow("瀑布亮度", self.spin_bright)''')

# 恢复
rep('''        idx = self.cmb_palette.findData(display.get("palette", "青绿"))
        self.cmb_palette.setCurrentIndex(max(0, idx))''',
'''        idx = self.cmb_palette.findData(display.get("palette", "Classic"))
        self.cmb_palette.setCurrentIndex(max(0, idx))
        self.chk_auto_range.setChecked(bool(display.get("auto_range", False)))
        self.spin_min_db.setCurrentIndex(max(0, self.spin_min_db.findData(int(display.get("min_db", -100)))))
        self.spin_max_db.setCurrentIndex(max(0, self.spin_max_db.findData(int(display.get("max_db", 0)))))
        self.spin_gamma.setCurrentIndex(max(0, self.spin_gamma.findData(float(display.get("gamma", 1.0)))))
        self.spin_bright.setCurrentIndex(max(0, self.spin_bright.findData(float(display.get("brightness", 1.0)))))''')

# 保存
rep('''        s.setValue("display/palette", str(self.cmb_palette.currentData() or "青绿"))''',
'''        s.setValue("display/palette", str(self.cmb_palette.currentData() or "Classic"))
        s.setValue("display/auto_range", "1" if self.chk_auto_range.isChecked() else "0")
        s.setValue("display/min_db", int(self.spin_min_db.currentData() or -100))
        s.setValue("display/max_db", int(self.spin_max_db.currentData() or 0))
        s.setValue("display/gamma", float(self.spin_gamma.currentData() or 1.0))
        s.setValue("display/brightness", float(self.spin_bright.currentData() or 1.0))''')

# 默认值
rep('''        "palette": str(s.value("display/palette", "青绿")),''',
'''        "palette": str(s.value("display/palette", "Classic")),
        "auto_range": _as_bool(s.value("display/auto_range", False), False),
        "min_db": _as_int(s.value("display/min_db", -100), -100),
        "max_db": _as_int(s.value("display/max_db", 0), 0),
        "gamma": float(s.value("display/gamma", 1.0) or 1.0),
        "brightness": float(s.value("display/brightness", 1.0) or 1.0),''')
io.open(P, "w", encoding="utf-8").write(s)
print("settings spectrum params")

# ---------- main_window：应用 + 交互 ----------
P2 = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s2 = io.open(P2, encoding="utf-8").read()

def rep2(old, new, count=1):
    global s2
    assert s2.count(old) == count, (s2.count(old), old[:60])
    s2 = s2.replace(old, new)

rep2('''        self.spectrum.set_palette_name(str(conf.get("palette", "青绿")))''',
'''        self.spectrum.set_colormap(str(conf.get("palette", "Classic")))
        self.spectrum.set_auto_range(bool(conf.get("auto_range", False)))
        self.spectrum.set_range(float(conf.get("min_db", -100)), float(conf.get("max_db", 0)))
        self.spectrum.set_gamma(float(conf.get("gamma", 1.0)))
        self.spectrum.set_brightness(float(conf.get("brightness", 1.0)))''')

# 交互：单击对准、滚轮跨度、拖动平移
rep2('''        self.band_panel.bandSelected.connect(self._on_band_selected)''',
'''        self.band_panel.bandSelected.connect(self._on_band_selected)
        self.spectrum.tuned.connect(self._on_spectrum_tuned)
        self.spectrum.spanChanged.connect(self._on_spectrum_span)
        self.spectrum.centerPanned.connect(self._on_spectrum_panned)''')

rep2('''    def _on_band_selected(self, hz: int)''',
'''    def _on_spectrum_tuned(self, hz: int) -> None:
        if 10_000 <= int(hz) <= 1_300_000_000:
            self.controller.set_frequency(int(hz))

    def _on_spectrum_span(self, span: int) -> None:
        self._span = int(span)
        self._display_conf["span"] = int(span)
        try:
            self._settings.setValue("display/span", int(span))
        except Exception:  # noqa: BLE001
            pass
        if self._spectrum_on and self.controller.connected:
            self._apply_spectrum_state()

    def _on_spectrum_panned(self, hz: int) -> None:
        if 10_000 <= int(hz) <= 1_300_000_000:
            self.controller.set_frequency(int(hz))

    def _on_band_selected(self, hz: int)''')
io.open(P2, "w", encoding="utf-8").write(s2)
print("main window wiring")
