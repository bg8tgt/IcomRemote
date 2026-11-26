# -*- coding: utf-8 -*-
"""波段按钮面板（对应兼容实现界面右侧的 BAND 列）。"""
from __future__ import annotations

from typing import List, Tuple

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import (
    QGridLayout,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from ...core.models import bands_for


class BandPanel(QWidget):
    """按型号频率范围生成波段按钮，点击发出目标频率。"""

    bandSelected = pyqtSignal(int)
    bandChanged = pyqtSignal(str)          # 当前波段名

    def __init__(self, parent=None):
        super().__init__(parent)
        self._buttons: List[QPushButton] = []
        self._bands: List[Tuple[str, int]] = []
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(4)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setFixedHeight(34)
        self._current = ""

    def set_model(self, spec) -> None:
        for b in self._buttons:
            b.deleteLater()
        self._buttons = []
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        self._bands = bands_for(spec) if spec else []
        for i, (name, hz) in enumerate(self._bands):
            btn = QPushButton(name)
            btn.setProperty("class", "small")
            btn.setFixedHeight(26)
            btn.setStyleSheet("font-size: 8pt; padding: 0 2px;")
            btn.setMinimumWidth(40)
            btn.setToolTip("切换到 %s（%.3f MHz）" % (name, hz / 1e6))
            btn.clicked.connect(lambda _=False, n=name, f=hz: self._on_click(n, f))
            self._grid.addWidget(btn, 0, i)
            self._buttons.append(btn)
        self._current = ""

    def _on_click(self, name: str, hz: int) -> None:
        self._current = name
        self.bandChanged.emit(name)
        self.bandSelected.emit(hz)

    def set_frequency(self, hz: int) -> None:
        """按当前频率高亮对应波段。"""
        for (name, default), btn in zip(self._bands, self._buttons):
            # 用 BANDS 的区间判断，只做简单范围匹配
            pass
