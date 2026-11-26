import io
# ---------- 1) spectrum：预览帧不进瀑布 ----------
P = r"E:\逆向rs\IcomRemote\app\ui\widgets\spectrum.py"
s = io.open(P, encoding="utf-8").read()
old = '''    def set_data(self, values) -> None:
        """接收一帧频谱幅度（0..160），可选平均与峰值保持。"""'''
new = '''    def set_preview(self, values) -> None:
        """扫描过程中的半帧：只更新曲线，不进瀑布（避免出现阶梯状条纹）。"""
        if not self._enabled or not values:
            return
        self._data = self._normalize([int(v) for v in values])
        self.update()

    def set_data(self, values) -> None:
        """接收一帧频谱幅度（0..160），可选平均与峰值保持。"""'''
assert s.count(old) == 1
s = s.replace(old, new, 1)
io.open(P, "w", encoding="utf-8").write(s)
print("spectrum preview api")

# ---------- 2) sweep：分离半帧回调 ----------
P2 = r"E:\逆向rs\IcomRemote\app\core\sweep.py"
s2 = io.open(P2, encoding="utf-8").read()
old2 = '''                 on_frame: Optional[Callable[[List[int]], None]] = None,'''
new2 = '''                 on_frame: Optional[Callable[[List[int]], None]] = None,
                 on_partial: Optional[Callable[[List[int]], None]] = None,'''
assert s2.count(old2) == 1
s2 = s2.replace(old2, new2, 1)
old3 = '''        self.on_frame = on_frame or (lambda _v: None)'''
new3 = '''        self.on_frame = on_frame or (lambda _v: None)
        self.on_partial = on_partial or self.on_frame'''
assert s2.count(old3) == 1
s2 = s2.replace(old3, new3, 1)
old4 = '''                if i % max(1, n // 8) == 0:
                    self.on_frame(self._pad(values, n))
                    self.on_progress(int(100 * (i + 1) / n))'''
new4 = '''                if i % max(1, n // 8) == 0:
                    self.on_partial(self._pad(values, n))
                    self.on_progress(int(100 * (i + 1) / n))'''
assert s2.count(old4) == 1
s2 = s2.replace(old4, new4, 1)
io.open(P2, "w", encoding="utf-8").write(s2)
print("sweep partial callback")

# ---------- 3) radio：半帧信号 + 扫描期间忽略频率回读 ----------
P3 = r"E:\逆向rs\IcomRemote\app\core\radio.py"
s3 = io.open(P3, encoding="utf-8").read()

def rep(old, new, count=1):
    global s3
    assert s3.count(old) == count, (s3.count(old), old[:60])
    s3 = s3.replace(old, new)

rep("    sweepProgress = pyqtSignal(int)            # 扫描进度 0..100",
    "    sweepProgress = pyqtSignal(int)            # 扫描进度 0..100\n"
    "    spectrumPartial = pyqtSignal(list)         # 扫描中的半帧（只更新曲线）")

rep('''            on_frame=lambda v: self.spectrumReceived.emit(list(v)),''',
'''            on_frame=lambda v: self.spectrumReceived.emit(list(v)),
            on_partial=lambda v: self.spectrumPartial.emit(list(v)),''')

rep('''    def _on_frequency(self, hz: int):
        self.last_freq = int(hz)
        self.frequencyChanged.emit(int(hz))''',
'''    def _on_frequency(self, hz: int):
        # 扫描过程中电台频率在不断移动，回读值不能当成用户频率
        if self.sweeping():
            return
        self.last_freq = int(hz)
        self.frequencyChanged.emit(int(hz))''')

rep('''    def set_frequency(self, hz: int):
        hz = max(10_000, min(1_300_000_000, int(hz)))''',
'''    def set_frequency(self, hz: int):
        if self.sweeping():
            self.stop_sweep()
        hz = max(10_000, min(1_300_000_000, int(hz)))''')

io.open(P3, "w", encoding="utf-8").write(s3)
print("radio partial + drift fix")

# ---------- 4) main_window：连接半帧信号 ----------
P4 = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s4 = io.open(P4, encoding="utf-8").read()
old5 = "        c.spectrumReceived.connect(self._on_spectrum)"
new5 = "        c.spectrumReceived.connect(self._on_spectrum)\n        c.spectrumPartial.connect(self.spectrum.set_preview)"
assert s4.count(old5) == 1
s4 = s4.replace(old5, new5, 1)
io.open(P4, "w", encoding="utf-8").write(s4)
print("main window partial wiring")
