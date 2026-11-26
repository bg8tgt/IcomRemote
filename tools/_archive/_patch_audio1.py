import io
# ---------- 1) radio：音频频谱 ----------
P = r"E:\逆向rs\IcomRemote\app\core\radio.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:70])
    s = s.replace(old, new)

rep("from PyQt5.QtCore import QObject, pyqtSignal",
    "from PyQt5.QtCore import QObject, QTimer, pyqtSignal")
rep("from .scanner import FrequencyScanner",
    "from .scanner import FrequencyScanner\nfrom .audio_fft import AudioSpectrum")

rep('''    audioReceived = pyqtSignal(bytes)''',
'''    audioReceived = pyqtSignal(bytes)
    audioSpectrumReceived = pyqtSignal(list)   # 音频频谱 128 条（0..160）''')

rep('''        self._scanner = None''',
'''        self._scanner = None
        self._audio_fft = AudioSpectrum()
        self._audio_spec_timer = QTimer(self)
        self._audio_spec_timer.setInterval(60)
        self._audio_spec_timer.timeout.connect(self._emit_audio_spectrum)''')

rep('''    def _on_audio(self, pcm: bytes):
        self.audioReceived.emit(bytes(pcm))''',
'''    def _on_audio(self, pcm: bytes):
        self.audioReceived.emit(bytes(pcm))
        try:
            self._audio_fft.feed(bytes(pcm))
            if not self._audio_spec_timer.isActive():
                self._audio_spec_timer.start()
        except Exception:  # noqa: BLE001
            pass

    def _emit_audio_spectrum(self) -> None:
        try:
            self.audioSpectrumReceived.emit(self._audio_fft.spectrum())
        except Exception:  # noqa: BLE001
            self._audio_spec_timer.stop()

    def audio_spectrum_active(self) -> bool:
        return self._audio_spec_timer.isActive()''')

rep('''    def close(self):
        self.stop_scan(silent=True)''',
'''    def close(self):
        try:
            self._audio_spec_timer.stop()
        except Exception:  # noqa: BLE001
            pass
        self.stop_scan(silent=True)''')
io.open(P, "w", encoding="utf-8").write(s)
print("radio audio fft")

# ---------- 2) spectrum：音频带宽显示 ----------
P2 = r"E:\逆向rs\IcomRemote\app\ui\widgets\spectrum.py"
s2 = io.open(P2, encoding="utf-8").read()

def rep2(old, new, count=1):
    global s2
    assert s2.count(old) == count, (s2.count(old), old[:70])
    s2 = s2.replace(old, new)

rep2('''        self._ref_db = 0''',
'''        self._ref_db = 0
        self._audio_band = False''')

rep2('''    def set_ref_level(self, db: int) -> None:''',
'''    def set_audio_band(self, on: bool) -> None:
        """音频频谱模式：横轴改为 ±24 kHz（音频），不跟随电台中心频率。"""
        self._audio_band = bool(on)
        self.update()

    def set_ref_level(self, db: int) -> None:''')

# 网格：音频模式用 kHz 标注
rep2('''        div = _nice_div(self._span)
        start = self._center - self._span // 2''',
'''        if self._audio_band:
            for k in range(0, 5):
                frac = k / 4.0
                px = spec.left() + frac * spec.width()
                p.setPen(QPen(QColor(theme.GRID), 1, Qt.DotLine))
                p.drawLine(QPointF(px, spec.top()), QPointF(px, wf.bottom()))
                khz = (frac - 0.5) * 48.0
                p.setPen(QColor(theme.TEXT_FAINT))
                p.drawText(QRectF(px - 34, wf.bottom() + 2, 68, 14), Qt.AlignCenter,
                           "%+.1f kHz" % khz)
            return
        div = _nice_div(self._span)
        start = self._center - self._span // 2''')

# 头部文字
rep2('''        text = "中心 %s MHz  跨度 %s" % (self._format_mhz(self._center),
                                         self._format_span(self._span))''',
'''        if self._audio_band:
            text = "音频频谱  0~24 kHz（128 条 / 15~20 fps）"
        else:
            text = "中心 %s MHz  跨度 %s" % (self._format_mhz(self._center),
                                             self._format_span(self._span))''')

# 峰值标注：音频模式用 kHz
rep2('''                p.drawText(QPointF(min(rect.right() - 120, px + 4), rect.top() + 12),
                           "%.4f MHz" % ((self._center - self._span // 2 +
                                          idx / (n - 1.0) * self._span) / 1e6))''',
'''                if self._audio_band:
                    peak_text = "%.1f kHz" % (idx / (n - 1.0) * 24.0)
                else:
                    peak_text = "%.4f MHz" % ((self._center - self._span // 2 +
                                               idx / (n - 1.0) * self._span) / 1e6)
                p.drawText(QPointF(min(rect.right() - 120, px + 4), rect.top() + 12), peak_text)''')
io.open(P2, "w", encoding="utf-8").write(s2)
print("spectrum audio band")
