# -*- coding: utf-8 -*-
"""设置对话框：音频 / 显示 / 服务器。

服务器页可以把本机电台（串口或模拟电台）通过 Icom LAN 协议发布到局域网，
等价于ICOM 网络电台服务端 的服务器功能。
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from PyQt5.QtCore import QSettings, Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import theme

ORG = "IcomRemote"
APP = "IcomRemote"

SPAN_FALLBACK = [2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000]


def _as_bool(value, default: bool = True) -> bool:
    if value is None:
        return default
    return str(value).lower() in ("1", "true", "yes", "on")


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def get_audio_settings() -> Dict[str, object]:
    """读取音频设置（主窗口启动时使用）。"""
    s = QSettings(ORG, APP)
    return {
        "enabled": _as_bool(s.value("audio/enabled", True), True),
        "output": str(s.value("audio/output", "")),
        "input": str(s.value("audio/input", "")),
        "volume": _as_int(s.value("audio/volume", 80), 80),
        "gain": _as_int(s.value("audio/gain", 100), 100),
        "mic_comp": _as_bool(s.value("audio/mic_comp", False), False),
    }


def get_display_settings() -> Dict[str, object]:
    """读取显示设置（主窗口启动时使用）。"""
    s = QSettings(ORG, APP)
    return {
        "spectrum": _as_bool(s.value("display/spectrum", True), True),
        "span": _as_int(s.value("display/span", 50000), 50000),
        "waterfall_dark": _as_bool(s.value("display/waterfall_dark", True), True),
        "palette": str(s.value("display/palette", "Classic")),
        "auto_range": _as_bool(s.value("display/auto_range", False), False),
        "smooth_alpha": float(s.value("display/smooth_alpha", 0.0) or 0.0),
        "wf_rate": _as_int(s.value("display/wf_rate", 20), 20),
        "amp_scale": float(s.value("display/amp_scale", 1.0) or 1.0),
        "level_db": _as_int(s.value("display/level_db", 0), 0),
        "min_db": _as_int(s.value("display/min_db", -100), -100),
        "max_db": _as_int(s.value("display/max_db", -20), -20),
        "gamma": float(s.value("display/gamma", 1.0) or 1.0),
        "brightness": float(s.value("display/brightness", 1.0) or 1.0),
        "peak": _as_bool(s.value("display/peak", False), False),
        "avg": _as_int(s.value("display/avg", 1), 1),
        "sweep_points": _as_int(s.value("display/sweep_points", 0), 0),   # 0 = 自动按跨度
        "sweep_dwell": _as_int(s.value("display/sweep_dwell", 0), 0),
        "sweep_fast": _as_bool(s.value("display/sweep_fast", True), True),
        "sweep_smooth": _as_bool(s.value("display/sweep_smooth", True), True),
        "sdr_mode": _as_bool(s.value("display/sdr_mode", True), True),
        "scope_fps": _as_int(s.value("display/scope_fps", 15), 15),
        "ref_db": _as_int(s.value("display/ref_db", -20), -20),
    }


def format_span(span: int) -> str:
    if span >= 1_000_000:
        return "%.1f MHz" % (span / 1_000_000.0)
    return "%g kHz" % (span / 1000.0)


def _audio_devices() -> Tuple[List[str], List[str]]:
    """枚举声卡（QtMultimedia 不可用时返回空表）。"""
    try:
        from ...core.audio import input_devices, output_devices

        return list(output_devices()), list(input_devices())
    except Exception:  # noqa: BLE001
        return [], []


class _ValueSlider(QWidget):
    """滑块 + 数值标签。"""

    def __init__(self, value: int, maximum: int = 100, parent=None):
        super().__init__(parent)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, maximum)
        self.slider.setValue(int(value))
        self.label = QLabel(str(int(value)))
        self.label.setFixedWidth(30)
        self.label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.label.setStyleSheet("color: %s;" % theme.ACCENT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.label)
        self.slider.valueChanged.connect(lambda v: self.label.setText(str(v)))

    def value(self) -> int:
        return int(self.slider.value())


class _ServerBackendAdapter:
    """把 SerialLink 包装成 LanServer 需要的后端（补一个 attach 接口）。

    SerialLink 通过回调字典的 on_raw 上报原始串口数据，这里转发给
    LanServer，使客户端的 CI-V 指令能收到电台回应。
    """

    def __init__(self, link):
        self.link = link
        self._listeners: List = []
        old = link.cb.get("on_raw")

        def _on_raw(data):
            if old is not None:
                try:
                    old(data)
                except Exception:  # noqa: BLE001
                    pass
            for cb in list(self._listeners):
                try:
                    cb(data)
                except Exception:  # noqa: BLE001
                    pass

        link.cb["on_raw"] = _on_raw

    def attach(self, callback) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def detach(self, callback) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def send(self, payload: bytes) -> None:
        self.link.send(payload)

    def __getattr__(self, name):
        return getattr(self.link, name)


class SettingsDialog(QDialog):
    """音频 / 显示 / 服务器设置。"""

    applied = pyqtSignal()
    serverStatus = pyqtSignal(str)

    def __init__(self, controller, parent=None, start_tab: int = 0):
        super().__init__(parent)
        self.controller = controller
        self._settings = QSettings(ORG, APP)
        self._server = None
        self._server_adapter = None
        self._server_backend = None

        self.setWindowTitle("设置")
        self.setModal(True)
        self.resize(560, 470)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_audio_tab(), "音频")
        self.tabs.addTab(self._build_display_tab(), "显示")
        self.tabs.addTab(self._build_server_tab(), "服务器")
        self.tabs.setCurrentIndex(max(0, min(2, int(start_tab))))

        btn_apply = QPushButton("应用")
        btn_ok = QPushButton("确定")
        btn_ok.setObjectName("primary")
        btn_cancel = QPushButton("取消")
        btn_apply.clicked.connect(self._on_apply)
        btn_ok.clicked.connect(self._on_ok)
        btn_cancel.clicked.connect(self.reject)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)
        btn_row.addWidget(btn_apply)
        btn_row.addWidget(btn_ok)
        btn_row.addWidget(btn_cancel)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(btn_row)

        self._load()
        self._refresh_span_items()
        self._tick_timer = QTimer(self)
        self._tick_timer.timeout.connect(self._update_server_state)
        self._tick_timer.start(1000)

    # ------------------------------------------------------------ 音频页
    def _build_audio_tab(self) -> QWidget:
        page = QWidget()
        self.chk_audio = QCheckBox("启用音频（接收播放 / 发射采集）")

        outputs, inputs = _audio_devices()
        self.cmb_output = QComboBox()
        self.cmb_output.addItem("系统默认输出设备", "")
        for name in outputs:
            self.cmb_output.addItem(name, name)
        self.cmb_input = QComboBox()
        self.cmb_input.addItem("系统默认输入设备", "")
        for name in inputs:
            self.cmb_input.addItem(name, name)

        self.slider_volume = _ValueSlider(80)
        self.slider_gain = _ValueSlider(100, 300)   # 麦克风增益（%）
        self.chk_comp = QCheckBox("发射侧软压缩（自动限幅，防爆音）")

        box = QGroupBox("音频设备")
        form = QFormLayout(box)
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("接收音量", self.slider_volume)
        form.addRow("麦克风增益", self.slider_gain)
        form.addRow("", self.chk_comp)
        form.addRow("输出设备", self.cmb_output)
        form.addRow("输入设备", self.cmb_input)

        hint = QLabel(
            "音频格式固定为 48 kHz / 16 bit / 单声道 PCM，与ICOM 网络电台协议 的 LAN 音频一致。"
            "若没有声音，请先在系统声音设置中确认默认设备。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: %s; font-size: 8pt;" % theme.TEXT_FAINT)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 14, 12, 12)
        layout.addWidget(self.chk_audio)
        layout.addWidget(box)
        layout.addWidget(hint)
        layout.addStretch(1)
        return page

    # ------------------------------------------------------------ 显示页
    def _build_display_tab(self) -> QWidget:
        page = QWidget()
        self.chk_spectrum = QCheckBox("启动时自动开启频谱")
        self.cmb_span = QComboBox()
        self.cmb_ui_mode = QComboBox()
        self.cmb_ui_mode.addItem("深色（默认）", "dark")
        self.cmb_ui_mode.addItem("浅色", "light")
        self.cmb_wf = QComboBox()
        self.cmb_wf.addItem("深色（默认）", True)
        self.cmb_wf.addItem("浅色", False)

        self.cmb_palette = QComboBox()
        for name in ("Classic", "Classic Green", "Inferno", "Viridis", "GQRX",
                     "Electric", "Greyscale"):
            self.cmb_palette.addItem(name, name)
        self.cmb_avg = QComboBox()
        for n in (1, 2, 4, 8):
            self.cmb_avg.addItem("不平均" if n == 1 else "%d 帧平均" % n, n)
        self.chk_peak = QCheckBox("显示峰值保持线")
        self.chk_auto_range = QCheckBox("自动量程（按当前帧 dB 分布）")
        self.cmb_min_db = QComboBox()
        for db in (-140, -120, -100, -90, -80, -60):
            self.cmb_min_db.addItem("%d dB" % db, db)
        self.cmb_max_db = QComboBox()
        for db in (0, -10, -20, -30, -40):
            self.cmb_max_db.addItem("%d dB" % db, db)
        self.cmb_smooth_alpha = QComboBox()
        for a, label in ((0.0, "关闭"), (0.3, "轻（0.3）"), (0.6, "中（0.6）"), (0.8, "重（0.8）")):
            self.cmb_smooth_alpha.addItem(label, a)
        self.cmb_wf_rate = QComboBox()
        for r in (5, 10, 20, 30):
            self.cmb_wf_rate.addItem("%d 行/秒" % r, r)
        self.cmb_amp = QComboBox()
        for k in (0.5, 0.75, 1.0, 1.5, 2.0, 3.0):
            self.cmb_amp.addItem("幅度 %.2fx" % k, k)
        self.cmb_level = QComboBox()
        for db in (-30, -20, -10, 0, 10, 20, 30):
            self.cmb_level.addItem("电平 %+d dB" % db, db)
        self.cmb_gamma = QComboBox()
        for g in (0.6, 0.8, 1.0, 1.3, 1.6, 2.0):
            self.cmb_gamma.addItem("伽马 %.1f" % g, g)
        self.cmb_bright = QComboBox()
        for v in (0.7, 0.85, 1.0, 1.2, 1.4):
            self.cmb_bright.addItem("亮度 %.2f" % v, v)

        self.cmb_sweep_points = QComboBox()
        self.cmb_sweep_points.addItem("自动（按跨度，推荐）", 0)
        for n in (20, 32, 48, 64):
            self.cmb_sweep_points.addItem("%d 点" % n, n)
        self.cmb_sweep_dwell = QComboBox()
        for ms in (0, 10, 25):
            self.cmb_sweep_dwell.addItem("立即（最快）" if ms == 0 else "%d ms 换频延时" % ms, ms)
        self.chk_sweep_fast = QCheckBox("快速扫描（降低 CI-V 节流、回包即进下一点）")
        self.chk_sweep_fast.setChecked(True)
        self.chk_sdr = QCheckBox("SDR 式波形（整帧刷新 + 帧间插值，波形原地跳动）")
        self.chk_sdr.setChecked(True)
        self.chk_sweep_smooth = QCheckBox("瀑布平滑（两次扫描之间插值，滚动更连续）")
        self.chk_sweep_smooth.setChecked(True)
        self.cmb_ref_db = QComboBox()
        for db in (0, -10, -20, -40, -60):
            self.cmb_ref_db.addItem("%d dBm" % db, db)
        self.cmb_scope_fps = QComboBox()
        for fps in (5, 10, 15, 20, 30):
            self.cmb_scope_fps.addItem("%d fps" % fps, fps)

        box = QGroupBox("频谱与瀑布")
        form = QFormLayout(box)
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("", self.chk_spectrum)
        form.addRow("扫描跨度", self.cmb_span)
        form.addRow("界面主题", self.cmb_ui_mode)
        form.addRow("瀑布配色", self.cmb_wf)
        form.addRow("配色方案（SDR++）", self.cmb_palette)
        form.addRow("", self.chk_auto_range)
        form.addRow("量程下限", self.cmb_min_db)
        form.addRow("量程上限", self.cmb_max_db)
        form.addRow("波形平滑", self.cmb_smooth_alpha)
        form.addRow("瀑布速度", self.cmb_wf_rate)
        form.addRow("波形幅度", self.cmb_amp)
        form.addRow("电平高低", self.cmb_level)
        form.addRow("瀑布伽马", self.cmb_gamma)
        form.addRow("瀑布亮度", self.cmb_bright)
        form.addRow("频谱平均", self.cmb_avg)
        form.addRow("", self.chk_peak)
        form.addRow("扫描点数（无内置频谱时）", self.cmb_sweep_points)
        form.addRow("换频延时", self.cmb_sweep_dwell)
        form.addRow("", self.chk_sweep_fast)
        form.addRow("", self.chk_sdr)
        form.addRow("", self.chk_sweep_smooth)
        form.addRow("内置频谱刷新率", self.cmb_scope_fps)
        form.addRow("频谱参考电平", self.cmb_ref_db)

        hint = QLabel(
            "频谱跨度由当前型号的 [SCOPE] SPAN 定义决定；切换型号后会自动更新可选范围。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: %s; font-size: 8pt;" % theme.TEXT_FAINT)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 14, 12, 12)
        layout.addWidget(box)
        layout.addWidget(hint)
        layout.addStretch(1)
        return page

    # ------------------------------------------------------------ 服务器页
    def _build_server_tab(self) -> QWidget:
        page = QWidget()
        self.spin_server_port = QSpinBox()
        self.spin_server_port.setRange(1024, 65535)
        self.spin_server_port.setValue(50001)
        self.spin_server_port.setToolTip("控制端口；CI-V 与音频分别使用 +1 / +2")
        self.edit_server_user = QLineEdit()
        self.edit_server_user.setPlaceholderText("留空表示不校验用户名")
        self.edit_server_password = QLineEdit()
        self.edit_server_password.setEchoMode(QLineEdit.Password)
        self.edit_server_password.setPlaceholderText("留空表示不校验密码")

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("监听端口", self.spin_server_port)
        form.addRow("用户名", self.edit_server_user)
        form.addRow("密码", self.edit_server_password)

        self.btn_start_server = QPushButton("启动服务器")
        self.btn_start_server.setObjectName("primary")
        self.btn_start_server.clicked.connect(self._start_server)
        self.btn_stop_server = QPushButton("停止服务器")
        self.btn_stop_server.setObjectName("danger")
        self.btn_stop_server.clicked.connect(self.stop_server)
        self.btn_stop_server.setEnabled(False)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addWidget(self.btn_start_server, 1)
        btn_row.addWidget(self.btn_stop_server, 1)

        self.lbl_server_state = QLabel("服务器未启动")
        self.lbl_server_state.setWordWrap(True)
        self.lbl_server_state.setStyleSheet("color: %s;" % theme.TEXT_DIM)
        self.lbl_clients = QLabel("在线客户端：0")
        self.lbl_clients.setStyleSheet("color: %s;" % theme.TEXT_DIM)

        hint = QLabel(
            "启动后，局域网内的客户端（本软件或ICOM 网络电台协议）可用「网络连接」接入本机。"
            "串口直连的电台会被直接转发；未连接电台时使用模拟电台。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: %s; font-size: 8pt;" % theme.TEXT_FAINT)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 14, 12, 12)
        layout.addLayout(form)
        layout.addLayout(btn_row)
        layout.addWidget(self.lbl_server_state)
        layout.addWidget(self.lbl_clients)
        layout.addWidget(hint)
        layout.addStretch(1)
        return page

    # ------------------------------------------------------------ 载入 / 保存
    def _load(self) -> None:
        audio = get_audio_settings()
        display = get_display_settings()
        s = self._settings

        self.chk_audio.setChecked(bool(audio["enabled"]))
        index = self.cmb_output.findData(audio["output"])
        self.cmb_output.setCurrentIndex(max(0, index))
        index = self.cmb_input.findData(audio["input"])
        self.cmb_input.setCurrentIndex(max(0, index))
        self.slider_volume.slider.setValue(int(audio["volume"]))
        self.slider_gain.slider.setValue(int(audio.get("gain", 100)))
        self.chk_comp.setChecked(bool(audio.get("mic_comp", False)))

        self.chk_spectrum.setChecked(bool(display["spectrum"]))
        self.cmb_wf.setCurrentIndex(0 if display["waterfall_dark"] else 1)
        idx_ui = self.cmb_ui_mode.findData(str(self._settings.value("ui/mode", "dark")))
        self.cmb_ui_mode.setCurrentIndex(max(0, idx_ui))
        idx = self.cmb_palette.findData(display.get("palette", "Classic"))
        self.cmb_palette.setCurrentIndex(max(0, idx))
        self.chk_auto_range.setChecked(bool(display.get("auto_range", False)))
        self.cmb_min_db.setCurrentIndex(max(0, self.cmb_min_db.findData(int(display.get("min_db", -100)))))
        self.cmb_max_db.setCurrentIndex(max(0, self.cmb_max_db.findData(int(display.get("max_db", -20)))))
        self.cmb_smooth_alpha.setCurrentIndex(max(0, self.cmb_smooth_alpha.findData(float(display.get("smooth_alpha", 0.0)))))
        self.cmb_wf_rate.setCurrentIndex(max(0, self.cmb_wf_rate.findData(int(display.get("wf_rate", 20)))))
        self.cmb_amp.setCurrentIndex(max(0, self.cmb_amp.findData(float(display.get("amp_scale", 1.0)))))
        self.cmb_level.setCurrentIndex(max(0, self.cmb_level.findData(int(display.get("level_db", 0)))))
        self.cmb_gamma.setCurrentIndex(max(0, self.cmb_gamma.findData(float(display.get("gamma", 1.0)))))
        self.cmb_bright.setCurrentIndex(max(0, self.cmb_bright.findData(float(display.get("brightness", 1.0)))))
        self.chk_peak.setChecked(bool(display.get("peak")))
        idx_sp = self.cmb_sweep_points.findData(int(display.get("sweep_points", 0)))
        self.cmb_sweep_points.setCurrentIndex(max(0, idx_sp))
        idx_dw = self.cmb_sweep_dwell.findData(int(display.get("sweep_dwell", 0)))
        self.cmb_sweep_dwell.setCurrentIndex(max(0, idx_dw))
        self.chk_sweep_fast.setChecked(bool(display.get("sweep_fast", True)))
        self.chk_sweep_smooth.setChecked(bool(display.get("sweep_smooth", True)))
        self.chk_sdr.setChecked(bool(display.get("sdr_mode", True)))
        idx_fps = self.cmb_scope_fps.findData(int(display.get("scope_fps", 15)))
        self.cmb_scope_fps.setCurrentIndex(max(0, idx_fps))
        idx_ref = self.cmb_ref_db.findData(int(display.get("ref_db", -20)))
        self.cmb_ref_db.setCurrentIndex(max(0, idx_ref))
        idx_avg = self.cmb_avg.findData(int(display.get("avg", 1) or 1))
        self.cmb_avg.setCurrentIndex(max(0, idx_avg))
        self._want_span = int(display["span"])

        self.spin_server_port.setValue(_as_int(s.value("server/port", 50001), 50001))
        self.edit_server_user.setText(str(s.value("server/user", "")))
        self.edit_server_password.setText(str(s.value("server/password", "")))

    def _refresh_span_items(self) -> None:
        spans: List[int] = []
        model = getattr(self.controller, "model", None)
        if model is not None and getattr(model, "scope_spans", None):
            spans = [int(v) for v in model.scope_spans]
        if not spans:
            spans = list(SPAN_FALLBACK)
        self.cmb_span.blockSignals(True)
        self.cmb_span.clear()
        for span in spans:
            self.cmb_span.addItem(format_span(span), span)
        index = self.cmb_span.findData(getattr(self, "_want_span", 50000))
        self.cmb_span.setCurrentIndex(index if index >= 0 else min(4, len(spans) - 1))
        self.cmb_span.blockSignals(False)

    def _save(self) -> None:
        s = self._settings
        s.setValue("audio/enabled", "1" if self.chk_audio.isChecked() else "0")
        s.setValue("audio/output", self.cmb_output.currentData() or "")
        s.setValue("audio/input", self.cmb_input.currentData() or "")
        s.setValue("audio/volume", int(self.slider_volume.value()))
        s.setValue("audio/gain", int(self.slider_gain.value()))
        s.setValue("audio/mic_comp", "1" if self.chk_comp.isChecked() else "0")
        s.setValue("display/spectrum", "1" if self.chk_spectrum.isChecked() else "0")
        s.setValue("display/span", int(self.cmb_span.currentData() or 50000))
        s.setValue("display/waterfall_dark", "1" if self.cmb_wf.currentData() else "0")
        s.setValue("ui/mode", str(self.cmb_ui_mode.currentData() or "dark"))
        s.setValue("display/palette", self.cmb_palette.currentData() or "Classic")
        s.setValue("display/auto_range", "1" if self.chk_auto_range.isChecked() else "0")
        s.setValue("display/min_db", int(self.cmb_min_db.currentData() or -100))
        s.setValue("display/max_db", int(self.cmb_max_db.currentData() or -20))
        s.setValue("display/smooth_alpha", float(self.cmb_smooth_alpha.currentData() or 0.0))
        s.setValue("display/wf_rate", int(self.cmb_wf_rate.currentData() or 20))
        s.setValue("display/amp_scale", float(self.cmb_amp.currentData() or 1.0))
        s.setValue("display/level_db", int(self.cmb_level.currentData() or 0))
        s.setValue("display/gamma", float(self.cmb_gamma.currentData() or 1.0))
        s.setValue("display/brightness", float(self.cmb_bright.currentData() or 1.0))
        s.setValue("display/peak", "1" if self.chk_peak.isChecked() else "0")
        s.setValue("display/avg", int(self.cmb_avg.currentData() or 1))
        s.setValue("display/sweep_points", int(self.cmb_sweep_points.currentData() or 0))
        s.setValue("display/sweep_dwell", int(self.cmb_sweep_dwell.currentData() or 0))
        s.setValue("display/sweep_fast", "1" if self.chk_sweep_fast.isChecked() else "0")
        s.setValue("display/sweep_smooth", "1" if self.chk_sweep_smooth.isChecked() else "0")
        s.setValue("display/sdr_mode", "1" if self.chk_sdr.isChecked() else "0")
        s.setValue("display/scope_fps", int(self.cmb_scope_fps.currentData() or 15))
        s.setValue("display/ref_db", int(self.cmb_ref_db.currentData() or -20))
        s.setValue("server/port", int(self.spin_server_port.value()))
        s.setValue("server/user", self.edit_server_user.text().strip())
        s.setValue("server/password", self.edit_server_password.text())
        s.sync()

    # ------------------------------------------------------------ 对外数据
    def audio_settings(self) -> Dict[str, object]:
        return {
            "enabled": self.chk_audio.isChecked(),
            "output": self.cmb_output.currentData() or "",
            "input": self.cmb_input.currentData() or "",
            "volume": int(self.slider_volume.value()),
            "gain": int(self.slider_gain.value()),
            "mic_comp": bool(self.chk_comp.isChecked()),
        }

    def display_settings(self) -> Dict[str, object]:
        return {
            "spectrum": self.chk_spectrum.isChecked(),
            "span": int(self.cmb_span.currentData() or 50000),
            "waterfall_dark": bool(self.cmb_wf.currentData()),
            "palette": self.cmb_palette.currentData() or "青绿",
            "peak": bool(self.chk_peak.isChecked()),
            "avg": int(self.cmb_avg.currentData() or 1),
            "sweep_points": int(self.cmb_sweep_points.currentData() or 0),
            "sweep_dwell": int(self.cmb_sweep_dwell.currentData() or 0),
            "sweep_fast": bool(self.chk_sweep_fast.isChecked()),
            "sweep_smooth": bool(self.chk_sweep_smooth.isChecked()),
            "sdr_mode": bool(self.chk_sdr.isChecked()),
            "scope_fps": int(self.cmb_scope_fps.currentData() or 15),
            "ref_db": int(self.cmb_ref_db.currentData() or -20),
        }

    def refresh_model(self) -> None:
        """型号变化后刷新跨度选项。"""
        self._want_span = int(self.cmb_span.currentData() or 50000)
        self._refresh_span_items()

    def server_running(self) -> bool:
        return self._server is not None

    # ------------------------------------------------------------ 按钮
    def _on_apply(self) -> None:
        self._save()
        self.applied.emit()

    def _on_ok(self) -> None:
        self._on_apply()
        self.accept()

    # ------------------------------------------------------------ 服务器
    def _pick_backend(self):
        """选择服务器背后的电台后端。"""
        radio = self.controller
        backend = getattr(radio, "backend", None)
        if radio.mode_kind == "serial" and backend is not None:
            if self._server_adapter is None or self._server_adapter.link is not backend:
                self._server_adapter = _ServerBackendAdapter(backend)
            return self._server_adapter

        from ...core.simulator import SimRadio

        model = getattr(radio, "model", None)
        addr = getattr(model, "civ_addr", 0x94)
        name = getattr(model, "name", "IC-7300")
        self._server_backend = SimRadio(addr=addr, model_code=addr, name=name)
        return self._server_backend

    def _start_server(self) -> None:
        if self._server is not None:
            return
        if getattr(self.controller, "server", None) is not None:
            QMessageBox.information(
                self,
                "无法启动",
                "演示模式正在使用内置服务器（UDP 55001），请先断开演示连接再启动服务器。",
            )
            return
        from ...core.lan_server import LanServer

        backend = self._pick_backend()
        radio = self.controller
        model = getattr(radio, "model", None)
        name = getattr(model, "name", "IcomRemote")
        try:
            self._server = LanServer(
                backend,
                port=int(self.spin_server_port.value()),
                user=self.edit_server_user.text().strip(),
                password=self.edit_server_password.text(),
                radio_name=name,
                on_event=self._on_server_event,
            )
            self._server.start()
        except Exception as exc:  # noqa: BLE001
            self._server = None
            QMessageBox.critical(self, "启动失败", "服务器启动失败：%s" % exc)
            return
        self.lbl_server_state.setText("服务器启动中…")
        self._update_server_state()

    def stop_server(self) -> None:
        if self._server is None:
            return
        try:
            self._server.stop()
        except Exception:  # noqa: BLE001
            pass
        self._server = None
        self.lbl_server_state.setText("服务器已停止")
        self.lbl_clients.setText("在线客户端：0")
        self._update_server_state()

    def _on_server_event(self, message: str) -> None:
        self.lbl_server_state.setText(str(message))
        self.serverStatus.emit(str(message))

    def _update_server_state(self) -> None:
        demo_occupied = getattr(self.controller, "server", None) is not None
        running = self._server is not None
        self.btn_start_server.setEnabled(not running and not demo_occupied)
        self.btn_stop_server.setEnabled(running)
        if running:
            try:
                self.lbl_clients.setText("在线客户端：%d" % int(self._server.client_count()))
            except Exception:  # noqa: BLE001
                pass
        elif demo_occupied:
            self.lbl_server_state.setText("演示模式内置服务器运行中（UDP 55001）")