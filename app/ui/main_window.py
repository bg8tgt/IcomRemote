# -*- coding: utf-8 -*-
"""主窗口：菜单 / 工具栏 / 三栏布局 / 状态栏 / 快捷键。

布局：
  左栏（约 280px）  频率显示 + 模式面板 + 记忆频道
  中间              频谱与瀑布（可关闭）
  右栏（约 260px）  S 表 + 控制栏 + PTT
"""

from __future__ import annotations

import os
import time
from typing import Optional

from PyQt5.QtCore import QDateTime, QEvent, QSettings, Qt, QTimer
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (
    QAction,
    QActionGroup,
    QApplication,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QTextEdit,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from ..core import icom_models
from ..core.sweep_center import SweepCenterLatch
from . import theme
from .dialogs import AboutDialog, ConnectDialog, SettingsDialog
from .dialogs.settings import get_audio_settings, get_display_settings
from .widgets.memory_list import format_frequency
from .dialogs.cw import CwKeyerDialog
from .dialogs.shortcuts import ShortcutsDialog, load_settings as load_shortcuts
from .dialogs.radio_params import RadioParamsDialog
from .dialogs.scan import ScanDialog
from .dialogs.voice import VoiceMemoryDialog
from .widgets import (
    BandPanel,
    ControlBar,
    FreqDisplay,
    MemoryList,
    ModePanel,
    PTTButton,
    SMeter,
    SpectrumWidget,
)
from .widgets.meter import MultiMeter
from .widgets.function_panel import FunctionPanel
from ..core.recorder import WavPlayer, WavRecorder
from .widgets.mode_panel import MODES as MODE_LIST

ORG = "IcomRemote"
APP = "IcomRemote"

DEFAULT_FREQ = 7_074_000


def _sep() -> QLabel:
    """状态栏分隔符。"""
    label = QLabel("│")
    label.setStyleSheet("color: %s;" % theme.BORDER_HI)
    return label


def _is_text_input(widget) -> bool:
    """判断焦点控件是否在接收文字输入（此时不抢空格/快捷键）。"""
    if widget is None:
        return False
    if isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox)):
        return True
    if isinstance(widget, QComboBox) and widget.isEditable():
        return True
    return False


def _uses_space(widget) -> bool:
    """自己会消费空格的控件（按钮、下拉、滑块等）不抢全局 PTT。"""
    from PyQt5.QtWidgets import QAbstractButton, QAbstractSlider, QAbstractItemView

    return isinstance(widget, (QAbstractButton, QAbstractSlider, QComboBox, QAbstractItemView))


