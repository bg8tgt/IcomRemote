# -*- coding: utf-8 -*-
"""电台参数（细项）：天线、滤波器宽度、NB/NR 等级、PBT、SSB 发射带宽。

对应兼容实现 Set Mode 里散落的电台侧参数，集中成一个对话框，按型号能力灰显。
"""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
)

from .. import theme


class RadioParamsDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("电台参数")
        self.setMinimumWidth(400)

        spec = getattr(controller, "model", None)

        def cap(key: str) -> bool:
            try:
                return bool(controller.capability(key))
            except Exception:  # noqa: BLE001
                return True

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(10)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)

        self.cmb_ant = QComboBox()
        self.cmb_ant.addItem("ANT 1", 1)
        self.cmb_ant.addItem("ANT 2", 2)
        self.cmb_ant.setToolTip("部分机型支持双天线切换")
        form.addRow("天线", self.cmb_ant)

        self.cmb_filter = QComboBox()
        self.cmb_filter.addItem("宽（WIDE）", False)
        self.cmb_filter.addItem("窄（NAR）", True)
        form.addRow("滤波器", self.cmb_filter)

        self.spin_nb = QSpinBox()
        self.spin_nb.setRange(0, 10)
        self.spin_nb.setToolTip("0 = 关闭；越大抑制越强")
        form.addRow("NB 等级", self.spin_nb)

        self.spin_nr = QSpinBox()
        self.spin_nr.setRange(0, 10)
        form.addRow("NR 等级", self.spin_nr)

        self.spin_pbt = QSpinBox()
        self.spin_pbt.setRange(-50, 50)
        self.spin_pbt.setSuffix(" %")
        self.spin_pbt.setToolTip("通带偏移（PBT），负值下移、正值上移")
        form.addRow("PBT（主频）", self.spin_pbt)

        self.cmb_txbw = QComboBox()
        self.cmb_txbw.addItem("宽（SSB 3 kHz）", False)
        self.cmb_txbw.addItem("窄（SSB 2.4 kHz）", True)
        form.addRow("SSB 发射带宽", self.cmb_txbw)

        lay.addLayout(form)

        self.lbl_info = QLabel("")
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setObjectName("hint")
        self.lbl_info.setStyleSheet("color: %s;" % theme.TEXT_FAINT)
        lay.addWidget(self.lbl_info)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Close, self)
        buttons.button(QDialogButtonBox.Ok).setText("应用")
        buttons.button(QDialogButtonBox.Close).setText("关闭")
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        if spec is not None:
            self.lbl_info.setText("当前型号：%s（不支持的项会自动忽略）" % getattr(spec, "name", ""))
        if not cap("ANT"):
            self.cmb_ant.setEnabled(False)

    def apply(self) -> None:
        c = self.controller
        try:
            c.set_antenna(int(self.cmb_ant.currentData() or 1))
            c.set_filter_width(bool(self.cmb_filter.currentData()))
            c.set_nb_level(int(self.spin_nb.value()))
            c.set_nr_level(int(self.spin_nr.value()))
            c.set_pbt(True, int(self.spin_pbt.value()))
            c.set_ssb_tx_bw(bool(self.cmb_txbw.currentData()))
        except Exception:  # noqa: BLE001
            pass
