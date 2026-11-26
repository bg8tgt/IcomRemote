# -*- coding: utf-8 -*-
"""左侧功能键（对应兼容实现界面的功能键列）：压缩/监听/VOX/APF/BK-IN/天调。"""
from __future__ import annotations

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QGridLayout, QPushButton, QVBoxLayout, QWidget


class FunctionPanel(QWidget):
    compToggled = pyqtSignal(bool)
    monitorToggled = pyqtSignal(bool)
    voxToggled = pyqtSignal(bool)
    apfToggled = pyqtSignal(bool)
    breakInToggled = pyqtSignal(bool)
    tunerClicked = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.btn_comp = self._mk("COMP", "语音压缩（发射）")
        self.btn_moni = self._mk("MONI", "发射监听")
        self.btn_vox = self._mk("VOX", "声控发射")
        self.btn_apf = self._mk("APF", "音频峰值滤波（CW）")
        self.btn_bkin = self._mk("BK-IN", "CW 插入发送")
        self.btn_tuner = self._mk("TUNE", "天调：单击开/关，双击自动调谐")

        self.btn_comp.toggled.connect(self.compToggled.emit)
        self.btn_moni.toggled.connect(self.monitorToggled.emit)
        self.btn_vox.toggled.connect(self.voxToggled.emit)
        self.btn_apf.toggled.connect(self.apfToggled.emit)
        self.btn_bkin.toggled.connect(self.breakInToggled.emit)

        def _tuner_click():
            self.tunerClicked.emit(1 if self.btn_tuner.isChecked() else 0)

        self.btn_tuner.clicked.connect(lambda _=False: _tuner_click())
        self.btn_tuner.installEventFilter(self)

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        for i, btn in enumerate((self.btn_comp, self.btn_moni, self.btn_vox,
                                 self.btn_apf, self.btn_bkin, self.btn_tuner)):
            grid.addWidget(btn, i // 3, i % 3)
        for c in range(3):
            grid.setColumnStretch(c, 1)

    @staticmethod
    def _mk(text, tip):
        b = QPushButton(text)
        b.setCheckable(True)
        b.setFocusPolicy(Qt.NoFocus)
        b.setMinimumHeight(26)
        b.setToolTip(tip)
        return b

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self.btn_tuner and event.type() == event.MouseButtonDblClick:
            self.tunerClicked.emit(2)
            return True
        return super().eventFilter(obj, event)

    def set_capabilities(self, spec) -> None:
        """按型号 [COMMAND] 能力灰显按钮；型号未声明时保持可用。"""
        def can(name: str) -> bool:
            try:
                if spec is None:
                    return True
                if not getattr(spec, "commands", None):
                    return True
                return bool(spec.supports(name))
            except Exception:  # noqa: BLE001
                return True
        self.btn_comp.setEnabled(can("COMPRESSOR"))
        self.btn_moni.setEnabled(can("MONITOR"))
        self.btn_vox.setEnabled(can("VOX"))
        self.btn_apf.setEnabled(can("APF"))
        self.btn_bkin.setEnabled(can("BREAK_IN"))
        self.btn_tuner.setEnabled(can("TUNER"))


class FunctionBox(QWidget):
    """带标题的容器（保持和原界面一致的观感）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.panel = FunctionPanel()
        lay.addWidget(self.panel)
