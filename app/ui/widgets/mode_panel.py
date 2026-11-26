# -*- coding: utf-8 -*-
"""模式面板：模式按钮组 + 滤波 + SPLIT / A/B。

按钮可用性完全由 ModelSpec 决定：
  * ModelSpec.modes 决定哪些模式可用；
  * ModelSpec.filters 决定 FIL1..3；
  * commands[2] 是否存在决定 SPLIT；
  * is_dual 决定是否允许 A/B 切换。
"""

from __future__ import annotations

from typing import Dict

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

# 顺序：LSB USB CW CW-R AM FM RTTY DV PSK
MODES = [
    ("LSB", 0x00),
    ("USB", 0x01),
    ("CW", 0x03),
    ("CW-R", 0x07),
    ("AM", 0x02),
    ("FM", 0x05),
    ("RTTY", 0x04),
    ("DV", 0x17),
    ("PSK", 0x11),
]


class ModePanel(QWidget):
    """模式、滤波与收发分离控制。"""

    modeSelected = pyqtSignal(str)
    filterSelected = pyqtSignal(int)
    splitToggled = pyqtSignal(bool)
    vfoToggled = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._model = None
        self._connected = False
        self._buttons: Dict[str, QPushButton] = {}
        self._filter_buttons: Dict[int, QPushButton] = {}
        self._mode = "USB"
        self._filter = 1

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        grid = QGridLayout()
        grid.setSpacing(4)
        for index, (name, _code) in enumerate(MODES):
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setMinimumHeight(26)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.clicked.connect(lambda _checked=False, n=name: self._on_mode_clicked(n))
            self._group.addButton(btn)
            grid.addWidget(btn, index // 3, index % 3)
            self._buttons[name] = btn

        # 滤波
        fil_layout = QHBoxLayout()
        fil_layout.setSpacing(4)
        for no in (1, 2, 3):
            btn = QPushButton("FIL%d" % no)
            btn.setCheckable(True)
            btn.setMinimumHeight(24)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.clicked.connect(lambda _checked=False, n=no: self._on_filter_clicked(n))
            self._filter_buttons[no] = btn
            fil_layout.addWidget(btn, 1)

        # SPLIT / A-B
        self.btn_split = QPushButton("SPLIT")
        self.btn_split.setCheckable(True)
        self.btn_split.setMinimumHeight(24)
        self.btn_split.setFocusPolicy(Qt.NoFocus)
        self.btn_split.setToolTip("收发分离（发射频率 = 接收频率 + 频差）")
        self.btn_split.toggled.connect(self.splitToggled.emit)

        self.btn_ab = QPushButton("A/B")
        self.btn_ab.setMinimumHeight(24)
        self.btn_ab.setFocusPolicy(Qt.NoFocus)
        self.btn_ab.setToolTip("切换 VFO A / VFO B")
        self.btn_ab.clicked.connect(self.vfoToggled.emit)

        ab_layout = QHBoxLayout()
        ab_layout.setSpacing(4)
        ab_layout.addWidget(self.btn_split, 1)
        ab_layout.addWidget(self.btn_ab, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(grid)
        layout.addLayout(fil_layout)
        layout.addLayout(ab_layout)

        self.set_mode("USB", 1)
        self._apply_enabled()

    # ------------------------------------------------------------ 对外接口
    def set_model(self, spec) -> None:
        self._model = spec
        self._apply_enabled()

    def set_connected(self, connected: bool) -> None:
        self._connected = bool(connected)
        self._apply_enabled()

    def set_mode(self, name: str, filter_no: int = 1) -> None:
        name = str(name or "").upper()
        # 兼容别名
        alias = {"SSB": "USB", "SSB-D": "USB", "D-STAR": "DV", "RTTY-R": "RTTY", "PSK-R": "PSK"}
        name = alias.get(name, name)
        if name in self._buttons:
            self._mode = name
            for n, btn in self._buttons.items():
                btn.blockSignals(True)
                btn.setChecked(n == name)
                btn.blockSignals(False)
        if filter_no in self._filter_buttons:
            self._filter = int(filter_no)
            for no, btn in self._filter_buttons.items():
                btn.blockSignals(True)
                btn.setChecked(no == self._filter)
                btn.blockSignals(False)

    def set_split(self, on: bool) -> None:
        self.btn_split.blockSignals(True)
        self.btn_split.setChecked(bool(on))
        self.btn_split.blockSignals(False)

    def mode(self) -> str:
        return self._mode

    def filter_no(self) -> int:
        return self._filter

    def set_vfo_text(self, text: str = "A/B") -> None:
        self.btn_ab.setText(text)

    # ------------------------------------------------------------ 内部
    def _on_mode_clicked(self, name: str) -> None:
        self._mode = name
        self.modeSelected.emit(name)

    def _on_filter_clicked(self, no: int) -> None:
        self._filter = int(no)
        self.filterSelected.emit(int(no))

    def _apply_enabled(self) -> None:
        spec = self._model
        supported_modes = set(getattr(spec, "modes", []) or []) if spec else set()
        supported_filters = set(getattr(spec, "filters", []) or [1, 2, 3]) if spec else {1, 2, 3}
        for name, code in MODES:
            btn = self._buttons[name]
            ok = bool(self._connected and spec and code in supported_modes)
            btn.setEnabled(ok)
            if spec and code not in supported_modes:
                btn.setToolTip("当前型号 %s 不支持 %s 模式" % (spec.name, name))
            elif not self._connected:
                btn.setToolTip("未连接电台")
            else:
                btn.setToolTip("%s 模式（快捷键 Ctrl+%d）" % (name, MODES.index((name, code)) + 1))

        for no, btn in self._filter_buttons.items():
            ok = bool(self._connected and no in supported_filters)
            btn.setEnabled(ok)
            btn.setToolTip("滤波 %d" % no if ok else "当前型号不支持该滤波")

        split_ok = bool(self._connected and spec and (spec.supports(2) or spec.is_split_only or spec.is_dual))
        self.btn_split.setEnabled(split_ok)
        self.btn_split.setToolTip("收发分离" if split_ok else "当前型号不支持 SPLIT")

        ab_ok = bool(self._connected and spec and spec.is_dual)
        self.btn_ab.setEnabled(ab_ok)
        self.btn_ab.setToolTip("切换 VFO A/B" if ab_ok else "当前型号为单 VFO，无需切换")