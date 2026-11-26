import io
# ---------- 1) control_bar：功能键移出（保留 NB/NR/NOTCH） ----------
P = r"E:\逆向rs\IcomRemote\app\ui\widgets\control_bar.py"
s = io.open(P, encoding="utf-8").read()
old = '''        layout.addLayout(option_grid)
        layout.addLayout(toggle_row)
        layout.addLayout(extra_grid)'''
new = '''        layout.addLayout(option_grid)
        layout.addLayout(toggle_row)
        # COMP/MONI/VOX/APF/BK-IN/TUNE 已移到左栏「功能键」面板（与原版布局一致）'''
assert s.count(old) == 1
s = s.replace(old, new, 1)
io.open(P, "w", encoding="utf-8").write(s)
print("control bar trimmed")

# ---------- 2) main_window：布局改成 左(频率+模式+功能键) / 中(频谱) / 右(表头+控制+PTT) / 底(记忆频道) ----------
P2 = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s2 = io.open(P2, encoding="utf-8").read()

def rep(old, new, count=1):
    global s2
    assert s2.count(old) == count, (s2.count(old), old[:60])
    s2 = s2.replace(old, new)

rep("from .widgets.meter import MultiMeter",
    "from .widgets.meter import MultiMeter\nfrom .widgets.function_panel import FunctionPanel")

# 左栏：记忆频道盒子移走，加功能键盒子
rep('''        mem_box = QGroupBox("记忆频道")
        mem_layout = QVBoxLayout(mem_box)
        mem_layout.setContentsMargins(8, 10, 8, 8)
        self.memory_list = MemoryList()
        mem_layout.addWidget(self.memory_list)

        mem_box.setMinimumHeight(160)
        left_layout.addWidget(freq_box)
        left_layout.addWidget(mode_box)
        left_layout.addWidget(mem_box, 1)''',
'''        mem_box = QGroupBox("记忆频道")
        mem_layout = QHBoxLayout(mem_box)
        mem_layout.setContentsMargins(8, 8, 8, 8)
        self.memory_list = MemoryList()
        mem_layout.addWidget(self.memory_list)
        mem_box.setMinimumHeight(132)
        mem_box.setMaximumHeight(168)

        func_box = QGroupBox("功能键")
        func_layout = QVBoxLayout(func_box)
        func_layout.setContentsMargins(8, 10, 8, 8)
        self.function_panel = FunctionPanel()
        func_layout.addWidget(self.function_panel)

        left_layout.addWidget(freq_box)
        left_layout.addWidget(mode_box)
        left_layout.addWidget(func_box)
        left_layout.addStretch(1)''')

# 根布局：上三栏 + 底部记忆频道
rep('''        root.addWidget(left)
        root.addWidget(mid_box, 1)
        root.addWidget(right)''',
'''        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(left)
        top.addWidget(mid_box, 1)
        top.addWidget(right)

        root.addLayout(top, 1)''')

# root 变垂直：新建外层垂直布局
rep('''        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)''',
'''        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(8)
        root = QHBoxLayout()
        root.setSpacing(8)''')

rep('''        root.addLayout(top, 1)''',
'''        root.addLayout(top, 1)
        outer.addLayout(root, 1)
        outer.addWidget(mem_box)''')

# 信号：改用功能键面板
rep('''        cb.compToggled.connect(self.controller.set_compressor)
        cb.monitorToggled.connect(self.controller.set_monitor)
        cb.voxToggled.connect(self.controller.set_vox)
        cb.apfToggled.connect(self.controller.set_apf)
        cb.breakInToggled.connect(self.controller.set_break_in)
        cb.tunerClicked.connect(self.controller.set_tuner)''',
'''        fp = self.function_panel
        fp.compToggled.connect(self.controller.set_compressor)
        fp.monitorToggled.connect(self.controller.set_monitor)
        fp.voxToggled.connect(self.controller.set_vox)
        fp.apfToggled.connect(self.controller.set_apf)
        fp.breakInToggled.connect(self.controller.set_break_in)
        fp.tunerClicked.connect(self.controller.set_tuner)''')

# 型号切换时同步功能键能力
rep('''        self.control_bar.set_model(spec)
        self.band_panel.set_model(spec)''',
'''        self.control_bar.set_model(spec)
        self.band_panel.set_model(spec)
        try:
            self.function_panel.set_capabilities(spec)
        except Exception:  # noqa: BLE001
            pass''')

io.open(P2, "w", encoding="utf-8").write(s2)
print("layout reworked")
