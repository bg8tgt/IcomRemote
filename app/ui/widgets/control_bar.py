# -*- coding: utf-8 -*-
"""控制栏：AF / RF / SQL / 功率滑块 + 前置放大 / 衰减 / AGC + NB / NR / NOTCH。

所有控件都只发出信号，由主窗口转发给 RadioController。
"""

from __future__ import annotations

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

AGC_ITEMS = [("关", 0), ("快", 1), ("中", 2), ("慢", 3)]


class _SliderRow(QWidget):
    """一行：标题 + 滑块 + 数值。"""

    valueChanged = pyqtSignal(int)

    def __init__(self, title: str, value: int, maximum: int = 255, parent=None):
        super().__init__(parent)
        self._label = QLabel(title)
        self._label.setFixedWidth(32)
        self._label.setStyleSheet("color: #7d8ba1;")
        self._slider = QSlider(Qt.Horizontal)
        self._slider.setRange(0, maximum)
        self._slider.setValue(value)
        self._slider.setFocusPolicy(Qt.NoFocus)
        self._value = QLabel(str(value))
        self._value.setFixedWidth(30)
        self._value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._value.setStyleSheet("color: #35d0ba;")
        self._value.setFont(self._value.font())

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self._label)
        layout.addWidget(self._slider, 1)
        layout.addWidget(self._value)

        self._slider.valueChanged.connect(self._on_change)

    def _on_change(self, value: int) -> None:
        self._value.setText(str(value))
        self.valueChanged.emit(int(value))

    def value(self) -> int:
        return int(self._slider.value())

    def set_value(self, value: int) -> None:
        self._slider.blockSignals(True)
        self._slider.setValue(int(value))
        self._value.setText(str(int(value)))
        self._slider.blockSignals(False)


