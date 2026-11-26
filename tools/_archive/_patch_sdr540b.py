import io
# ---------- 控制器：透传新参数 ----------
P = r"E:\逆向rs\IcomRemote\app\core\radio.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:70])
    s = s.replace(old, new)

rep('''    def start_sdr(self, host: str = "127.0.0.1", port: int = 1234,
                  sample_rate: int = 2_400_000, center_freq: int = 100_000_000,
                  gain: float = 20.0) -> bool:
        self.stop_sdr()
        try:
            dev = sdr_mod.RtlTcpDevice(host, int(port), int(sample_rate), int(center_freq))
            dev.set_gain(float(gain))
            dev.start()''',
'''    def start_sdr(self, host: str = "127.0.0.1", port: int = 1234,
                  sample_rate: int = 2_400_000, center_freq: int = 100_000_000,
                  gain: float = 20.0, rf_offset_hz: int = 0,
                  direct_sampling: int = 0, ppm: int = 0) -> bool:
        self.stop_sdr()
        try:
            dev = sdr_mod.RtlTcpDevice(host, int(port), int(sample_rate), int(center_freq),
                                       rf_offset_hz=int(rf_offset_hz),
                                       direct_sampling=int(direct_sampling),
                                       ppm=int(ppm))
            dev.set_gain(float(gain))
            dev.start()''')
io.open(P, "w", encoding="utf-8").write(s)
print("controller sdr params")

# ---------- 对话框：偏置/直接采样/ppm ----------
P2 = r"E:\逆向rs\IcomRemote\app\ui\dialogs\sdr.py"
s2 = io.open(P2, encoding="utf-8").read()

def rep2(old, new, count=1):
    global s2
    assert s2.count(old) == count, (s2.count(old), old[:70])
    s2 = s2.replace(old, new)

rep2('''        self.spin_gain.setSuffix(" dB")''',
'''        self.spin_gain.setSuffix(" dB")
        self.spin_offset = QDoubleSpinBox()
        self.spin_offset.setRange(0.0, 500.0)
        self.spin_offset.setDecimals(3)
        self.spin_offset.setSuffix(" MHz")
        self.spin_offset.setToolTip("上变频器本振频率；0 = 直连。例：125 MHz 上变频器在 540 kHz 时实际调到 125.54 MHz")
        self.spin_offset.setValue(float(settings.value("sdr/offset_mhz", 0.0) or 0.0))
        self.cmb_direct = QComboBox()
        self.cmb_direct.addItem("关闭（≥24 MHz）", 0)
        self.cmb_direct.addItem("直接采样 I", 1)
        self.cmb_direct.addItem("直接采样 Q（HF/MW 推荐）", 2)
        idx_d = self.cmb_direct.findData(int(settings.value("sdr/direct", 0) or 0))
        self.cmb_direct.setCurrentIndex(max(0, idx_d))
        self.spin_ppm = QSpinBox()
        self.spin_ppm.setRange(-100, 100)
        self.spin_ppm.setSuffix(" ppm")
        self.spin_ppm.setValue(int(settings.value("sdr/ppm", 0) or 0))''')

rep2('''        form.addRow("增益", self.spin_gain)''',
'''        form.addRow("增益", self.spin_gain)
        form.addRow("上变频器偏移", self.spin_offset)
        form.addRow("低频接收", self.cmb_direct)
        form.addRow("频率校正", self.spin_ppm)''')

rep2('''            int(round(self.spin_center.value() * 1e6)),
            float(self.spin_gain.value()))''',
'''            int(round(self.spin_center.value() * 1e6)),
            float(self.spin_gain.value()),
            int(round(self.spin_offset.value() * 1e6)),
            int(self.cmb_direct.currentData() or 0),
            int(self.spin_ppm.value()))''')

rep2('''        s.setValue("sdr/gain", float(self.spin_gain.value()))''',
'''        s.setValue("sdr/gain", float(self.spin_gain.value()))
        s.setValue("sdr/offset_mhz", float(self.spin_offset.value()))
        s.setValue("sdr/direct", int(self.cmb_direct.currentData() or 0))
        s.setValue("sdr/ppm", int(self.spin_ppm.value()))''')

# 低频提示
rep2('''        tip = QLabel(
            "用法：先运行 rtl_tcp.exe（RTL-SDR 驱动包内），默认监听 127.0.0.1:1234，"''',
'''        tip = QLabel(
            "低频（<24 MHz，如 540 kHz 中波）：需选“直接采样 Q”，或填入上变频器偏移（如 125 MHz）。\\n"
            "用法：先运行 rtl_tcp.exe（RTL-SDR 驱动包内），默认监听 127.0.0.1:1234，"''')
io.open(P2, "w", encoding="utf-8").write(s2)
print("dialog low-freq options")

# ---------- main_window：传 SDR 参数 + 中心/标签 ----------
P3 = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s3 = io.open(P3, encoding="utf-8").read()

def rep3(old, new, count=1):
    global s3
    assert s3.count(old) == count, (s3.count(old), old[:70])
    s3 = s3.replace(old, new)

rep3('''        gain = float(cfg.value("sdr/gain", 20.0) or 20.0)
        center = int(cfg.value("sdr/center", int(self.controller.last_freq or 100_000_000)))
        ok = self.controller.start_sdr(host, port, rate, center, gain)''',
'''        gain = float(cfg.value("sdr/gain", 20.0) or 20.0)
        offset = int(round(float(cfg.value("sdr/offset_mhz", 0.0) or 0.0) * 1e6))
        direct = int(cfg.value("sdr/direct", 0) or 0)
        ppm = int(cfg.value("sdr/ppm", 0) or 0)
        center = int(cfg.value("sdr/center", int(self.controller.last_freq or 100_000_000)))
        ok = self.controller.start_sdr(host, port, rate, center, gain,
                                       rf_offset_hz=offset, direct_sampling=direct, ppm=ppm)''')

rep3('''            self.spectrum.set_mode_text("SDR 实时")''',
'''            mode_txt = "SDR 实时"
            if offset:
                mode_txt += " · 上变频 +%.3f MHz" % (offset / 1e6)
            if direct:
                mode_txt += " · 直接采样%s" % ("Q" if direct == 2 else "I")
            self.spectrum.set_mode_text(mode_txt)''')
io.open(P3, "w", encoding="utf-8").write(s3)
print("main sdr params")
