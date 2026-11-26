import io
# ---------- main_window：主题切换 ----------
P = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:70])
    s = s.replace(old, new)

rep('''        self.act_theme_dark = QAction("深色主题（默认）", self)
        self.act_theme_dark.setCheckable(True)
        self.act_theme_dark.setChecked(True)
        self.act_theme_dark.triggered.connect(self._reapply_theme)

        self.act_theme_light = QAction("浅色主题（未提供）", self)
        self.act_theme_light.setEnabled(False)''',
'''        self.act_theme_dark = QAction("深色主题", self)
        self.act_theme_dark.setCheckable(True)
        self.act_theme_dark.triggered.connect(lambda _=False: self._set_theme("dark"))

        self.act_theme_light = QAction("浅色主题", self)
        self.act_theme_light.setCheckable(True)
        self.act_theme_light.triggered.connect(lambda _=False: self._set_theme("light"))
        group = QActionGroup(self)
        group.setExclusive(True)
        group.addAction(self.act_theme_dark)
        group.addAction(self.act_theme_light)''')

# 启动时应用保存的主题
rep('''        self._apply_shortcuts()''',
'''        self._set_theme(str(self._settings.value("ui/mode", "dark")), save=False)
        self._apply_shortcuts()''')

# 实现切换方法（放在 _reapply_theme 附近）
rep('''    def _reapply_theme(self) -> None:''',
'''    def _set_theme(self, mode: str, save: bool = True) -> None:
        mode = theme.set_mode(mode)
        try:
            app = QApplication.instance()
            if app is not None:
                theme.apply_theme(app)
        except Exception:  # noqa: BLE001
            pass
        self.act_theme_dark.setChecked(mode != "light")
        self.act_theme_light.setChecked(mode == "light")
        if save:
            try:
                self._settings.setValue("ui/mode", mode)
                self._settings.sync()
            except Exception:  # noqa: BLE001
                pass
        # 自绘控件在 paint 时读 theme.*，这里刷新缓存了颜色的控件
        try:
            for child in self.findChildren(object):
                fn = getattr(child, "refresh_theme", None)
                if callable(fn):
                    fn()
        except Exception:  # noqa: BLE001
            pass
        self.update()
        if save:
            self._status("界面主题：%s" % ("浅色" if mode == "light" else "深色"))

    def _reapply_theme(self) -> None:''')
io.open(P, "w", encoding="utf-8").write(s)
print("main theme switching")

# QActionGroup 导入
if "QActionGroup" not in s:
    s2 = io.open(P, encoding="utf-8").read()
    s2 = s2.replace("    QAction,\n", "    QAction,\n    QActionGroup,\n", 1)
    io.open(P, "w", encoding="utf-8").write(s2)
    print("import QActionGroup")

# ---------- freq_display：颜色改为绘制时读取 ----------
P2 = r"E:\逆向rs\IcomRemote\app\ui\widgets\freq_display.py"
s2 = io.open(P2, encoding="utf-8").read()
if "self._dim = QColor(theme.SEG_OFF)" in s2:
    s2 = s2.replace('''        self._dim = QColor(theme.SEG_OFF)''',
'''        self._dim = None      # 绘制时按当前主题取色（支持明暗切换）''', 1)
    s2 = s2.replace("self._dim", "QColor(theme.SEG_OFF)") if False else s2
    # 在 paintEvent 开头设置局部 dim
    if "def paintEvent" in s2 and "dim = QColor(theme.SEG_OFF)" not in s2:
        idx = s2.find("def paintEvent")
        brace = s2.find("):", idx)
        nl = s2.find("\n", brace)
        s2 = s2[:nl+1] + "        dim = QColor(theme.SEG_OFF)\n" + s2[nl+1:]
        s2 = s2.replace("self._dim = None      # 绘制时按当前主题取色（支持明暗切换）\n", "")
    io.open(P2, "w", encoding="utf-8").write(s2)
print("freq display dynamic color")

# ---------- settings：主题下拉 ----------
P3 = r"E:\逆向rs\IcomRemote\app\ui\dialogs\settings.py"
s3 = io.open(P3, encoding="utf-8").read()

def rep3(old, new, count=1):
    global s3
    assert s3.count(old) == count, (s3.count(old), old[:70])
    s3 = s3.replace(old, new)

rep3('''        self.cmb_wf = QComboBox()
        self.cmb_wf.addItem("深色（默认）", True)
        self.cmb_wf.addItem("浅色", False)''',
'''        self.cmb_wf = QComboBox()
        self.cmb_wf.addItem("深色（默认）", True)
        self.cmb_wf.addItem("浅色", False)
        self.cmb_ui_mode = QComboBox()
        self.cmb_ui_mode.addItem("深色（默认）", "dark")
        self.cmb_ui_mode.addItem("浅色", "light")''')

rep3('''        form.addRow("瀑布配色", self.cmb_wf)''',
'''        form.addRow("界面主题", self.cmb_ui_mode)
        form.addRow("瀑布配色", self.cmb_wf)''')

rep3('''        self.cmb_wf.setCurrentIndex(0 if display["waterfall_dark"] else 1)''',
'''        self.cmb_wf.setCurrentIndex(0 if display["waterfall_dark"] else 1)
        idx_ui = self.cmb_ui_mode.findData(str(self._settings.value("ui/mode", "dark")))
        self.cmb_ui_mode.setCurrentIndex(max(0, idx_ui))''')

rep3('''        s.setValue("display/waterfall_dark", "1" if self.cmb_wf.currentData() else "0")''',
'''        s.setValue("display/waterfall_dark", "1" if self.cmb_wf.currentData() else "0")
        s.setValue("ui/mode", str(self.cmb_ui_mode.currentData() or "dark"))''')
io.open(P3, "w", encoding="utf-8").write(s3)
print("settings theme combo")