class ControlBar(QWidget):
    """音量/增益/静噪/功率与发射相关开关。"""

    afChanged = pyqtSignal(int)
    rfChanged = pyqtSignal(int)
    sqlChanged = pyqtSignal(int)
    powerChanged = pyqtSignal(int)
    preampToggled = pyqtSignal(bool)
    attChanged = pyqtSignal(int)
    agcChanged = pyqtSignal(int)
    nbToggled = pyqtSignal(bool)
    nrToggled = pyqtSignal(bool)
    notchToggled = pyqtSignal(bool)
    compToggled = pyqtSignal(bool)
    monitorToggled = pyqtSignal(bool)
    voxToggled = pyqtSignal(bool)
    apfToggled = pyqtSignal(bool)
    breakInToggled = pyqtSignal(bool)
    tunerClicked = pyqtSignal(int)      # 0=关 1=开 2=启动调谐

    def __init__(self, parent=None):
        super().__init__(parent)
        self._model = None
        self._connected = False

        self.row_af = _SliderRow("AF", 128)
        self.row_rf = _SliderRow("RF", 200)
        self.row_sql = _SliderRow("SQL", 40)
        self.row_power = _SliderRow("功率", 200)
        self.row_af.setToolTip("接收音频音量")
        self.row_rf.setToolTip("射频增益")
        self.row_sql.setToolTip("静噪电平")
        self.row_power.setToolTip("发射功率")

        self.btn_pre = QPushButton("PRE")
        self.btn_pre.setCheckable(True)
        self.btn_pre.setFocusPolicy(Qt.NoFocus)
        self.btn_pre.setToolTip("前置放大器")
        self.btn_pre.toggled.connect(self.preampToggled.emit)

        self.cmb_att = QComboBox()
        self.cmb_att.setToolTip("衰减器")
        self.cmb_att.currentIndexChanged.connect(
            lambda _i: self.attChanged.emit(int(self.cmb_att.currentData() or 0))
        )

        self.cmb_agc = QComboBox()
        self.cmb_agc.setToolTip("自动增益控制")
        for label, value in AGC_ITEMS:
            self.cmb_agc.addItem(label, value)
        self.cmb_agc.setCurrentIndex(2)
        self.cmb_agc.currentIndexChanged.connect(
            lambda _i: self.agcChanged.emit(int(self.cmb_agc.currentData() or 0))
        )

        self.btn_nb = QPushButton("NB")
        self.btn_nb.setCheckable(True)
        self.btn_nb.setFocusPolicy(Qt.NoFocus)
        self.btn_nb.setToolTip("噪声抑制")
        self.btn_nb.toggled.connect(self.nbToggled.emit)

        self.btn_nr = QPushButton("NR")
        self.btn_nr.setCheckable(True)
        self.btn_nr.setFocusPolicy(Qt.NoFocus)
        self.btn_nr.setToolTip("数字降噪")
        self.btn_nr.toggled.connect(self.nrToggled.emit)

        self.btn_notch = QPushButton("NOTCH")
        self.btn_notch.setCheckable(True)
        self.btn_notch.setFocusPolicy(Qt.NoFocus)
        self.btn_notch.setToolTip("自动陷波")
        self.btn_notch.toggled.connect(self.notchToggled.emit)

        def _mk(text, tip):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setMinimumHeight(24)
            b.setToolTip(tip)
            return b

        self.btn_comp = _mk("COMP", "语音压缩（发射）")
        self.btn_moni = _mk("MONI", "发射监听")
        self.btn_vox = _mk("VOX", "声控发射")
        self.btn_apf = _mk("APF", "音频峰值滤波（CW）")
        self.btn_bkin = _mk("BK-IN", "CW 插入发送")
        self.btn_tuner = QPushButton("TUNE")
        self.btn_tuner.setCheckable(True)
        self.btn_tuner.setFocusPolicy(Qt.NoFocus)
        self.btn_tuner.setMinimumHeight(24)
        self.btn_tuner.setToolTip("天调：单击开/关，双击启动自动调谐")
        self.btn_comp.toggled.connect(self.compToggled.emit)
        self.btn_moni.toggled.connect(self.monitorToggled.emit)
        self.btn_vox.toggled.connect(self.voxToggled.emit)
        self.btn_apf.toggled.connect(self.apfToggled.emit)
        self.btn_bkin.toggled.connect(self.breakInToggled.emit)

        def _tuner_click():
            self.tunerClicked.emit(1 if self.btn_tuner.isChecked() else 0)

        self.btn_tuner.clicked.connect(lambda _=False: _tuner_click())
        self.btn_tuner.installEventFilter(self)

        self._pre_label = QLabel("前置")
        self._att_label = QLabel("衰减")
        self._agc_label = QLabel("AGC")
        for lab in (self._pre_label, self._att_label, self._agc_label):
            lab.setStyleSheet("color: #7d8ba1;")
            lab.setFixedWidth(30)

        option_grid = QGridLayout()
        option_grid.setSpacing(4)
        option_grid.addWidget(self._pre_label, 0, 0)
        option_grid.addWidget(self.btn_pre, 0, 1)
        option_grid.addWidget(self._att_label, 1, 0)
        option_grid.addWidget(self.cmb_att, 1, 1)
        option_grid.addWidget(self._agc_label, 2, 0)
        option_grid.addWidget(self.cmb_agc, 2, 1)
        option_grid.setColumnStretch(1, 1)

        toggle_row = QHBoxLayout()
        toggle_row.setSpacing(4)
        for btn in (self.btn_nb, self.btn_nr, self.btn_notch):
            btn.setMinimumHeight(24)
            toggle_row.addWidget(btn, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        layout.addWidget(self.row_af)
        layout.addWidget(self.row_rf)
        layout.addWidget(self.row_sql)
        layout.addWidget(self.row_power)
        extra_grid = QGridLayout()
        extra_grid.setSpacing(4)
        for i, btn in enumerate((self.btn_comp, self.btn_moni, self.btn_vox,
                                 self.btn_apf, self.btn_bkin, self.btn_tuner)):
            extra_grid.addWidget(btn, i // 3, i % 3)
        extra_grid.setColumnStretch(0, 1)
        extra_grid.setColumnStretch(1, 1)
        extra_grid.setColumnStretch(2, 1)

        layout.addLayout(option_grid)
        layout.addLayout(toggle_row)
        # COMP/MONI/VOX/APF/BK-IN/TUNE 已移到左栏「功能键」面板（与兼容实现布局一致）

        self.row_af.valueChanged.connect(self.afChanged.emit)
        self.row_rf.valueChanged.connect(self.rfChanged.emit)
        self.row_sql.valueChanged.connect(self.sqlChanged.emit)
        self.row_power.valueChanged.connect(self.powerChanged.emit)

        self._apply_enabled()

    # ------------------------------------------------------------ 对外接口
    def set_model(self, spec) -> None:
        self._model = spec
        self.cmb_att.blockSignals(True)
        self.cmb_att.clear()
        atts = list(getattr(spec, "atts", []) or []) if spec else []
        if not atts:
            atts = [0]
        for db in atts:
            self.cmb_att.addItem("关" if int(db) == 0 else "%d dB" % int(db), int(db))
        self.cmb_att.setCurrentIndex(0)
        self.cmb_att.blockSignals(False)
        self._apply_enabled()

    def set_connected(self, connected: bool) -> None:
        self._connected = bool(connected)
        self._apply_enabled()

    def set_values(self, af: int = None, rf: int = None, sql: int = None, power: int = None) -> None:
        if af is not None:
            self.row_af.set_value(af)
        if rf is not None:
            self.row_rf.set_value(rf)
        if sql is not None:
            self.row_sql.set_value(sql)
        if power is not None:
            self.row_power.set_value(power)

    def values(self) -> dict:
        return {
            "af": self.row_af.value(),
            "rf": self.row_rf.value(),
            "sql": self.row_sql.value(),
            "power": self.row_power.value(),
            "pre": self.btn_pre.isChecked(),
            "att": int(self.cmb_att.currentData() or 0),
            "agc": int(self.cmb_agc.currentData() or 0),
            "nb": self.btn_nb.isChecked(),
            "nr": self.btn_nr.isChecked(),
            "notch": self.btn_notch.isChecked(),
            "comp": self.btn_comp.isChecked(),
            "moni": self.btn_moni.isChecked(),
            "vox": self.btn_vox.isChecked(),
            "apf": self.btn_apf.isChecked(),
            "bkin": self.btn_bkin.isChecked(),
            "tuner": self.btn_tuner.isChecked(),
        }

    # ------------------------------------------------------------ 内部
    def _apply_enabled(self) -> None:
        spec = self._model
        on = self._connected
        for row in (self.row_af, self.row_rf, self.row_sql, self.row_power):
            row.setEnabled(on)

        self.cmb_agc.setEnabled(on)
        self.cmb_att.setEnabled(on)
        self.btn_nb.setEnabled(on)
        self.btn_nr.setEnabled(on)
        self.btn_notch.setEnabled(on)

        # PRE：型号必须声明 PRE 档位（[SETTING] PRE）且支持 CI-V 23
        pre_ok = bool(on and spec and spec.preamps and spec.supports(23))
        self.btn_pre.setEnabled(pre_ok)
        self.btn_pre.setToolTip("前置放大器" if pre_ok else "当前型号不支持前置放大")

        # ATT：型号声明 ATT 档位
        att_ok = bool(on and spec and len(spec.atts) >= 1 and spec.supports(24))
        self.cmb_att.setEnabled(att_ok)
        self.cmb_att.setToolTip("衰减器" if att_ok else "当前型号不支持衰减器")

        # NB / NR / NOTCH 按 CI-V 功能号
        nb_ok = bool(on and spec and spec.supports(35))
        nr_ok = bool(on and spec and spec.supports(36))
        notch_ok = bool(on and spec and (spec.supports(45) or spec.supports(46)))
        self.btn_nb.setEnabled(nb_ok)
        self.btn_nr.setEnabled(nr_ok)
        self.btn_notch.setEnabled(notch_ok)
        if not nb_ok:
            self.btn_nb.setToolTip("当前型号不支持噪声抑制")
        if not nr_ok:
            self.btn_nr.setToolTip("当前型号不支持数字降噪")
        if not notch_ok:
            self.btn_notch.setToolTip("当前型号不支持陷波")

        # 发射链路开关（按 [COMMAND] 槽位号）
        gates = (
            (self.btn_comp, 33, "当前型号不支持语音压缩"),
            (self.btn_moni, 29, "当前型号不支持监听"),
            (self.btn_vox, 30, "当前型号不支持 VOX"),
            (self.btn_apf, 37, "当前型号不支持 APF"),
            (self.btn_bkin, 43, "当前型号不支持 BK-IN"),
            (self.btn_tuner, 19, "当前型号不支持天调"),
        )
        for btn, idx, msg in gates:
            ok = bool(on and spec and spec.supports(idx))
            btn.setEnabled(ok)
            if not ok:
                btn.setToolTip(msg)


    def eventFilter(self, obj, event):  # noqa: N802
        """天调按钮双击 = 启动自动调谐。"""
        from PyQt5.QtCore import QEvent
        if obj is self.btn_tuner and event.type() == QEvent.MouseButtonDblClick:
            self.tunerClicked.emit(2)
            return True
        return super().eventFilter(obj, event)