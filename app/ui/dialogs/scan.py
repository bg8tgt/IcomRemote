# -*- coding: utf-8 -*-
"""频率扫描（参考 SDR# FrequencyScanner：范围 + 步进 + 阈值 + 命中即停）。"""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from .. import theme
from ..widgets.memory_list import format_frequency


class ScanDialog(QDialog):
    def __init__(self, controller, parent=None, center_hz: int = 0, span_hz: int = 100_000):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("频率扫描")
        self.setMinimumWidth(430)

        lo = max(10_000, int(center_hz) - int(span_hz) // 2) if center_hz else 7_000_000
        hi = lo + 200_000

        self.spin_lo = QDoubleSpinBox()
        self.spin_lo.setDecimals(4)
        self.spin_lo.setRange(0.01, 1300.0)
        self.spin_lo.setSuffix(" MHz")
        self.spin_lo.setValue(lo / 1e6)
        self.spin_hi = QDoubleSpinBox()
        self.spin_hi.setDecimals(4)
        self.spin_hi.setRange(0.01, 1300.0)
        self.spin_hi.setSuffix(" MHz")
        self.spin_hi.setValue(hi / 1e6)

        self.cmb_step = QComboBox()
        for step, label in ((100, "100 Hz"), (500, "500 Hz"), (1000, "1 kHz"),
                            (2500, "2.5 kHz"), (5000, "5 kHz"), (12500, "12.5 kHz"),
                            (25000, "25 kHz")):
            self.cmb_step.addItem(label, step)

        self.spin_threshold = QSpinBox()
        self.spin_threshold.setRange(5, 95)
        self.spin_threshold.setValue(35)
        self.spin_threshold.setSuffix(" %")
        self.spin_threshold.setToolTip("S 表超过该百分比就判定为“有信号”并停下")

        self.spin_dwell = QSpinBox()
        self.spin_dwell.setRange(0, 500)
        self.spin_dwell.setValue(60)
        self.spin_dwell.setSuffix(" ms")

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("起始频率", self.spin_lo)
        form.addRow("结束频率", self.spin_hi)
        form.addRow("步进", self.cmb_step)
        form.addRow("触发阈值", self.spin_threshold)
        form.addRow("每点停留", self.spin_dwell)

        self.lbl_state = QLabel("未在扫描")
        self.lbl_state.setWordWrap(True)
        self.lbl_state.setStyleSheet("color: %s;" % theme.TEXT_DIM)

        row = QHBoxLayout()
        self.btn_start = QPushButton("开始扫描")
        self.btn_start.setProperty("class", "accent")
        self.btn_start.clicked.connect(self._start)
        self.btn_stop = QPushButton("停止")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._stop)
        self.btn_resume = QPushButton("继续")
        self.btn_resume.setEnabled(False)
        self.btn_resume.clicked.connect(self._resume)
        row.addWidget(self.btn_start)
        row.addWidget(self.btn_stop)
        row.addWidget(self.btn_resume)
        row.addStretch(1)

        tip = QLabel("扫描时频率会在区间内移动；命中后停在信号上，点“继续”从下一个点接着扫。")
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
            controller.scanFound.connect(self._on_found)
            controller.scanStateChanged.connect(self._on_state)
            controller.scanMoved.connect(self._on_move)
        except Exception:  # noqa: BLE001
            pass

    def _range(self):
        lo = int(round(self.spin_lo.value() * 1e6))
        hi = int(round(self.spin_hi.value() * 1e6))
        if hi < lo:
            lo, hi = hi, lo
        return lo, hi

    def _start(self) -> None:
        lo, hi = self._range()
        ok = self.controller.start_scan(
            lo, hi, int(self.cmb_step.currentData() or 1000),
            int(self.spin_threshold.value()), int(self.spin_dwell.value()))
        if ok:
            self.btn_stop.setEnabled(True)
            self.btn_start.setEnabled(False)
            self.lbl_state.setText("扫描中：%s ~ %s，步进 %s"
                                   % (format_frequency(lo), format_frequency(hi),
                                      self.cmb_step.currentText()))

    def _stop(self) -> None:
        self.controller.stop_scan()
        self.btn_stop.setEnabled(False)
        self.btn_start.setEnabled(True)
        self.btn_resume.setEnabled(False)
        self.lbl_state.setText("已停止")

    def _resume(self) -> None:
        self.controller.resume_scan()
        self.btn_resume.setEnabled(False)
        self.lbl_state.setText("继续扫描…")

    def _on_found(self, hz: int, raw: int) -> None:
        self.btn_resume.setEnabled(True)
        self.lbl_state.setText("命中信号：%s（S 表 %d / 16383）——点“继续”接着扫"
                               % (format_frequency(hz), int(raw)))

    def _on_state(self, on: bool) -> None:
        if not on:
            self.btn_stop.setEnabled(False)
            self.btn_start.setEnabled(True)

    def _on_move(self, hz: int) -> None:
        if not self.btn_stop.isEnabled():
            return
        self.lbl_state.setText("扫描中：%s" % format_frequency(hz))
