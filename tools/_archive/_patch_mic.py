import io

# ---------- 1) audio.py：软压缩限幅 ----------
P = r"E:\逆向rs\IcomRemote\app\core\audio.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:70])
    s = s.replace(old, new)

rep('''        self._tx_gain = 1.0''',
'''        self._tx_gain = 1.0
        self._tx_comp = False''')

rep('''                if self._tx_gain != 1.0:
                    pcm = _apply_gain(pcm, self._tx_gain)''',
'''                if self._tx_gain != 1.0:
                    pcm = _apply_gain(pcm, self._tx_gain)
                if self._tx_comp:
                    pcm = _soft_limit(pcm)''')

rep('''def _apply_gain(pcm: bytes, gain: float) -> bytes:''',
'''def _soft_limit(pcm: bytes, threshold: int = 22000, ratio: float = 4.0) -> bytes:
    """发射侧软限幅（自研）：超过阈值的部分按 1/ratio 压缩，避免削顶爆音。"""
    import array
    try:
        buf = array.array("h")
        buf.frombytes(pcm[:len(pcm) // 2 * 2])
    except Exception:  # noqa: BLE001
        return pcm
    out = array.array("h", [0]) * len(buf)
    for i, v in enumerate(buf):
        if v > threshold:
            out[i] = int(threshold + (v - threshold) / ratio)
        elif v < -threshold:
            out[i] = int(-threshold + (v + threshold) / ratio)
        else:
            out[i] = v
    return out.tobytes()


def _apply_gain(pcm: bytes, gain: float) -> bytes:''')

# 新增接口
anchor = '''    def stop_tx(self):'''
body = '''    def set_tx_compressor(self, on: bool) -> None:
        """发射侧软压缩开关（软件实现，不依赖电台 MIC SET 命令）。"""
        self._tx_comp = bool(on)

'''
assert s.count(anchor) == 1
s = s.replace(anchor, body + anchor, 1)
io.open(P, "w", encoding="utf-8").write(s)
print("audio compressor")

# ---------- 2) settings：麦克风增益 / 压缩 ----------
P2 = r"E:\逆向rs\IcomRemote\app\ui\dialogs\settings.py"
s2 = io.open(P2, encoding="utf-8").read()

def rep2(old, new, count=1):
    global s2
    assert s2.count(old) == count, (s2.count(old), old[:70])
    s2 = s2.replace(old, new)

rep2('''        self.slider_gain = _ValueSlider(60)''',
'''        self.slider_gain = _ValueSlider(60)
        self.slider_mic = _ValueSlider(100, 0, 300)
        self.chk_comp = QCheckBox("发射侧软压缩（自动限幅，防爆音）")''')

# 找到 gain 行后添加
import re
m = re.search(r'form\.addRow\("([^"]*)"?,\s*self\.slider_gain\)', s2)
if m:
    s2 = s2.replace(m.group(0), m.group(0) + '''
        form.addRow("麦克风增益", self.slider_mic)
        form.addRow("", self.chk_comp)''', 1)
else:
    # 退化：在第一个 slider_gain 出现处后插
    idx = s2.find("self.slider_gain)")
    s2 = s2[:idx+len("self.slider_gain)")] + '''
        form.addRow("麦克风增益", self.slider_mic)
        form.addRow("", self.chk_comp)''' + s2[idx+len("self.slider_gain)"):]

rep2('''        "gain": _as_int(s.value("audio/gain", 60), 60),''',
'''        "gain": _as_int(s.value("audio/gain", 60), 60),
        "mic_gain": _as_int(s.value("audio/mic_gain", 100), 100),
        "mic_comp": _as_bool(s.value("audio/mic_comp", False), False),''')

rep2('''        self.slider_gain.setValue(int(audio.get("gain", 60)))''',
'''        self.slider_gain.setValue(int(audio.get("gain", 60)))
        self.slider_mic.setValue(int(audio.get("mic_gain", 100)))
        self.chk_comp.setChecked(bool(audio.get("mic_comp", False)))''')

rep2('''        s.setValue("audio/gain", int(self.slider_gain.value()))''',
'''        s.setValue("audio/gain", int(self.slider_gain.value()))
        s.setValue("audio/mic_gain", int(self.slider_mic.value()))
        s.setValue("audio/mic_comp", "1" if self.chk_comp.isChecked() else "0")''')

rep2('''            "gain": int(self.slider_gain.value()),''',
'''            "gain": int(self.slider_gain.value()),
            "mic_gain": int(self.slider_mic.value()),
            "mic_comp": bool(self.chk_comp.isChecked()),''')
io.open(P2, "w", encoding="utf-8").write(s2)
print("settings mic")

# ---------- 3) main_window：应用麦克风增益/压缩 ----------
P3 = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s3 = io.open(P3, encoding="utf-8").read()

def rep3(old, new, count=1):
    global s3
    assert s3.count(old) == count, (s3.count(old), old[:70])
    s3 = s3.replace(old, new)

rep3('''            ok = self._audio.start_tx(
                str(conf.get("input", "")),
                callback=self.controller.send_mic_pcm,
            )''',
'''            ok = self._audio.start_tx(
                str(conf.get("input", "")),
                callback=self.controller.send_mic_pcm,
                gain=max(0.0, min(3.0, int(conf.get("mic_gain", 100)) / 100.0)),
            )''')

rep3('''        if self._audio is not None:
            try:
                self._audio.set_volume(int(conf.get("volume", 80)) / 100.0)''',
'''        if self._audio is not None:
            try:
                self._audio.set_tx_compressor(bool(conf.get("mic_comp", False)))
            except Exception:  # noqa: BLE001
                pass
            try:
                self._audio.set_volume(int(conf.get("volume", 80)) / 100.0)''')
io.open(P3, "w", encoding="utf-8").write(s3)
print("main mic")
