# -*- coding: utf-8 -*-
"""CW 键控器（对应兼容实现 View → CW Keyer）。"""
from __future__ import annotations

from typing import List

from PyQt5.QtCore import QSettings, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
)

from .. import theme

QUICK = ["CQ CQ CQ DE", "599", "TU 73", "QRL?", "AGN?", "QRZ?"]


class CwKeyerDialog(QDialog):
    """发送 CW 文本、设置键速与 BK-IN。"""

    sendRequested = pyqtSignal(str)
    speedChanged = pyqtSignal(int)
    breakInChanged = pyqtSignal(bool)

    def __init__(self, parent=None, speed: int = 20, break_in: bool = False):
        super().__init__(parent)
        self.setWindowTitle("CW 键控器")
        self.setMinimumWidth(420)
        self._speed = int(speed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        lay.addWidget(QLabel("要发送的报文（英文字母/数字/常用符号，最长 30 字符）："))
        row = QHBoxLayout()
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("例如：CQ CQ DE BG8TGT K")
        self.edit.returnPressed.connect(self._send)
        row.addWidget(self.edit, 1)
        self.btn_send = QPushButton("发送")
        self.btn_send.setProperty("class", "accent")
        self.btn_send.clicked.connect(self._send)
        row.addWidget(self.btn_send)
        lay.addLayout(row)

        # ---- 记忆报文（可编辑、持久化，对应兼容实现 CW Memory Keyer） ----
        mem_box = QVBoxLayout()
        mem_box.addWidget(QLabel("记忆报文（可编辑，点“发”直接发送；最长 30 字符）："))
        self._mem_edits: List[QLineEdit] = []
        for i in range(4):
            row = QHBoxLayout()
            row.addWidget(QLabel("F%d" % (i + 1)))
            edit = QLineEdit()
            edit.setPlaceholderText("空")
            row.addWidget(edit, 1)
            btn = QPushButton("发")
            btn.setProperty("class", "small")
            btn.clicked.connect(lambda _=False, e=edit: self.sendRequested.emit(e.text()))
            row.addWidget(btn)
            mem_box.addLayout(row)
            self._mem_edits.append(edit)
        lay.addLayout(mem_box)
        self._load_memories()

        quick = QHBoxLayout()
        quick.addWidget(QLabel("快捷："))
        for text in QUICK:
            b = QPushButton(text)
            b.setProperty("class", "small")
            b.clicked.connect(lambda _=False, t=text: self.edit.setText(t))
            quick.addWidget(b)
        quick.addStretch(1)
        lay.addLayout(quick)

        srow = QHBoxLayout()
        srow.addWidget(QLabel("键速"))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(5, 45)
        self.slider.setValue(self._speed)
        self.slider.valueChanged.connect(self._on_speed)
        srow.addWidget(self.slider, 1)
        self.lbl_speed = QLabel("%d WPM" % self._speed)
        self.lbl_speed.setMinimumWidth(64)
        srow.addWidget(self.lbl_speed)
        lay.addLayout(srow)

        self.chk_break_in = QCheckBox("BK-IN 插入发送（半插入，CW 发送时自动切换收/发）")
        self.chk_break_in.setChecked(bool(break_in))
        self.chk_break_in.toggled.connect(self.breakInChanged.emit)
        lay.addWidget(self.chk_break_in)

        tip = QLabel("提示：CW 发送由电台内部完成，电脑只负责下发报文；"
                     "实际发报速度与音调由电台菜单决定，此处键速用于同步显示。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: %s; font-size: 9pt;" % theme.TEXT_DIM)
        lay.addWidget(tip)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        close = QPushButton("关闭")
        close.clicked.connect(self.accept)
        bottom.addWidget(close)
        lay.addLayout(bottom)

    # ---- 交互 ----
    def accept(self) -> None:
        self._save_memories()
        super().accept()

    def reject(self) -> None:
        self._save_memories()
        super().reject()

    def closeEvent(self, event):  # noqa: N802
        self._save_memories()
        super().closeEvent(event)

    def _load_memories(self) -> None:
        settings = QSettings("IcomRemote", "IcomRemote")
        for i, edit in enumerate(self._mem_edits):
            edit.setText(str(settings.value("cw/mem%d" % (i + 1), "") or ""))

    def _save_memories(self) -> None:
        settings = QSettings("IcomRemote", "IcomRemote")
        for i, edit in enumerate(self._mem_edits):
            settings.setValue("cw/mem%d" % (i + 1), edit.text().strip()[:30])
        settings.sync()

    def _send(self) -> None:
        text = self.edit.text().strip()
        if text:
            self.sendRequested.emit(text)

    def _on_speed(self, value: int) -> None:
        self._speed = int(value)
        self.lbl_speed.setText("%d WPM" % self._speed)
        self.speedChanged.emit(self._speed)

    def speed(self) -> int:
        return self._speed
