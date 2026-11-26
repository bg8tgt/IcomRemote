import io
P = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:60])
    s = s.replace(old, new)

# 1) S 表扫描不再显示 SDR 字样
rep('"S 表扫描 · SDR · 每帧 %.1fs"', '"S 表扫描 · 每帧 %.1fs"')
rep('"S 表扫描 · SDR"', '"S 表扫描"')
rep('{"internal": "", "sweep": "S 表扫描 · SDR", "off": ""}', '{"internal": "", "sweep": "S 表扫描", "off": ""}')

# 2) 切换来源时彻底停掉另一条通道
rep('''        self._scope_active = False
        self.controller.stop_sweep(silent=True)
        self.spectrum.clear()''',
'''        self._scope_active = False
        self._scope_timer.stop()
        self.controller.stop_sweep(silent=True)
        try:
            self.controller.stop_sdr()
        except Exception:  # noqa: BLE001
            pass
        self.spectrum.clear()''')

# 3) SDR 启动失败 → 自动回退到 S 表扫描，避免画面冻住
rep('''        else:
            self._status("SDR 启动失败（检查 rtl_tcp 是否在运行）")''',
'''        else:
            self._status("SDR 启动失败（检查 rtl_tcp 是否在运行），已回退到 S 表扫描")
            try:
                self._spectrum_source = "sweep"
                self.act_src_sdr.setChecked(False)
                self.act_src_sweep.setChecked(True)
                self.spectrum.set_mode_text("S 表扫描")
                self._scope_active = False
                self._start_sweep_once()
            except Exception:  # noqa: BLE001
                pass
        self._sdr_last_frame = time.monotonic()
        self._sdr_watchdog.start(1000)''')

# 4) SDR 无数据看门狗：连续 3 秒无帧则提示并回退
rep('''    def _on_sdr_spectrum(self, values) -> None:
        if self._spectrum_on and self._spectrum_source == "sdr":
            self.spectrum.set_data(values)''',
'''    def _on_sdr_spectrum(self, values) -> None:
        if self._spectrum_on and self._spectrum_source == "sdr":
            self._sdr_last_frame = time.monotonic()
            self.spectrum.set_data(values)

    def _check_sdr_watchdog(self) -> None:
        if self._spectrum_source != "sdr":
            self._sdr_watchdog.stop()
            return
        if time.monotonic() - getattr(self, "_sdr_last_frame", 0.0) > 3.0:
            self._sdr_watchdog.stop()
            self._status("SDR 无数据（检查 rtl_tcp / 天线），已回退到 S 表扫描")
            self._set_spectrum_source("sweep")''')

# 5) 初始化看门狗定时器（放在 __init__ 中创建 timer 的位置附近）
rep('''        self._scope_timer = QTimer(self)''',
'''        self._sdr_watchdog = QTimer(self)
        self._sdr_watchdog.setInterval(1000)
        self._sdr_watchdog.timeout.connect(self._check_sdr_watchdog)
        self._sdr_last_frame = time.monotonic()
        self._scope_timer = QTimer(self)''')
io.open(P, "w", encoding="utf-8").write(s)
print("source switching and watchdog patched")
