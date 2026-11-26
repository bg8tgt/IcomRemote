import io
P2 = r"E:\逆向rs\IcomRemote\app\ui\widgets\spectrum.py"
s2 = io.open(P2, encoding="utf-8").read()

def rep2(old, new, count=1):
    global s2
    assert s2.count(old) == count, (s2.count(old), old[:70])
    s2 = s2.replace(old, new)

if "_audio_band" not in s2:
    rep2('''        self._ref_db = -20''', '''        self._ref_db = -20''') if False else None
    rep2('''        self._mode_text = ""''', '''        self._mode_text = ""
        self._audio_band = False''')
    rep2('''    def set_ref_level(self, db: int) -> None:''',
'''    def set_audio_band(self, on: bool) -> None:
        self._audio_band = bool(on)
        self.update()

    def set_ref_level(self, db: int) -> None:''')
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
    rep2('''        text = "中心 %s MHz  跨度 %s" % (self._format_mhz(self._center),
                                         self._format_span(self._span))''',
'''        if self._audio_band:
            text = "音频频谱 0~24 kHz（128 条 · 实时）"
        else:
            text = "中心 %s MHz  跨度 %s" % (self._format_mhz(self._center),
                                             self._format_span(self._span))''')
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
print("spectrum audio band ok")

# ---------- main_window：音频频谱作为无内置频谱机型的默认来源 ----------
P3 = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s3 = io.open(P3, encoding="utf-8").read()

def rep3(old, new, count=1):
    global s3
    assert s3.count(old) == count, (s3.count(old), old[:70])
    s3 = s3.replace(old, new)

if "_spectrum_source" not in s3:
    rep3('''        self._scope_active = False''',
'''        self._scope_active = False
        self._spectrum_source = "auto"      # auto / audio / sweep''')

    rep3('''        c.spectrumPartial.connect(self.spectrum.set_preview)''',
'''        c.spectrumPartial.connect(self.spectrum.set_preview)
        c.audioSpectrumReceived.connect(self._on_audio_spectrum)''')

    rep3('''    def _apply_spectrum_state(self) -> None:''',
'''    def _on_audio_spectrum(self, values) -> None:
        if self._spectrum_on and self._use_audio_spectrum():
            self.spectrum.set_data(values)

    def _use_audio_spectrum(self) -> bool:
        if self.controller.supports_scope():
            return False
        if self._spectrum_source == "sweep":
            return False
        return True

    def _apply_spectrum_state(self) -> None:''')

    # 无内置频谱：默认音频频谱，不再自动开 S 表扫描
    rep3('''            else:
                # 该型号没有内置频谱（如 IC-7100）：用 S 表逐点扫描生成
                self.spectrum.set_mode_text("S 表扫描 · SDR")
                self.spectrum.set_sweep_mode(True)
                if not self._scope_active:
                    self._scope_active = True
                    self._scope_timer.stop()
                    self._start_sweep_once()''',
'''            elif self._use_audio_spectrum():
                # 无内置频谱：默认用音频 FFT（实时、不动电台频率），扫描需手动切换
                self.spectrum.set_audio_band(True)
                self.spectrum.set_mode_text("音频频谱")
                self.spectrum.set_sweep_mode(False)
                self._scope_active = False
                self._scope_timer.stop()
                self.controller.stop_sweep(silent=True)
            else:
                self.spectrum.set_audio_band(False)
                self.spectrum.set_mode_text("S 表扫描 · SDR")
                self.spectrum.set_sweep_mode(True)
                if not self._scope_active:
                    self._scope_active = True
                    self._scope_timer.stop()
                    self._start_sweep_once()''')

    # 关闭时恢复
    rep3('''            self.spectrum.set_spectrum_enabled(False)
            self.spectrum.set_mode_text("")
            self.spectrum.set_sweep_mode(False)''',
'''            self.spectrum.set_spectrum_enabled(False)
            self.spectrum.set_mode_text("")
            self.spectrum.set_sweep_mode(False)
            self.spectrum.set_audio_band(False)''')
io.open(P3, "w", encoding="utf-8").write(s3)
print("main audio default ok")