class MainWindow(QMainWindow):
    """IcomRemote 中文版主窗口。"""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.model_db = controller.model_db
        self._settings = QSettings(ORG, APP)

        self._audio = None
        self._audio_failed = False
        self._audio_conf = get_audio_settings()
        self._display_conf = get_display_settings()

        self._spectrum_on = bool(self._display_conf["spectrum"])
        self._spectrum_source = "auto"      # auto / audio / sweep / sdr
        self._aspect_sdr_span = 0
        self._span = self._nearest_span(int(self._display_conf["span"]))
        self._scope_active = False
        self._sweep_vfo_hz = 0      # 扫描期间吸收的 VFO 回读（仅诊断用，绝不回写中心）
        self._sweep_center = SweepCenterLatch()   # 扫描中心锁存：会话内恒定
        self._tx = False
        self._ptt_want = False
        self._ptt_want_until = 0.0
        self._settings_dialog: Optional[SettingsDialog] = None
        self._cw_dialog = None
        self._recorder = WavRecorder()
        self._player = WavPlayer()
        self._play_timer = QTimer(self)
        self._play_timer.setInterval(50)
        self._play_timer.timeout.connect(self._pump_playback)
        self._last_recording = ""

        self._build_ui()
        self._build_actions_menus()
        self._connect_signals()
        try:
            self._spectrum_source = str(self._settings.value("display/spectrum_source", "sweep"))
            if self._spectrum_source not in ("sweep", "internal", "audio", "sdr"):
                self._spectrum_source = "sweep"
        except Exception:  # noqa: BLE001
            self._spectrum_source = "sweep"
        self._set_theme(str(self._settings.value("ui/mode", "dark")), save=False)
        self._apply_shortcuts()
        self._load_window_state()

        self._sdr_watchdog = QTimer(self)
        self._sdr_watchdog.setInterval(1000)
        self._sdr_watchdog.timeout.connect(self._check_sdr_watchdog)
        self._sdr_last_frame = time.monotonic()
        self._data_watch = QTimer(self)
        self._data_watch.setInterval(1500)
        self._data_watch.timeout.connect(self._check_sweep_data)
        self._last_scope_frame = time.monotonic()
        self._scope_timer = QTimer(self)
        self._scope_interval = max(40, int(self._display_conf.get("scope_fps", 15) or 15))
        self._scope_interval = int(1000 / max(3, min(30, self._scope_interval)))
        self._scope_timer.setInterval(self._scope_interval)
        self._last_scope_frame = 0.0
        self._scope_timer.timeout.connect(self._request_scope)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start()

        self._init_state()
        QApplication.instance().installEventFilter(self)

    # ================================================================ 界面
    def _build_ui(self) -> None:
        self.setWindowTitle("艾可慕远程台 IcomRemote 中文版")
        self.resize(1280, 800)
        self.setMinimumSize(1024, 660)

        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(8)
        root = QHBoxLayout()
        root.setSpacing(8)

        # ---------------- 左栏 ----------------
        left = QWidget()
        left.setMinimumWidth(276)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)

        freq_box = QGroupBox("频率")
        freq_layout = QVBoxLayout(freq_box)
        freq_layout.setContentsMargins(10, 10, 10, 8)
        self.freq_display = FreqDisplay()
        freq_layout.addWidget(self.freq_display)

        mode_box = QGroupBox("模式 / 滤波 / SPLIT")
        mode_layout = QVBoxLayout(mode_box)
        mode_layout.setContentsMargins(8, 10, 8, 8)
        self.mode_panel = ModePanel()
        mode_layout.addWidget(self.mode_panel)

        mem_box = QGroupBox("记忆频道")
        mem_layout = QHBoxLayout(mem_box)
        mem_layout.setContentsMargins(8, 8, 8, 8)
        self.memory_list = MemoryList()
        mem_layout.addWidget(self.memory_list)
        mem_box.setMinimumHeight(150)
        mem_box.setMaximumHeight(210)

        func_box = QGroupBox("功能键")
        func_layout = QVBoxLayout(func_box)
        func_layout.setContentsMargins(8, 10, 8, 8)
        self.function_panel = FunctionPanel()
        func_layout.addWidget(self.function_panel)

        left_layout.addWidget(freq_box)
        left_layout.addWidget(mode_box)
        left_layout.addWidget(func_box)
        left_layout.addStretch(1)

        # ---------------- 中间 ----------------
        mid_box = QGroupBox("频谱 / 瀑布")
        mid_layout = QVBoxLayout(mid_box)
        mid_layout.setContentsMargins(8, 10, 8, 8)
        self.spectrum = SpectrumWidget()
        self.spectrum.set_waterfall_style(bool(self._display_conf["waterfall_dark"]))
        self.spectrum.set_span(self._span)
        mid_layout.addWidget(self.spectrum, 1)

        band_box = QGroupBox("波段（点击切换）")
        band_layout = QVBoxLayout(band_box)
        band_layout.setContentsMargins(8, 6, 8, 6)
        self.band_panel = BandPanel()
        band_layout.addWidget(self.band_panel)
        band_box.setFixedHeight(96)
        mid_layout.addWidget(band_box)

        # ---------------- 右栏 ----------------
        right = QWidget()
        right.setMinimumWidth(240)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        s_box = QGroupBox("表头")
        s_layout = QVBoxLayout(s_box)
        s_layout.setContentsMargins(8, 12, 8, 8)
        meter_row = QHBoxLayout()
        meter_row.setSpacing(6)
        self.cmb_meter = QComboBox()
        self.cmb_meter.setToolTip("切换表头：信号强度 / 发射功率 / 驻波比 / ALC / 压缩")
        for kind, label in (("S", "信号强度 S"), ("PO", "发射功率 PO"), ("SWR", "驻波比 SWR"),
                            ("ALC", "ALC"), ("COMP", "压缩 COMP")):
            self.cmb_meter.addItem(label, kind)
        self.cmb_meter.currentIndexChanged.connect(self._on_meter_kind_changed)
        meter_row.addWidget(self.cmb_meter, 1)
        s_layout.addLayout(meter_row)
        self.s_meter = MultiMeter()
        s_layout.addWidget(self.s_meter)

        ctrl_box = QGroupBox("控制")
        ctrl_layout = QVBoxLayout(ctrl_box)
        ctrl_layout.setContentsMargins(8, 12, 8, 8)
        self.control_bar = ControlBar()
        ctrl_layout.addWidget(self.control_bar)

        ptt_box = QGroupBox("发射")
        ptt_layout = QVBoxLayout(ptt_box)
        ptt_layout.setContentsMargins(8, 12, 8, 8)
        self.ptt = PTTButton()
        ptt_layout.addWidget(self.ptt)

        right_layout.addWidget(s_box)
        right_layout.addWidget(ctrl_box, 1)
        right_layout.addWidget(ptt_box)

        top = QHBoxLayout()
        top.setSpacing(8)
        # 左栏放进滚动区：小窗口/低分辨率下不挤压、不裁切
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.NoFrame)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left_scroll.setWidget(left)
        left_scroll.setMinimumWidth(292)
        left_scroll.setMaximumWidth(344)
        top.addWidget(left_scroll)
        top.addWidget(mid_box, 1)
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QFrame.NoFrame)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        right_scroll.setWidget(right)
        right_scroll.setMinimumWidth(264)
        right_scroll.setMaximumWidth(312)
        top.addWidget(right_scroll)

        root.addLayout(top, 1)
        outer.addLayout(root, 1)
        outer.addWidget(mem_box)

        self._build_status_bar()

    def _build_status_bar(self) -> None:
        bar = self.statusBar()
        bar.setSizeGripEnabled(True)

        self.lamp = QLabel("●")
        self.lamp.setStyleSheet("color: %s; font-size: 12pt;" % theme.TEXT_FAINT)
        self.lbl_conn = QLabel("未连接")
        self.lbl_model = QLabel("型号：--")
        self.lbl_civ = QLabel("CI-V：--")
        self.lbl_s = QLabel("S 读数：--")
        self.lbl_stats = QLabel("链路：--")
        self.lbl_msg = QLabel("就绪：未连接电台，点击工具栏「演示」可离线体验")
        self.lbl_msg.setSizePolicy(self.lbl_msg.sizePolicy().Expanding, self.lbl_msg.sizePolicy().Preferred)
        self.lbl_time = QLabel("")

        bar.addWidget(self.lamp)
        bar.addWidget(self.lbl_conn)
        bar.addWidget(_sep())
        bar.addWidget(self.lbl_model)
        bar.addWidget(_sep())
        bar.addWidget(self.lbl_civ)
        bar.addWidget(_sep())
        bar.addWidget(self.lbl_s)
        bar.addWidget(_sep())
        bar.addWidget(self.lbl_stats)
        bar.addWidget(_sep())
        bar.addWidget(self.lbl_msg, 1)
        bar.addPermanentWidget(self.lbl_time)

    # ============================================================ 菜单/工具栏
    def _build_actions_menus(self) -> None:
        self.act_connect = QAction("连接…", self)
        self.act_connect.setShortcut(QKeySequence("Ctrl+K"))
        self.act_connect.setStatusTip("打开连接对话框（网络 / 串口 / 演示）")
        self.act_connect.triggered.connect(self.open_connect_dialog)

        self.act_disconnect = QAction("断开", self)
        self.act_disconnect.setShortcut(QKeySequence("Ctrl+D"))
        self.act_disconnect.triggered.connect(self.disconnect_radio)

        self.act_demo = QAction("演示模式", self)
        self.act_demo.setStatusTip("本机模拟电台，无需真实硬件")
        self.act_demo.triggered.connect(self.start_demo_mode)

        self.act_quit = QAction("退出", self)
        self.act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        self.act_quit.triggered.connect(self.close)

        self.act_model = QAction("型号…", self)
        self.act_model.setStatusTip("选择电台型号（决定可用模式与功能）")
        self.act_model.triggered.connect(self.choose_model)

        self.act_server = QAction("服务器模式…", self)
        self.act_server.setStatusTip("把本机电台发布到局域网")
        self.act_server.triggered.connect(lambda: self.open_settings_dialog(tab=2))

        self.act_settings = QAction("设置", self)
        self.act_settings.setStatusTip("音频 / 显示 / 服务器设置")
        self.act_settings.triggered.connect(lambda: self.open_settings_dialog(tab=0))

        self.act_src_audio = QAction("频谱来源：音频（实时）", self)
        self.act_src_audio.setCheckable(True)
        self.act_src_audio.setChecked(True)
        self.act_src_audio.triggered.connect(lambda _=False: self._set_spectrum_source("audio"))
        self.act_src_sdr = QAction("频谱来源：SDR 设备（宽带实时）", self)
        self.act_src_sdr.setCheckable(True)
        self.act_src_sdr.triggered.connect(lambda _=False: self._set_spectrum_source("sdr"))
        self.act_src_sweep = QAction("频谱来源：S 表扫描（宽范围）", self)
        self.act_src_sweep.setCheckable(True)
        self.act_src_sweep.triggered.connect(lambda _=False: self._set_spectrum_source("sweep"))
        self.act_src_internal = QAction("频谱来源：内部频谱（27 00）", self)
        self.act_src_internal.setCheckable(True)
        self.act_src_internal.setStatusTip("使用电台内置频谱（CI-V 27 00）")
        self.act_src_internal.triggered.connect(
            lambda _=False: self._set_spectrum_source("internal"))

        self.act_spectrum = QAction("频谱", self)
        self.act_spectrum.setCheckable(True)
        self.act_spectrum.setChecked(self._spectrum_on)
        self.act_spectrum.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.act_spectrum.setStatusTip("开启 / 关闭频谱与瀑布")
        self.act_spectrum.triggered.connect(self._on_spectrum_action)

        self.act_rec_start = QAction("开始录音", self)
        self.act_rec_start.setShortcut(QKeySequence("Ctrl+R"))
        self.act_rec_start.setStatusTip("把接收音频录成 WAV（48 kHz / 16 bit / 单声道）")
        self.act_rec_start.triggered.connect(self.start_recording)

        self.act_rec_stop = QAction("停止录音", self)
        self.act_rec_stop.setEnabled(False)
        self.act_rec_stop.triggered.connect(self.stop_recording)

        self.act_rec_play = QAction("回放最近录音", self)
        self.act_rec_play.setEnabled(False)
        self.act_rec_play.triggered.connect(self.play_recording)

        self.act_rec_open = QAction("打开录音文件夹", self)
        self.act_rec_open.triggered.connect(self.open_recording_folder)

        self.act_voice = QAction("语音记忆…", self)
        self.act_voice.setStatusTip("录制麦克风到槽位，发射时直接播放进电台 mic 通道")
        self.act_voice.triggered.connect(self.open_voice_dialog)

        self.act_scan = QAction("频率扫描…", self)
        self.act_scan.setStatusTip("按步进扫描一段频率，S 表超过阈值就停下（SDR# 扫描器用法）")
        self.act_scan.triggered.connect(self.open_scan_dialog)

        self.act_radio_params = QAction("电台参数…", self)
        self.act_radio_params.setStatusTip("天线 / 滤波器 / NB·NR 等级 / PBT / SSB 发射带宽")
        self.act_radio_params.triggered.connect(self.open_radio_params)

        self.act_shortcuts = QAction("快捷键设置…", self)
        self.act_shortcuts.triggered.connect(self.open_shortcuts_dialog)

        self.act_cw = QAction("CW 键控器…", self)
        self.act_cw.setShortcut(QKeySequence("Ctrl+W"))
        self.act_cw.setStatusTip("发送 CW 报文、设置键速与 BK-IN")
        self.act_cw.triggered.connect(self.open_cw_dialog)

        self.act_mem_import = QAction("导入记忆频道…", self)
        self.act_mem_import.triggered.connect(lambda: self.memory_list.import_channels())

        self.act_mem_export = QAction("导出记忆频道…", self)
        self.act_mem_export.triggered.connect(lambda: self.memory_list.export_channels())

        self.act_fullscreen = QAction("全屏", self)
        self.act_fullscreen.setShortcut(QKeySequence("F11"))
        self.act_fullscreen.setStatusTip("切换全屏（F11）")
        self.act_fullscreen.triggered.connect(self.toggle_fullscreen)

        self.act_theme_dark = QAction("深色主题", self)
        self.act_theme_dark.setCheckable(True)
        self.act_theme_dark.triggered.connect(lambda _=False: self._set_theme("dark"))

        self.act_theme_light = QAction("浅色主题", self)
        self.act_theme_light.setCheckable(True)
        self.act_theme_light.triggered.connect(lambda _=False: self._set_theme("light"))
        group = QActionGroup(self)
        group.setExclusive(True)
        group.addAction(self.act_theme_dark)
        group.addAction(self.act_theme_light)

        self.act_help = QAction("使用说明", self)
        self.act_help.setShortcut(QKeySequence("F1"))
        self.act_help.triggered.connect(self.show_help)

        self.act_about = QAction("关于", self)
        self.act_about.triggered.connect(self.show_about)

        # ---- 菜单栏 ----
        bar = self.menuBar()
        menu_conn = bar.addMenu("连接(&C)")
        menu_conn.addAction(self.act_connect)
        menu_conn.addAction(self.act_disconnect)
        menu_conn.addAction(self.act_demo)
        menu_conn.addSeparator()
        menu_conn.addAction(self.act_quit)

        menu_radio = bar.addMenu("电台(&R)")
        menu_radio.addAction(self.act_model)
        menu_radio.addAction(self.act_server)
        menu_radio.addSeparator()
        menu_radio.addAction(self.act_radio_params)
        menu_radio.addAction(self.act_scan)
        self.act_sdr = QAction("SDR 设备…", self)
        self.act_sdr.setStatusTip("连接 rtl_tcp / SoapySDR 设备，用真实宽带频谱")
        self.act_sdr.triggered.connect(self.open_sdr_dialog)
        menu_radio.addAction(self.act_sdr)
        menu_radio.addAction(self.act_voice)

        menu_view = bar.addMenu("显示(&V)")
        menu_view.addAction(self.act_spectrum)
        menu_view.addSeparator()
        menu_view.addAction(self.act_src_audio)
        menu_view.addAction(self.act_src_sweep)
        menu_view.addAction(self.act_src_internal)
        menu_view.addAction(self.act_src_sdr)
        menu_view.addAction(self.act_cw)
        menu_view.addSeparator()
        menu_view.addAction(self.act_rec_start)
        menu_view.addAction(self.act_rec_stop)
        menu_view.addAction(self.act_rec_play)
        menu_view.addAction(self.act_rec_open)
        menu_view.addSeparator()
        menu_view.addAction(self.act_shortcuts)
        menu_view.addSeparator()
        menu_view.addAction(self.act_mem_import)
        menu_view.addAction(self.act_mem_export)
        menu_view.addAction(self.act_fullscreen)
        menu_theme = menu_view.addMenu("主题")
        menu_theme.addAction(self.act_theme_dark)
        menu_theme.addAction(self.act_theme_light)

        menu_help = bar.addMenu("帮助(&H)")
        menu_help.addAction(self.act_help)
        menu_help.addAction(self.act_about)

        # ---- 工具栏 ----
        toolbar = QToolBar("主工具栏", self)
        toolbar.setObjectName("mainToolBar")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonTextOnly)
        toolbar.addAction(self.act_connect)
        toolbar.addAction(self.act_disconnect)
        toolbar.addAction(self.act_demo)
        toolbar.addSeparator()
        toolbar.addAction(self.act_settings)
        toolbar.addSeparator()
        toolbar.addAction(self.act_spectrum)
        toolbar.addAction(self.act_rec_start)
        toolbar.addAction(self.act_rec_play)
        toolbar.addAction(self.act_fullscreen)
        self.addToolBar(toolbar)
        self.toolbar = toolbar

    # ================================================================ 信号
    def _connect_signals(self) -> None:
        c = self.controller
        c.statusChanged.connect(self._on_status)
        c.connectedChanged.connect(self._on_connected)
        c.frequencyChanged.connect(self._on_frequency)
        c.modeChanged.connect(self._on_mode)
        c.meterChanged.connect(self._on_meter)
        c.pttChanged.connect(self._on_ptt)
        c.spectrumReceived.connect(self._on_spectrum)
        c.spectrumPartial.connect(self.spectrum.set_preview)
        c.audioSpectrumReceived.connect(self._on_audio_spectrum)
        c.sdrSpectrumReceived.connect(self._on_sdr_spectrum)
        c.scanFound.connect(self._on_scan_found)
        c.modelDetected.connect(self._on_model_detected)
        c.clientsChanged.connect(self._on_clients)
        c.audioReceived.connect(self._on_audio)
        c.subFrequencyChanged.connect(self._on_sub_frequency)
        c.splitChanged.connect(self._on_split_changed)
        c.vfoChanged.connect(self._on_vfo_changed)
        c.statsChanged.connect(self._on_stats)
        c.sweepStateChanged.connect(self._on_sweep_state)
        c.spectrumModeChanged.connect(self._on_spectrum_mode)

        fd = self.freq_display
        fd.tuned.connect(self.controller.set_frequency)
        fd.stepChanged.connect(lambda _v: None)
        fd.vfoClicked.connect(self._on_vfo_clicked)
        self.band_panel.bandSelected.connect(self._on_band_selected)
        self.spectrum.tuned.connect(self._on_spectrum_tuned)
        self.spectrum.spanChanged.connect(self._on_spectrum_span)
        self.spectrum.centerPanned.connect(self._on_spectrum_panned)
        self.spectrum.ampChanged.connect(self._on_spectrum_amp)
        self.spectrum.levelChanged.connect(self._on_spectrum_level)

        self.mode_panel.modeSelected.connect(self._on_mode_selected)
        self.mode_panel.filterSelected.connect(self._on_filter_selected)
        self.mode_panel.splitToggled.connect(self.controller.set_split)
        self.mode_panel.vfoToggled.connect(self._on_vfo_swap)

        cb = self.control_bar
        cb.afChanged.connect(self.controller.set_af)
        cb.rfChanged.connect(self.controller.set_rf)
        cb.sqlChanged.connect(self.controller.set_sql)
        cb.powerChanged.connect(self.controller.set_tx_power)
        cb.preampToggled.connect(self.controller.set_preamp)
        cb.attChanged.connect(self.controller.set_attenuator)
        cb.agcChanged.connect(self.controller.set_agc)
        cb.nbToggled.connect(self.controller.set_nb)
        cb.nrToggled.connect(self.controller.set_nr)
        cb.notchToggled.connect(self.controller.set_notch)
        fp = self.function_panel
        fp.compToggled.connect(self._on_fn_comp)
        fp.monitorToggled.connect(self._on_fn_monitor)
        fp.voxToggled.connect(self._on_fn_vox)
        fp.apfToggled.connect(self._on_fn_apf)
        fp.breakInToggled.connect(self._on_fn_bkin)
        fp.tunerClicked.connect(self._on_fn_tuner)

        self.ptt.pressed.connect(lambda: self._set_tx(True))
        self.ptt.released.connect(lambda: self._set_tx(False))
        self.memory_list.channelActivated.connect(self._on_memory_channel)

    # ================================================================ 初始化
    def _nearest_span(self, want: int) -> int:
        model = getattr(self.controller, "model", None)
        spans = list(getattr(model, "scope_spans", []) or []) if model else []
        if not spans:
            spans = [2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000]
        return min(spans, key=lambda s: abs(int(s) - int(want)))

    def _init_state(self) -> None:
        spec = self.controller.model
        self.mode_panel.set_model(spec)
        self.control_bar.set_model(spec)
        self.band_panel.set_model(spec)
        try:
            self.function_panel.set_capabilities(spec)
        except Exception:  # noqa: BLE001
            pass
        self.s_meter.set_model(spec)
        self._sync_meter_kinds(spec)
        self._update_model_labels(spec)

        start_freq = int(getattr(self.controller, "last_freq", 0) or 0) or DEFAULT_FREQ
        self.freq_display.set_frequency(start_freq)
        self.spectrum.set_center_frequency(start_freq)
        self.memory_list.set_current(start_freq, self.mode_panel.mode())
        self.freq_display.set_tunable(False)
        self.ptt.set_connected(False)
        self._set_controls_enabled(False)
        self.act_disconnect.setEnabled(False)
        self.spectrum.set_spectrum_enabled(False)
        self.lbl_time.setText(QDateTime.currentDateTime().toString("HH:mm:ss"))
        self.freq_display.setFocus()

    def _apply_shortcuts(self) -> None:
        mapping = load_shortcuts(self._settings)
        for attr, seq in mapping.items():
            action = getattr(self, attr, None)
            if action is None:
                continue
            try:
                action.setShortcut(QKeySequence(seq) if seq else QKeySequence())
            except Exception:  # noqa: BLE001
                pass

    def open_voice_dialog(self) -> None:
        from ..core.voice import VoiceMemory
        base = os.path.join(os.path.expanduser("~"), "IcomRemote", "voice")
        dlg = VoiceMemoryDialog(self, self.controller, base)
        dlg.exec_()

    def open_scan_dialog(self) -> None:
        dlg = ScanDialog(self.controller, self,
                         center_hz=int(self.freq_display.frequency() or 0),
                         span_hz=int(self._span))
        dlg.exec_()

    def open_radio_params(self) -> None:
        dlg = RadioParamsDialog(self.controller, self)
        dlg.exec_()

    def open_shortcuts_dialog(self) -> None:
        dlg = ShortcutsDialog(self._settings, self)
        if dlg.exec_() == QDialog.Accepted:
            self._apply_shortcuts()
            self._status("快捷键已更新")

    def _load_window_state(self) -> None:
        geometry = self._settings.value("window/geometry")
        if geometry is not None:
            try:
                self.restoreGeometry(geometry)
            except Exception:  # noqa: BLE001
                pass
        state = self._settings.value("window/state")
        if state is not None:
            try:
                self.restoreState(state)
            except Exception:  # noqa: BLE001
                pass

    def _save_window_state(self) -> None:
        try:
            self._settings.setValue("window/geometry", self.saveGeometry())
            self._settings.setValue("window/state", self.saveState())
            self._settings.sync()
        except Exception:  # noqa: BLE001
            pass

    # ================================================================ 状态
    def _status(self, message: str) -> None:
        message = str(message or "")
        self.lbl_msg.setText(message)
        bad = any(k in message for k in ("失败", "错误", "异常", "无法", "超时"))
        self.lbl_msg.setStyleSheet("color: %s;" % (theme.DANGER if bad else theme.TEXT_DIM))
        if bad:
            self.lbl_msg.setToolTip(message)
        else:
            self.lbl_msg.setToolTip("")

    def _update_model_labels(self, spec) -> None:
        if spec is None:
            self.lbl_model.setText("型号：--")
            self.lbl_civ.setText("CI-V：--")
            return
        self.lbl_model.setText("型号：%s" % spec.name)
        self.lbl_civ.setText("CI-V：0x%02X" % spec.civ_addr)

    def _tick_clock(self) -> None:
        self.lbl_time.setText(QDateTime.currentDateTime().toString("HH:mm:ss"))

    # ================================================================ 槽函数
    def _on_status(self, message: str) -> None:
        msg = str(message or "")
        # 演示模式的内置服务器日志比较吵，不覆盖状态栏主提示
        if self.controller.mode_kind == "demo" and (
            "客户端" in msg or "服务器已启动" in msg or "登录成功" in msg
            or msg.startswith("已连接")
        ):
            self.lbl_msg.setToolTip(msg)
            return
        self._status(msg)

    def _on_connected(self, connected: bool) -> None:
        connected = bool(connected)
        self.lamp.setStyleSheet(
            "color: %s; font-size: 12pt;" % (theme.OK if connected else theme.TEXT_FAINT)
        )
        self.lbl_conn.setText("已连接" if connected else "未连接")
        self.act_disconnect.setEnabled(connected)
        self._set_controls_enabled(connected)
        self.mode_panel.set_connected(connected)
        self.control_bar.set_connected(connected)
        self.freq_display.set_tunable(connected)
        self.ptt.set_connected(connected)
        self.memory_list.setEnabled(True)

        if connected:
            self._apply_spectrum_state()
            self._start_rx_audio()
            kind = {"lan": "网络", "serial": "串口", "demo": "演示"}.get(
                getattr(self.controller, "mode_kind", ""), "未知"
            )
            spec = self.controller.model
            self._status("已连接 %s（%s）" % (spec.name if spec is not None else "电台", kind))
        else:
            self._scope_timer.stop()
            if self._scope_active:
                self._scope_active = False
            self.spectrum.set_spectrum_enabled(False)
            self.spectrum.clear()
            self.s_meter.reset()
            self.lbl_s.setText("S 读数：--")
            self._ptt_want_until = 0.0
            self._apply_tx_state(False)
            self._stop_rx_audio()
            self._status("已断开电台")

    def _set_controls_enabled(self, on: bool) -> None:
        self.act_spectrum.setEnabled(True)
        self.act_model.setEnabled(True)
        self.act_connect.setEnabled(True)

    def _on_frequency(self, hz: int) -> None:
        # 写入层屏蔽：扫描期间只吸收 VFO 回读，绝不刷新界面、不动频谱中心
        if self._scope_active or self.controller.sweeping():
            # 只做诊断记录。这里绝不能再写 controller.user_freq：
            # 扫描中心取自设定频率，一旦被逐点扫频的回读覆盖，下一帧中心
            # 就变成那个被扫频点，频谱每帧横向漂移（历史缺陷根因）。
            self._sweep_vfo_hz = int(hz)
            return
        self._sweep_center.note_setting(hz)
        self.freq_display.set_frequency(hz)
        self.freq_display.set_tx(self._tx)
        self.spectrum.set_center_frequency(hz)
        self.memory_list.set_current(hz, self.mode_panel.mode())
        # 连接后第一次拿到频率时，补启动“S 表扫描”（连接瞬间还不知道中心频率）
        if (self._spectrum_on and self.controller.connected
                and not self.controller.supports_scope()
                and self._spectrum_source == "sweep"
                and not self._scope_active):
            QTimer.singleShot(0, self._start_sweep_once)

    def _on_mode(self, name: str, filt: int) -> None:
        self.mode_panel.set_mode(name, filt)
        self.memory_list.set_current(self.freq_display.frequency(), name)

    # ------------------------------------------------------------ 新功能处理
    def _sync_meter_kinds(self, spec) -> None:
        """按型号 [METER] 段启用可用的表头。"""
        kinds = getattr(spec, "meter_kinds", lambda: ["S"])() if spec else ["S"]
        for i in range(self.cmb_meter.count()):
            kind = self.cmb_meter.itemData(i)
            self.cmb_meter.model().item(i).setEnabled(kind in kinds)
        if self.cmb_meter.currentData() not in kinds:
            self.cmb_meter.setCurrentIndex(0)
        self.s_meter.set_kind(self.cmb_meter.currentData() or "S")

    def _on_meter_kind_changed(self, _index: int) -> None:
        kind = self.cmb_meter.currentData() or "S"
        self.s_meter.set_kind(kind)
        self.s_meter.reset()
        self.controller.set_meter_kind(kind)
        self.lbl_s.setText("%s：--" % ("S 读数" if kind == "S" else "表头"))

    def _on_sub_frequency(self, hz: int) -> None:
        self.freq_display.set_b_frequency(hz)

    def _on_split_changed(self, on: bool, offset: int) -> None:
        self.freq_display.set_split(on)
        self.mode_panel.set_split(on)
        if on and offset:
            self._status("分频已开启，偏移 %+.3f kHz" % (offset / 1000.0))

    def _on_vfo_changed(self, which: str) -> None:
        self.freq_display.set_active_vfo(which)
        self._status("当前操作 VFO %s" % which)

    def _on_vfo_clicked(self, which: str) -> None:
        if not self.controller.connected:
            return
        self.controller.select_vfo(which)

    def _on_spectrum_tuned(self, hz: int) -> None:
        if 10_000 <= int(hz) <= 1_300_000_000:
            self.controller.set_frequency(int(hz))

    def _on_spectrum_span(self, span: int) -> None:
        self._span = int(span)
        self._display_conf["span"] = int(span)
        try:
            self._settings.setValue("display/span", int(span))
        except Exception:  # noqa: BLE001
            pass
        if self._spectrum_on and self.controller.connected:
            self._apply_spectrum_state()

    def _on_scan_found(self, hz: int, raw: int) -> None:
        self._status("扫描命中：%s（S 表 %d）" % (format_frequency(int(hz)), int(raw)))

    def _on_spectrum_amp(self, value: float) -> None:
        try:
            self._settings.setValue("display/amp_scale", float(value))
            self._display_conf["amp_scale"] = float(value)
        except Exception:  # noqa: BLE001
            pass
        self._status("波形幅度 %.2fx（Ctrl+滚轮继续调）" % float(value))

    def _on_spectrum_level(self, value: float) -> None:
        try:
            self._settings.setValue("display/level_db", int(round(value)))
            self._display_conf["level_db"] = int(round(value))
        except Exception:  # noqa: BLE001
            pass
        self._status("电平 %+d dB（Shift+滚轮继续调）" % int(round(value)))

    def _on_spectrum_panned(self, hz: int) -> None:
        if 10_000 <= int(hz) <= 1_300_000_000:
            self.controller.set_frequency(int(hz))

    def _on_band_selected(self, hz: int) -> None:
        if not self.controller.connected:
            self.freq_display.set_frequency(hz)
            return
        self.controller.set_frequency(int(hz))
        self.freq_display.set_frequency(int(hz))

    def _on_stats(self, rtt_ms: int, loss: float) -> None:
        mode = getattr(self.controller, "mode_kind", "")
        if mode == "serial":
            self.lbl_stats.setText("链路：串口")
        elif mode == "tunnel":
            self.lbl_stats.setText("链路：透传 %s"
                                   % str(getattr(self.controller, "tunnel_proto", "")).upper())
        else:
            self.lbl_stats.setText("链路：%d ms / 丢包 %.1f%%" % (int(rtt_ms), float(loss)))

    def _on_meter(self, raw: int) -> None:
        self.s_meter.set_raw(raw)
        self._last_meter_raw = int(raw)
        kind = self.cmb_meter.currentData() or "S"
        label = self.controller.meter_label(kind, raw)
        # 附带原始表值（0~16383）：实机调试时一眼看出端序/满度是否正常
        if kind == "S":
            self.lbl_s.setText("S 读数：%s（表值 %d）" % (label, int(raw)))
        else:
            self.lbl_s.setText("%s：%s（表值 %d）"
                               % (self.cmb_meter.currentText().split()[0], label, int(raw)))

    def _on_ptt(self, on: bool) -> None:
        """处理控制器上报的收发状态。

        LanClient 的 PTT 回显有几十毫秒延迟：本地刚请求"停止发射"时，
        上一条"发射"回显可能后到，这里用短时间窗忽略这类迟到回声。
        """
        on = bool(on)
        if time.monotonic() < self._ptt_want_until and on != self._ptt_want:
            return
        self._apply_tx_state(on)

    def _apply_tx_state(self, on: bool) -> None:
        self._tx = bool(on)
        self.ptt.set_tx(self._tx)
        self.freq_display.set_tx(self._tx)
        if self._tx:
            self._begin_tx_audio()
            self._status("发射中…（松开空格或鼠标结束发射）")
        else:
            self._end_tx_audio()
            self._status("接收中")

    def _on_spectrum(self, values) -> None:
        self._last_scope_frame = time.monotonic()
        if not values:
            return
        if not self._spectrum_on:
            return
        if self._spectrum_source == "sdr":
            return
        try:
            if values and max(int(v) for v in values) <= 0:
                self._zero_sweep_frames = getattr(self, "_zero_sweep_frames", 0) + 1
                if self._zero_sweep_frames == 4:
                    _raw0 = getattr(self, "_last_meter_raw", None)
                    if _raw0:
                        # 扫描帧全 0 而直读 S 表有值：采样丢帧/超时，不是电台无应答
                        self._status(
                            "S 表扫描帧全 0（直读表值 %d）：扫描采样丢失，请降低扫描速度或增大驻留"
                            % int(_raw0))
                    else:
                        self._status("S 表读数为 0：请检查 CI-V 15 02 应答、波特率与机型")
            else:
                self._zero_sweep_frames = 0
                span = max(int(v) for v in values) - min(int(v) for v in values)
                if span == 0:
                    self._const_sweep_frames = getattr(self, "_const_sweep_frames", 0) + 1
                    if self._const_sweep_frames == 6 and not self._spectrum_source == "sdr":
                        ms = int(getattr(self.controller, "last_sweep_ms", lambda: 0)() or 0)
                        if self.controller.supports_scope() is False:
                            self.spectrum.set_mode_text(
                                "S 表扫描 · 表值恒定 %d（20 kHz 内无起伏？）"
                                % int(values[0]))
                        self._status("S 表扫描：整帧表值恒定 %d（信号本身无起伏时属正常；否则检查 CI-V 15 02 是否被其它程序占用）"
                                     % int(values[0]))
                else:
                    self._const_sweep_frames = 0
        except Exception:  # noqa: BLE001
            pass
        self.spectrum.set_data(values)

    def _on_model_detected(self, name: str, addr: int) -> None:
        """收到 19 00 / 0x90 的型号识别结果：刷新标签，必要时切换型号能力。"""
        try:
            addr = int(addr)
        except (TypeError, ValueError):
            addr = 0
        name = str(name or "").strip()
        self.lbl_civ.setText("CI-V：0x%02X" % addr)
        if not name:
            self._status("已识别 CI-V 地址 0x%02X（该机型码未收录，功能区沿用当前型号）" % addr)
            return
        self.lbl_model.setText("型号：%s" % name)
        spec = self.model_db.get(name)
        if spec is None:
            registry_name = icom_models.guess_model_from_name(name)
            if registry_name:
                spec = self.model_db.get(registry_name)
        current_key = getattr(self.controller.model, "key", "") if self.controller.model else ""
        if spec is not None and spec.key != current_key:
            self._apply_model_key(spec.key)
            self._status("已识别电台型号：%s（CI-V 0x%02X），已按该型号刷新可用功能"
                         % (spec.name, addr))
        else:
            self._status("已识别电台型号：%s（CI-V 0x%02X）"
                         % (spec.name if spec is not None else name, addr))

    def _on_clients(self, count: int) -> None:
        if int(count) > 0:
            self._status("服务器在线客户端：%d" % int(count))

    # ---------------------------------------------------------------- 音频
    def _ensure_audio(self) -> bool:
        if self._audio is not None:
            return True
        if self._audio_failed:
            return False
        try:
            from ..core.audio import AudioEngine

            self._audio = AudioEngine(self)
            return True
        except Exception as exc:  # noqa: BLE001
            self._audio_failed = True
            self._status("本机音频不可用：%s" % exc)
            return False

    def _start_rx_audio(self) -> None:
        conf = self._audio_conf
        if not conf.get("enabled"):
            return
        if not self._ensure_audio():
            return
        try:
            ok = self._audio.start_rx(str(conf.get("output", "")), int(conf.get("volume", 80)) / 100.0)
            if not ok:
                self._status("未找到可用的音频输出设备，接收音频未启动")
        except Exception as exc:  # noqa: BLE001
            self._status("接收音频启动失败：%s" % exc)

    def _stop_rx_audio(self) -> None:
        if self._audio is not None:
            try:
                self._audio.stop_rx()
            except Exception:  # noqa: BLE001
                pass

    def _begin_tx_audio(self) -> None:
        conf = self._audio_conf
        if not conf.get("enabled"):
            return
        if not self._ensure_audio():
            return
        try:
            ok = self._audio.start_tx(
                str(conf.get("input", "")),
                callback=self.controller.send_mic_pcm,
                gain=max(0.0, min(3.0, int(conf.get("gain", 100)) / 100.0)),
            )
            if not ok:
                self._status("未找到可用的麦克风设备，发射音频未启动")
        except Exception as exc:  # noqa: BLE001
            self._status("麦克风启动失败：%s" % exc)

    def _end_tx_audio(self) -> None:
        if self._audio is not None:
            try:
                self._audio.stop_tx()
            except Exception:  # noqa: BLE001
                pass

    def _on_audio(self, pcm: bytes) -> None:
        if self._recorder.recording and pcm:
            self._recorder.write(pcm)
        if not self._audio_conf.get("enabled"):
            return
        if self._audio is None or not pcm or self._tx:
            return
        try:
            self._audio.feed_rx(pcm)
        except Exception:  # noqa: BLE001
            pass

    # ---------------------------------------------------------------- 频谱
    def _on_spectrum_action(self, checked: bool) -> None:
        self._spectrum_on = bool(checked)
        self._apply_spectrum_state()
        if not self.controller.connected:
            self._status("频谱开关已记录，连接电台后自动开启" if checked else "频谱已关闭")
        else:
            if checked and not self.controller.supports_scope():
                model = getattr(self.controller.model, "name", "当前型号")
                self._status("%s 没有内置频谱，已切换为 S 表扫描（每帧约 1~3 秒，瀑布按时间插值连续滚动）"
                             % model)
            else:
                self._status("频谱已开启" if checked else "频谱已关闭")

    def _on_sdr_spectrum(self, values) -> None:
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
            try:
                self._set_spectrum_source("sweep")
            except Exception:  # noqa: BLE001
                pass

    def _set_spectrum_source(self, source: str) -> None:
        self._spectrum_source = (source if source in ("sweep", "internal", "audio", "sdr")
                                 else "sweep")
        self.act_src_audio.setChecked(self._spectrum_source == "audio")
        self.act_src_sweep.setChecked(self._spectrum_source == "sweep")
        self.act_src_sdr.setChecked(self._spectrum_source == "sdr")
        self.act_src_internal.setChecked(self._spectrum_source == "internal")
        self._scope_active = False
        self._scope_timer.stop()
        self._data_watch.start()
        self._last_scope_frame = time.monotonic()
        self.controller.stop_sweep(silent=True)
        try:
            self.controller.stop_sdr()
        except Exception:  # noqa: BLE001
            pass
        self.spectrum.clear()
        try:
            self._settings.setValue("display/spectrum_source", self._spectrum_source)
        except Exception:  # noqa: BLE001
            pass
        if self._spectrum_source == "sdr":
            self._start_sdr_device()
        elif self._spectrum_source == "internal":
            self.controller.stop_sdr()
            if not self.controller.supports_scope():
                # 该机型无内置频谱（CI-V 27 00）能力：退化为 S 表扫描
                self._spectrum_source = "sweep"
                # 回退结果必须写回设置：否则下次启动又按 internal 起、
                # 再回退一次、再弹一次提示。
                try:
                    self._settings.setValue("display/spectrum_source", "sweep")
                except Exception:  # noqa: BLE001
                    pass
                self.act_src_internal.setChecked(False)
                self.act_src_sweep.setChecked(True)
                if hasattr(self, "spectrum"):
                    self.spectrum.set_mode_text("S 表扫描")
                self._apply_spectrum_state()
                self._status("本机不支持内部频谱，已回退 S 表扫描")
                return
            if hasattr(self, "spectrum"):
                self.spectrum.set_mode_text("内部频谱")
            self._apply_spectrum_state()
            # 内部频谱：按帧率持续请求 27 00，序列交给电台自己推进
            self._scope_active = True
            self._last_scope_frame = time.monotonic()
            self._scope_timer.start()
            self.controller.request_scope()
        else:
            self.controller.stop_sdr()
            if hasattr(self, "spectrum"):
                self.spectrum.set_mode_text(
                    "S 表扫描" if self._spectrum_source == "sweep" else "音频频谱")
            self._apply_spectrum_state()
        self._status("频谱来源：%s" % {"audio": "音频（实时）", "sweep": "S 表扫描",
                                       "sdr": "SDR 设备", "internal": "内部频谱"}[self._spectrum_source])

    def _start_sdr_device(self) -> None:
        cfg = self._settings
        host = str(cfg.value("sdr/host", "127.0.0.1"))
        port = int(cfg.value("sdr/port", 1234) or 1234)
        rate = int(cfg.value("sdr/rate", 2_400_000) or 2_400_000)
        gain = float(cfg.value("sdr/gain", 20.0) or 20.0)
        center = int(cfg.value("sdr/center", int(self.controller.last_freq or 100_000_000)))
        offset = int(round(float(cfg.value("sdr/offset_mhz", 0.0) or 0.0) * 1e6))
        direct = int(cfg.value("sdr/direct", 0) or 0)
        ppm = int(cfg.value("sdr/ppm", 0) or 0)
        ok = self.controller.start_sdr(host, port, rate, center, gain,
                                       rf_offset_hz=offset, direct_sampling=direct, ppm=ppm)
        if ok:
            self.spectrum.set_audio_band(False)
            self.spectrum.set_span(rate)
            self.spectrum.set_center_frequency(center)
            self.spectrum.set_spectrum_enabled(True)
            mode_txt = "SDR 实时"
            if offset:
                mode_txt += " · 上变频 +%.3f MHz" % (offset / 1e6)
            if direct:
                mode_txt += " · 直接采样%s" % ("Q" if direct == 2 else "I")
            self.spectrum.set_mode_text(mode_txt)
        else:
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
        self._sdr_last_frame = __import__("time").monotonic()
        self._sdr_watchdog.start(1000)

    def open_sdr_dialog(self) -> None:
        from .dialogs.sdr import SdrDialog
        SdrDialog(self, self.controller, self._settings).exec_()
        if self.controller.sdr_active() and self._spectrum_on:
            self.spectrum.set_spectrum_enabled(True)
            mode_txt = "SDR 实时"
            if offset:
                mode_txt += " · 上变频 +%.3f MHz" % (offset / 1e6)
            if direct:
                mode_txt += " · 直接采样%s" % ("Q" if direct == 2 else "I")
            self.spectrum.set_mode_text(mode_txt)
            self.spectrum.set_span(int(self.controller.sdr_span))
            self.spectrum.set_center_frequency(int(self.controller.sdr_center))
            self._spectrum_source = "sdr"

    def _on_audio_spectrum(self, values) -> None:
        if self._spectrum_on and self._use_audio_spectrum():
            self.spectrum.set_data(values)

    def _use_audio_spectrum(self) -> bool:
        # 默认走 S 表扫描：只有显式选择“音频频谱”时才用麦克风 FFT
        if self.controller.supports_scope():
            return False
        return self._spectrum_source == "audio"

    def _apply_spectrum_state(self) -> None:
        want = bool(self._spectrum_on and self.controller.connected)
        internal = bool(self.controller.supports_scope())
        if want:
            self.spectrum.set_spectrum_enabled(True)
            if internal:
                self.spectrum.set_mode_text("")
                self.spectrum.set_sweep_mode(False)
                if not self._scope_active:
                    self.controller.scope_enable(self._span)
                    self._scope_active = True
                    self._scope_timer.start()
            elif self._use_audio_spectrum():
                # 无内置频谱：默认音频 FFT（实时、不动电台频率）
                self.spectrum.set_audio_band(True)
                self.spectrum.set_mode_text("音频频谱")
                self.spectrum.set_sweep_mode(False)
                self._scope_active = False
                self._scope_timer.stop()
                self.controller.stop_sweep(silent=True)
            else:
                self.spectrum.set_audio_band(False)
                self.spectrum.set_mode_text("S 表扫描")
                self.spectrum.set_sweep_mode(True)
                if not self._scope_active:
                    self._scope_active = True
                    self._scope_timer.stop()
                    self._start_sweep_once()
        else:
            self.spectrum.set_spectrum_enabled(False)
            self.spectrum.set_mode_text("")
            self.spectrum.set_sweep_mode(False)
            self.spectrum.set_audio_band(False)
            if self._scope_active:
                if internal:
                    self.controller.scope_disable()
                else:
                    self.controller.stop_sweep(silent=True)
                self._scope_active = False
            self._scope_timer.stop()

    def _start_sweep_once(self) -> None:
        """启动一次 S 表扫描；扫描结束后由定时器接着扫下一帧。"""
        if not (self._spectrum_on and self.controller.connected):
            return
        if self.controller.supports_scope():
            return
        if int(getattr(self.controller, "last_freq", 0) or 0) <= 0:
            # 刚连上时还没回读到频率：先不启动，等 _on_frequency 再试
            self._scope_active = False
            self.spectrum.set_mode_text("S 表扫描")
            return
        points = int(self._display_conf.get("sweep_points", 0) or 0)
        dwell = int(self._display_conf.get("sweep_dwell", 0) or 0)
        fast = bool(self._display_conf.get("sweep_fast", True))
        # 扫描中心只能用「用户最后一次主动设定的频率」：频率显示控件在
        # 扫描期间可能停留在某个被扫频点上，用它当中心会让频谱左右横跳。
        fallback = int(getattr(self.controller, "user_freq", 0)
                       or self.freq_display.frequency() or 0)
        # 会话级锁存：扫描期间到达的 VFO 回读不会改写它，中心恒定不漂。
        center = self._sweep_center.begin(fallback)
        points_arg = None if points <= 0 else points
        if not self.controller.start_sweep(self._span, points=points_arg, dwell_ms=dwell,
                                           fast=fast, center_hz=center):
            self._scope_active = False
            self._status("频谱不可用：无法启动 S 表扫描")
        else:
            # 频谱坐标跟上实际扫描中心/跨度（限幅后可能与请求值不同）
            try:
                self.spectrum.set_center_frequency(int(self.controller.sweep_center))
                self.spectrum.set_span(int(self.controller.sweep_span))
                self.spectrum.set_mode_text(
                    "S 表扫描 · %.0f kHz 带宽" % (self.controller.sweep_span / 1e3))
            except Exception:  # noqa: BLE001
                pass
            # 保持“扫描进行中”标记：扫描期间频率回读被忽略，避免重复启动
            self._scope_active = True

    def _on_sweep_state(self, running: bool) -> None:
        if running and not self.controller.supports_scope():
            ms = int(getattr(self.controller, "last_sweep_ms", lambda: 0)() or 0)
            if ms:
                self.spectrum.set_mode_text("S 表扫描 · 每帧 %.1fs" % (ms / 1000.0))
        if not running:
            # 扫描结束：解除显示屏蔽，并把频率复位到测试基准（540 kHz / 1 kHz 步进）
            self._scope_active = False
            self._sweep_center.end()      # 解锁：下次扫描重新取设定频率
            # 【不能逐帧复位】_on_sweep_state(False) 在每一帧扫描结束时都会
            # 触发；在这里下发 set_frequency/set_step 会让 UI 线程每帧都要处理
            # 一次电台指令 + 频率回读 + 设置写入 + 重绘，实测把界面卡死。
            # 只有「这次结束后不会再自动重扫」才是真正的收尾，那时才复位。
            will_restart = (self._spectrum_on and self.controller.connected
                            and not self.controller.supports_scope())
            if not will_restart:
                try:
                    self.freq_display.set_step(1000)
                    self.controller.set_frequency(540000)
                except Exception:  # noqa: BLE001
                    pass
        if not running and self._spectrum_on and self.controller.connected \
                and not self.controller.supports_scope():
            QTimer.singleShot(400, self._start_sweep_once)

    def _on_spectrum_mode(self, mode: str) -> None:
        text = {"internal": "内部频谱", "sweep": "S 表扫描", "off": ""}.get(mode, "")
        self.spectrum.set_mode_text(text)

    def _request_scope(self) -> None:
        # 内置频谱：按设定帧率持续请求；多发的请求只是几字节，电台会忽略多余的
        if not (self._scope_active and self.controller.connected and self.controller.supports_scope()):
            return
        self.controller.request_scope()

    # ---------------------------------------------------------------- 发射
    def _set_tx(self, on: bool) -> None:
        on = bool(on)
        if on == self._tx:
            return
        if not self.controller.connected:
            self._status("未连接电台，无法发射")
            return
        # 先更新界面（乐观），再交给控制器；迟到的回显由 _on_ptt 过滤
        self._ptt_want = on
        self._ptt_want_until = time.monotonic() + 0.8
        self._apply_tx_state(on)
        self.controller.set_ptt(on)

    # ---------------------------------------------------------------- 模式
    def _on_mode_selected(self, name: str) -> None:
        if not self.controller.connected:
            self._status("未连接电台，无法切换模式")
            return
        self.controller.set_mode(name, self.mode_panel.filter_no())

    def _on_filter_selected(self, no: int) -> None:
        if not self.controller.connected:
            self._status("未连接电台，无法切换滤波")
            return
        self.controller.set_mode(self.mode_panel.mode(), no)

    def _on_vfo_swap(self) -> None:
        if not self.controller.connected:
            self._status("未连接电台，无法切换 VFO")
            return
        self.controller.swap_vfo()
        self._status("已交换主/副 VFO")

    # ---------------------------------------------------------------- 功能键
    def _check_sweep_data(self) -> None:
        """扫描无数据时在频谱区给出明确提示（避免看起来像“显示坏了”）。"""
        if not self._spectrum_on:
            self._data_watch.stop()
            return
        if self._spectrum_source == "sdr":
            return
        if self._spectrum_source == "audio":
            return
        age = time.monotonic() - getattr(self, "_last_scope_frame", 0.0)
        if age > 4.0 and self.controller.connected:
            self.spectrum.set_mode_text("S 表扫描 · 无数据（检查 CI-V 15 02/波特率）")
        else:
            ms = int(getattr(self.controller, "last_sweep_ms", lambda: 0)() or 0)
            if ms:
                self.spectrum.set_mode_text("S 表扫描 · 每帧 %.1fs" % (ms / 1000.0))

    def _on_fn_comp(self, on: bool) -> None:
        self.controller.set_compressor(bool(on))
        self._status("压缩：%s" % ("开" if on else "关"))

    def _on_fn_monitor(self, on: bool) -> None:
        self.controller.set_monitor(bool(on))
        self._status("发射监听：%s" % ("开" if on else "关"))

    def _on_fn_vox(self, on: bool) -> None:
        self.controller.set_vox(bool(on))
        self._status("VOX：%s" % ("开" if on else "关"))

    def _on_fn_apf(self, on: bool) -> None:
        self.controller.set_apf(bool(on))
        self._status("APF：%s" % ("开" if on else "关"))

    def _on_fn_bkin(self, on: bool) -> None:
        self.controller.set_break_in(bool(on))
        self._status("BK-IN：%s" % ("开" if on else "关"))

    def _on_fn_tuner(self, state: int) -> None:
        self.controller.set_tuner(int(state))
        self._status("天调：%s" % ("自动调谐" if state == 2 else ("开" if state == 1 else "关")))

    def _on_memory_channel(self, freq: int, mode: str) -> None:
        if not self.controller.connected:
            self._status("未连接电台：请先连接或进入演示模式后再应用记忆频道")
            return
        self.controller.set_frequency(int(freq))
        self.controller.set_mode(str(mode), self.mode_panel.filter_no())
        ch = None
        try:
            ch = self.memory_list.find_channel(int(freq), str(mode))
        except Exception:  # noqa: BLE001
            ch = None
        if ch is not None:
            try:
                tone = float(getattr(ch, "tone_hz", 0.0) or 0.0)
                self.controller.set_tone(tone, tone > 0)
                off = int(getattr(ch, "offset_hz", 0) or 0)
                self.controller.set_split(bool(off), off)
            except Exception:  # noqa: BLE001
                pass
        self._status("已应用记忆频道：%s %s" % (format_frequency(int(freq)), mode))

    # ---------------------------------------------------------------- 连接
    def open_connect_dialog(self) -> None:
        dlg = ConnectDialog(self.controller, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        self._apply_model_key(dlg.model_key)
        if dlg.connection_mode == "demo":
            self.start_demo_mode()
        elif dlg.connection_mode == "tunnel":
            self._status("正在连接透传 %s %s:%d …"
                         % (dlg.tunnel_proto.upper(), dlg.tunnel_host, dlg.tunnel_port))
            ok = self.controller.open_tunnel(dlg.tunnel_host, dlg.tunnel_port, dlg.tunnel_proto)
            if not ok:
                QMessageBox.critical(
                    self, "透传连接失败",
                    "无法连接透传服务器 %s:%d（%s）。\n\n请检查：\n"
                    "  · 串口服务器已上电、IP/端口正确；\n"
                    "  · 设备工作在“透明传输 / TCP Server”模式；\n"
                    "  · 该端口没有被别的程序占用。"
                    % (dlg.tunnel_host, dlg.tunnel_port, dlg.tunnel_proto.upper()))
                self._status("透传连接失败")
            else:
                self._status("透传已连接：%s:%d · 型号 %s"
                             % (dlg.tunnel_host, dlg.tunnel_port, self._detected_summary()))
        elif dlg.connection_mode == "serial":
            auto = int(dlg.baud or 0) <= 0
            if auto:
                self._status("正在打开串口 %s（自动识别波特率与型号）…" % dlg.serial_port)
            else:
                self._status("正在打开串口 %s @ %d …" % (dlg.serial_port, dlg.baud))
            ok = self.controller.open_serial(dlg.serial_port, dlg.baud)
            if not ok:
                QMessageBox.critical(
                    self, "串口连接失败",
                    "无法打开串口 %s。\n\n请检查：\n"
                    "  · 设备已插好、端口号正确；\n"
                    "  · 端口没有被其他程序占用；\n"
                    "  · 电台 CI-V 地址与所选型号一致（或改用“自动识别”）。"
                    % dlg.serial_port)
                self._status("串口连接失败")
            else:
                self._status("串口已连接：%s · 型号 %s"
                             % (dlg.serial_port, self._detected_summary()))
        else:
            self._status("正在连接 %s:%d …" % (dlg.host, dlg.port))
            self.controller.open_lan(dlg.host, dlg.port, dlg.user, dlg.password, dlg.model_key)

    def _detected_summary(self) -> str:
        """把 controller 最近一次的识别结果拼成“型号（CI-V 0xXX）”。"""
        spec = self.controller.model
        name = spec.name if spec is not None else "未识别型号"
        detected_name, detected_addr = getattr(self.controller, "last_detected", ("", 0))
        if detected_name:
            name = str(detected_name)
        addr = int(detected_addr or (spec.civ_addr if spec is not None else 0))
        return "%s（CI-V 0x%02X）" % (name, addr)

    def start_demo_mode(self) -> None:
        self._apply_model_key(self.model_key_for_current())
        self._status("正在启动离线演示（本机模拟电台）…")
        if not self.controller.open_demo():
            QMessageBox.warning(self, "演示模式", "无法启动演示模式。")
            self._status("演示模式启动失败")

    def disconnect_radio(self) -> None:
        if self._tx:
            self.controller.set_ptt(False)
        self.controller.close()
        self._stop_rx_audio()
        self._end_tx_audio()
        self._scope_timer.stop()
        self._scope_active = False
        self.spectrum.set_spectrum_enabled(False)
        self.spectrum.clear()
        self._on_connected(False)

    def _apply_model_key(self, key: str) -> None:
        if not key:
            return
        self.controller.set_model(key)
        spec = self.controller.model
        self.mode_panel.set_model(spec)
        self.control_bar.set_model(spec)
        self.band_panel.set_model(spec)
        try:
            self.function_panel.set_capabilities(spec)
        except Exception:  # noqa: BLE001
            pass
        self.s_meter.set_model(spec)
        self._sync_meter_kinds(spec)
        self._update_model_labels(spec)
        self._span = self._nearest_span(self._span)
        self.spectrum.set_span(self._span)
        if self._settings_dialog is not None:
            self._settings_dialog.refresh_model()

    def model_key_for_current(self) -> str:
        spec = self.controller.model
        return getattr(spec, "key", "") if spec is not None else ""

    def choose_model(self) -> None:
        specs = self.model_db.all()
        if not specs:
            return
        items = ["%s（CI-V 0x%02X）" % (s.name, s.civ_addr) for s in specs]
        current = self.model_key_for_current()
        index = 0
        for i, s in enumerate(specs):
            if s.key == current:
                index = i
                break
        item, ok = QInputDialog.getItem(self, "选择电台型号", "型号：", items, index, False)
        if not ok:
            return
        chosen = specs[items.index(item)]
        self._apply_model_key(chosen.key)
        self._status("已切换型号：%s（CI-V 0x%02X）" % (chosen.name, chosen.civ_addr))

    # ---------------------------------------------------------------- 设置
    # ------------------------------------------------------------ 录音 / 回放
    def start_recording(self) -> None:
        if self._recorder.recording:
            self._status("已经在录音了")
            return
        try:
            path = self._recorder.start()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "录音失败", "无法创建录音文件：%s" % exc)
            return
        self.act_rec_stop.setEnabled(True)
        self.act_rec_start.setEnabled(False)
        self._status("开始录音：%s" % path)

    def stop_recording(self) -> None:
        if not self._recorder.recording:
            return
        path, seconds = self._recorder.stop()
        self._last_recording = path
        self.act_rec_stop.setEnabled(False)
        self.act_rec_start.setEnabled(True)
        self.act_rec_play.setEnabled(bool(path) and os.path.isfile(path))
        self._status("录音结束：%s（%.1f 秒）" % (path, seconds))

    def play_recording(self) -> None:
        path = self._last_recording
        if not path or not os.path.isfile(path):
            QMessageBox.information(self, "回放", "还没有录音，先点“开始录音”。")
            return
        if self._audio is None and not self._ensure_audio():
            self._status("没有可用的播放设备，无法回放")
            return
        try:
            seconds = self._player.load(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "回放失败", "无法读取录音：%s" % exc)
            return
        self._play_timer.start()
        self._status("正在回放 %s（%.1f 秒）" % (os.path.basename(path), seconds))

    def _pump_playback(self) -> None:
        if not self._player.playing:
            self._play_timer.stop()
            return
        chunk = self._player.next_chunk()
        if chunk and self._audio is not None:
            try:
                self._audio.feed_rx(chunk)
            except Exception:  # noqa: BLE001
                pass

    def open_recording_folder(self) -> None:
        from ..core.recorder import default_dir as _rec_dir
        path = os.path.dirname(self._last_recording) if self._last_recording else _rec_dir()
        try:
            os.startfile(path)
        except Exception:  # noqa: BLE001
            self._status("录音目录：%s" % path)

    # ------------------------------------------------------------ CW 键控
    def open_cw_dialog(self) -> None:
        if not self.controller.connected:
            self._status("请先连接电台")
            return
        if self._cw_dialog is None:
            self._cw_dialog = CwKeyerDialog(self, speed=int(self._settings.value("cw/speed", 20)),
                                            break_in=bool(self._settings.value("cw/break_in", False)))
            self._cw_dialog.sendRequested.connect(self.controller.send_cw)
            self._cw_dialog.speedChanged.connect(self._on_cw_speed)
            self._cw_dialog.breakInChanged.connect(self.controller.set_break_in)
        self._cw_dialog.show()
        self._cw_dialog.raise_()
        self._cw_dialog.activateWindow()

    def _on_cw_speed(self, wpm: int) -> None:
        self._settings.setValue("cw/speed", int(wpm))
        self.controller.set_keyer_speed(int(wpm))

    def open_settings_dialog(self, tab: int = 0) -> None:
        if self._settings_dialog is None:
            dlg = SettingsDialog(self.controller, self, start_tab=tab)
            dlg.applied.connect(self._on_settings_applied)
            dlg.serverStatus.connect(self._status)
            self._settings_dialog = dlg
        else:
            self._settings_dialog.refresh_model()
            self._settings_dialog.tabs.setCurrentIndex(max(0, min(2, int(tab))))
        self._settings_dialog.exec_()
        # 关闭后同步一次显示/音频设置（用户可能点“应用”后直接关窗）
        self._on_settings_applied()

    def _on_settings_applied(self) -> None:
        if self._settings_dialog is None:
            return
        audio = self._settings_dialog.audio_settings()
        display = self._settings_dialog.display_settings()
        self._apply_audio_settings(audio)
        self._apply_display_settings(display)

    def _apply_audio_settings(self, conf: dict) -> None:
        old = dict(self._audio_conf)
        self._audio_conf = dict(conf)
        if self._audio is not None:
            try:
                self._audio.set_tx_compressor(bool(conf.get("mic_comp", False)))
            except Exception:  # noqa: BLE001
                pass
            try:
                self._audio.set_volume(int(conf.get("volume", 80)) / 100.0)
            except Exception:  # noqa: BLE001
                pass
        if not conf.get("enabled"):
            self._stop_rx_audio()
            self._end_tx_audio()
            return
        if not self.controller.connected:
            return
        # 设备或音量变化后重启接收音频
        if (old.get("output") != conf.get("output")
                or old.get("volume") != conf.get("volume")
                or not old.get("enabled")):
            self._start_rx_audio()

    def _apply_display_settings(self, conf: dict) -> None:
        try:
            mode = str(self._settings.value("ui/mode", "dark"))
            if mode != theme.mode():
                self._set_theme(mode, save=False)
        except Exception:  # noqa: BLE001
            pass
        self.spectrum.set_waterfall_style(bool(conf.get("waterfall_dark", True)))
        self.spectrum.set_colormap(str(conf.get("palette", "Classic")))
        self.spectrum.set_auto_range(bool(conf.get("auto_range", False)))
        self.spectrum.set_range(float(conf.get("min_db", -100)), float(conf.get("max_db", -20)))
        self.spectrum.set_smoothing_alpha(float(conf.get("smooth_alpha", 0.0) or 0.0))
        self.spectrum.set_waterfall_rate(float(conf.get("wf_rate", 20) or 20))
        self.spectrum.set_amp_scale(float(conf.get("amp_scale", 1.0)))
        self.spectrum.set_level_offset(float(conf.get("level_db", 0)))
        self.spectrum.set_gamma(float(conf.get("gamma", 1.0)))
        self.spectrum.set_brightness(float(conf.get("brightness", 1.0)))
        self.spectrum.set_peak_hold(bool(conf.get("peak", False)))
        self.spectrum.set_average(int(conf.get("avg", 1) or 1))
        self.spectrum.set_smoothing(bool(conf.get("sweep_smooth", True)))
        self.spectrum.set_ref_level(int(conf.get("ref_db", -20) or -20))
        self.spectrum.set_sdr_mode(bool(conf.get("sdr_mode", True)))
        fps = int(conf.get("scope_fps", 15) or 15)
        self._scope_interval = int(1000 / max(3, min(30, fps)))
        self._scope_timer.setInterval(self._scope_interval)
        span = self._nearest_span(int(conf.get("span", 50000)))
        if span != self._span:
            self._span = span
            self.spectrum.set_span(span)
            if self._scope_active:
                self.controller.scope_enable(span)
        self._spectrum_on = bool(conf.get("spectrum", True))
        self.act_spectrum.blockSignals(True)
        self.act_spectrum.setChecked(self._spectrum_on)
        self.act_spectrum.blockSignals(False)
        self._apply_spectrum_state()

    def _set_theme(self, mode: str, save: bool = True) -> None:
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

    def _reapply_theme(self) -> None:
        app = QApplication.instance()
        if app is not None:
            theme.apply_theme(app)
        self._status("已应用深色主题")

    # ---------------------------------------------------------------- 帮助
    def show_help(self) -> None:
        QMessageBox.information(
            self,
            "使用说明",
            "艾可慕远程台 IcomRemote 中文版\n\n"
            "一、连接电台\n"
            "  · 网络连接：填入电台 IP，控制端口默认 UDP 50001\n"
            "  · 串口直连：选择串口与波特率（CI-V 地址需与型号一致）\n"
            "  · 演示模式：本机模拟电台，无需任何硬件\n\n"
            "二、操作\n"
            "  · 频率：鼠标滚轮或 ↑↓ 按步进调谐，←→ 为 10 倍步进\n"
            "  · 模式：点击模式按钮；滤波 FIL1~FIL3；SPLIT 开关\n"
            "  · 记忆频道：双击应用，右键新增 / 编辑 / 删除\n"
            "  · PTT：按住按钮或按住空格键发射，松开结束\n"
            "  · 频谱：工具栏「频谱」按钮开启，频谱跨度在设置中调整\n\n"
            "三、快捷键\n"
            "  F11 全屏　空格 发射　↑↓ 调频　←→ 10 倍步进\n"
            "  Ctrl+1~9 切换模式　Ctrl+K 连接　Ctrl+D 断开\n"
            "  Ctrl+Shift+S 频谱开关　F1 本帮助\n\n"
            "四、说明\n"
            "  本软件为协议协议核对重写版本，不含任何注册/授权校验，仅供个人自用。",
            QMessageBox.Ok,
        )

    def show_about(self) -> None:
        dlg = AboutDialog(self)
        dlg.exec_()

    # ---------------------------------------------------------------- 全屏
    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.act_fullscreen.setText("全屏")
        else:
            self.showFullScreen()
            self.act_fullscreen.setText("退出全屏")

    # ================================================================ 键盘
    def eventFilter(self, obj, event):  # noqa: N802
        etype = event.type()
        if etype not in (QEvent.KeyPress, QEvent.KeyRelease):
            return super().eventFilter(obj, event)

        focus = QApplication.focusWidget()
        key = event.key()

        # F11 全屏：任何焦点下都生效（文本输入除外仍可用）
        if etype == QEvent.KeyPress and key == Qt.Key_F11:
            self.toggle_fullscreen()
            return True

        # 空格发射
        if key == Qt.Key_Space and not _is_text_input(focus) and not _uses_space(focus):
            if etype == QEvent.KeyPress:
                if not event.isAutoRepeat() and not self._tx:
                    self._set_tx(True)
                return True
            if not event.isAutoRepeat():
                self._set_tx(False)
            return True

        # Ctrl+1~9 切换模式
        if etype == QEvent.KeyPress and (event.modifiers() & Qt.ControlModifier):
            bottom = int(Qt.Key_1)
            if bottom <= key <= bottom + 8:
                index = key - bottom
                if 0 <= index < len(MODE_LIST):
                    self._activate_mode(MODE_LIST[index][0])
                return True

        return super().eventFilter(obj, event)

    def _activate_mode(self, name: str) -> None:
        if not self.controller.connected:
            self._status("未连接电台，无法切换模式")
            return
        spec = self.controller.model
        code = next((c for n, c in MODE_LIST if n == name), None)
        if spec is not None and code is not None and code not in spec.modes:
            self._status("当前型号 %s 不支持 %s 模式" % (spec.name, name))
            return
        self.controller.set_mode(name, self.mode_panel.filter_no())

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        if key == Qt.Key_F11:
            self.toggle_fullscreen()
            return
        if key in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right):
            self._tune_by_arrows(key)
            return
        if key == Qt.Key_Space and not _is_text_input(QApplication.focusWidget()):
            if not event.isAutoRepeat() and not self._tx:
                self._set_tx(True)
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            if self._tx:
                self._set_tx(False)
            return
        super().keyReleaseEvent(event)

    def _tune_by_arrows(self, key) -> None:
        if not self.controller.connected:
            return
        if key == Qt.Key_Up:
            self.freq_display.nudge(1)
        elif key == Qt.Key_Down:
            self.freq_display.nudge(-1)
        elif key == Qt.Key_Right:
            self.freq_display.nudge(1, 10)
        else:
            self.freq_display.nudge(-1, 10)

    # ================================================================ 关闭
    def closeEvent(self, event):  # noqa: N802
        try:
            if self._recorder.recording:
                self._recorder.stop()
            self._play_timer.stop()
            self._player.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._scope_timer.stop()
            self._clock_timer.stop()
            if self._tx:
                self.controller.set_ptt(False)
            self._stop_rx_audio()
            self._end_tx_audio()
            if self._settings_dialog is not None:
                try:
                    self._settings_dialog.stop_server()
                except Exception:  # noqa: BLE001
                    pass
            self._save_window_state()
            self.controller.close()
        finally:
            super().closeEvent(event)