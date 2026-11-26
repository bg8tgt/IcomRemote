# -*- coding: utf-8 -*-
"""SDR 设备（对应 SoapySDR 的 Device 配置：驱动/采样率/中心频率/增益）。"""
from __future__ import annotations

from PyQt5.QtCore import QSettings, Qt
from PyQt5.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from .. import theme
from ...core import sdr as sdr_mod


class SdrDialog(QDialog):
    def __init__(self, parent, controller, settings: QSettings):
        super().__init__(parent)
        self.controller = controller
        self.settings = settings
        self.setWindowTitle("SDR 设备")
        self.setMinimumWidth(440)

        self.cmb_dev = QComboBox()
        for info in sdr_mod.enumerate_devices():
            self.cmb_dev.addItem(info.label, info.driver)
        self.edit_host = QLineEdit(str(settings.value("sdr/host", "127.0.0.1")))
        self.spin_port = QSpinBox()
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(int(settings.value("sdr/port", 1234) or 1234))
        self.cmb_rate = QComboBox()
        for rate in (1_024_000, 2_048_000, 2_400_000, 2_560_000, 3_200_000):
            self.cmb_rate.addItem("%.3f MS/s" % (rate / 1e6), rate)
        idx = self.cmb_rate.findData(int(settings.value("sdr/rate", 2_400_000) or 2_400_000))
        self.cmb_rate.setCurrentIndex(max(0, idx))
        self.spin_center = QDoubleSpinBox()
        self.spin_center.setDecimals(4)
        self.spin_center.setRange(0.01, 1750.0)
        self.spin_center.setSuffix(" MHz")
        self.spin_center.setValue(int(settings.value("sdr/center", 100_000_000)) / 1e6)
        self.spin_gain = QDoubleSpinBox()
        self.spin_gain.setRange(0, 50)
        self.spin_gain.setValue(float(settings.value("sdr/gain", 20.0) or 20.0))
        self.spin_gain.setSuffix(" dB")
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
        self.spin_ppm.setValue(int(settings.value("sdr/ppm", 0) or 0))

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("设备", self.cmb_dev)
        form.addRow("地址（rtl_tcp）", self.edit_host)
        form.addRow("端口", self.spin_port)
        form.addRow("采样率", self.cmb_rate)
        form.addRow("中心频率", self.spin_center)
        form.addRow("增益", self.spin_gain)
        form.addRow("上变频器偏移", self.spin_offset)
        form.addRow("低频接收", self.cmb_direct)
        form.addRow("频率校正", self.spin_ppm)

        self.lbl_state = QLabel("未启动")
        self.lbl_state.setWordWrap(True)
        self.lbl_state.setStyleSheet("color: %s;" % theme.TEXT_DIM)

        row = QHBoxLayout()
        self.btn_start = QPushButton("启动 SDR")
        self.btn_start.setProperty("class", "accent")
        self.btn_start.clicked.connect(self._start)
        self.btn_stop = QPushButton("停止")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._stop)
        row.addWidget(self.btn_start)
        row.addWidget(self.btn_stop)
        row.addStretch(1)

        tip = QLabel(
            "低频（<24 MHz，如 540 kHz 中波）：需选“直接采样 Q”，或填入上变频器偏移（如 125 MHz）。\n"
            "用法：先运行 rtl_tcp.exe（RTL-SDR 驱动包内），默认监听 127.0.0.1:1234，"
            "再在这里点“启动 SDR”。频谱直接来自 SDR 硬件，带宽 = 采样率（如 2.4 MHz），"
            "与电台频率无关，可作为电台的宽带频谱参考。"
        )
        tip.setWordWrap(True)
        tip.setObjectName("hint")
        tip.setStyleSheet("color: %s; font-size: 8pt;" % theme.TEXT_FAINT)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("关闭")
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(10)
        lay.addLayout(form)
        lay.addLayout(row)
        lay.addWidget(self.lbl_state)
        lay.addWidget(tip)
        lay.addWidget(buttons)

        try:
            controller.sdrError.connect(self.lbl_state.setText)
            controller.sdrStateChanged.connect(self._on_state)
        except Exception:  # noqa: BLE001
            pass

    def _start(self) -> None:
        self._save()
        ok = self.controller.start_sdr(
            self.edit_host.text().strip() or "127.0.0.1",
            int(self.spin_port.value()),
            int(self.cmb_rate.currentData() or 2_400_000),
            int(round(self.spin_center.value() * 1e6)),
            float(self.spin_gain.value()),
            int(round(self.spin_offset.value() * 1e6)),
            int(self.cmb_direct.currentData() or 0),
            int(self.spin_ppm.value()))
        self.btn_start.setEnabled(not ok)
        self.btn_stop.setEnabled(ok)
        self.lbl_state.setText("已启动" if ok else "启动失败")

    def _stop(self) -> None:
        self.controller.stop_sdr()
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.lbl_state.setText("已停止")

    def _on_state(self, on: bool) -> None:
        if not on:
            self.btn_start.setEnabled(True)
            self.btn_stop.setEnabled(False)

    def _save(self) -> None:
        s = self.settings
        s.setValue("sdr/host", self.edit_host.text().strip())
        s.setValue("sdr/port", int(self.spin_port.value()))
        s.setValue("sdr/rate", int(self.cmb_rate.currentData() or 2_400_000))
        s.setValue("sdr/center", int(round(self.spin_center.value() * 1e6)))
        s.setValue("sdr/gain", float(self.spin_gain.value()))
        s.setValue("sdr/offset_mhz", float(self.spin_offset.value()))
        s.setValue("sdr/direct", int(self.cmb_direct.currentData() or 0))
        s.setValue("sdr/ppm", int(self.spin_ppm.value()))
        s.sync()
