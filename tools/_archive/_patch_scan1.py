import io
# ---------- radio.py：扫描接口 ----------
P = r"E:\逆向rs\IcomRemote\app\core\radio.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:60])
    s = s.replace(old, new)

rep("from .sweep import SweepScanner",
    "from .sweep import SweepScanner\nfrom .scanner import FrequencyScanner")

rep('''    spectrumModeChanged = pyqtSignal(str)      # internal / sweep / off''',
'''    spectrumModeChanged = pyqtSignal(str)      # internal / sweep / off
    scanStateChanged = pyqtSignal(bool)        # 频率扫描开始/结束
    scanFound = pyqtSignal(int, int)           # (频率, S 表原始值)
    scanMoved = pyqtSignal(int)                # 扫描到某个频点''')

rep('''        self._sweep = None''',
'''        self._sweep = None
        self._scanner = None''')

rep('''    def sweeping(self) -> bool:
        return self._sweep is not None''',
'''    def sweeping(self) -> bool:
        return self._sweep is not None

    # ---- 频率扫描（SDR# FrequencyScanner 用法） ----
    def start_scan(self, start_hz: int, end_hz: int, step_hz: int = 1000,
                   threshold_pct: int = 40, dwell_ms: int = 60) -> bool:
        if self.backend is None or not self.connected:
            self.statusChanged.emit("未连接电台，无法扫描")
            return False
        self.stop_scan(silent=True)
        self.stop_sweep(silent=True)
        scanner = FrequencyScanner(
            self.backend, start_hz, end_hz, step_hz,
            threshold_pct=threshold_pct, dwell_ms=dwell_ms,
            on_move=lambda hz: self.scanMoved.emit(int(hz)),
            on_found=lambda hz, raw: self.scanFound.emit(int(hz), int(raw)),
            on_state=lambda on: self.scanStateChanged.emit(bool(on)),
        )
        self._scanner = scanner
        scanner.start()
        return True

    def stop_scan(self, silent: bool = False):
        if self._scanner is not None:
            try:
                self._scanner.stop()
            except Exception:  # noqa: BLE001
                pass
            self._scanner = None
            if not silent:
                self.scanStateChanged.emit(False)

    def resume_scan(self):
        if self._scanner is not None:
            self._scanner.resume()

    def scanning(self) -> bool:
        return self._scanner is not None''')

rep('''    def close(self):
        self.stop_sweep(silent=True)''',
'''    def close(self):
        self.stop_scan(silent=True)
        self.stop_sweep(silent=True)''')
io.open(P, "w", encoding="utf-8").write(s)
print("radio scan api")
