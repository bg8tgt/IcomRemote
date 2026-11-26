# -*- coding: utf-8 -*-
"""频率显示：七段数码管风格的大字号频率（VFO A/B 双行），附带步进选择。

交互：
  * 鼠标滚轮 / ↑↓ 按步进增减频率；
  * ←→ 按 10 倍步进增减；
  * 旁边下拉框选择 1Hz ~ 100kHz 步进，选择结果写入 QSettings。
"""

from __future__ import annotations

from typing import List

from PyQt5.QtCore import QRectF, QSettings, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme

# 步进档位（Hz 与中文标签）
STEPS: List[tuple] = [
    (1, "1 Hz"),
    (10, "10 Hz"),
    (100, "100 Hz"),
    (1000, "1 kHz"),
    (5000, "5 kHz"),
    (10000, "10 kHz"),
    (25000, "25 kHz"),
    (100000, "100 kHz"),
]

# 七段数码管的段定义：0=A 上 1=B 右上 2=C 右下 3=D 下 4=E 左下 5=F 左上 6=G 中
_DIGIT_SEGMENTS = {
    "0": "012345",
    "1": "12",
    "2": "01643",
    "3": "01632",
    "4": "5612",
    "5": "05632",
    "6": "056432",
    "7": "012",
    "8": "0123456",
    "9": "012563",
}


def format_frequency(hz: int) -> str:
    """把赫兹格式化成 14.074.000 这样的分组文本。"""
    s = str(max(0, int(hz)))
    if len(s) < 7:
        s = s.rjust(7, "0")
    groups: List[str] = []
    while s:
        groups.insert(0, s[-3:])
        s = s[:-3]
    return ".".join(groups)


class SevenSegment(QWidget):
    """单个七段数码管字符串（只画数字与小数点）。"""

    def __init__(self, color: str = "", parent=None):
        super().__init__(parent)
        self._text = "0"
        self._color_name = color        # 空 = 跟随主题强调色（明暗切换即时生效）
        self._color = QColor(color or theme.ACCENT)
        self._dim = QColor(theme.SEG_OFF)
        self.setMinimumHeight(54)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_text(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.update()

    def text(self) -> str:
        return self._text

    def set_color(self, color: str) -> None:
        c = QColor(color)
        if c != self._color:
            self._color = c
            self.update()

    # ---- 绘制 ----
    @staticmethod
    def _segment_rects(x: float, y: float, w: float, h: float, t: float):
        half = h / 2.0
        vh = max(2.0, half - 1.6 * t)
        return {
            "0": QRectF(x + t, y, w - 2 * t, t),                       # A 上
            "1": QRectF(x + w - t, y + t, t, vh),                      # B 右上
            "2": QRectF(x + w - t, y + half + 0.6 * t, t, vh),         # C 右下
            "3": QRectF(x + t, y + h - t, w - 2 * t, t),               # D 下
            "4": QRectF(x, y + half + 0.6 * t, t, vh),                 # E 左下
            "5": QRectF(x, y + t, t, vh),                              # F 左上
            "6": QRectF(x + t, y + half - 0.5 * t, w - 2 * t, t),      # G 中
        }

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        text = self._text or "0"
        width = float(self.width())
        height = float(self.height())
        n_digits = sum(1 for ch in text if ch.isdigit())
        n_dots = len(text) - n_digits
        if n_digits <= 0:
            return

        # 内边距：保证首位数字不会被面板边缘裁掉
        # 按当前主题取色（浅色/深色切换即时生效）
        col = QColor(self._color_name or theme.ACCENT)
        dim = QColor(theme.SEG_OFF)
        pad_x = max(10.0, width * 0.035)
        pad_y = max(5.0, height * 0.09)
        avail_w = max(24.0, width - pad_x * 2)
        avail_h = max(18.0, height - pad_y * 2)
        gap = max(1.5, width * 0.006)

        # 先按"可用宽度 / 所需宽度"求每个数字格宽度，再与"可用高度"取较小值缩放
        units = n_digits + n_dots * 0.45
        u_by_width = (avail_w - gap * (len(text) - 1)) / units if units > 0 else avail_w
        u = min(u_by_width, avail_h * 0.64)
        u = max(4.0, u)
        group_w = u * units + gap * (len(text) - 1)
        x = (width - group_w) / 2.0
        y = (height - avail_h) / 2.0
        t = max(2.0, u * 0.15)
        dot_w = max(3.5, u * 0.22)
        dot_h = max(3.5, avail_h * 0.12)

        for ch in text:
            if ch.isdigit():
                rects = self._segment_rects(x, y, u, avail_h, t)
                lit = _DIGIT_SEGMENTS.get(ch, "")
                for name, rect in rects.items():
                    p.setPen(Qt.NoPen)
                    p.setBrush(col if name in lit else dim)
                    p.drawRoundedRect(rect, t * 0.45, t * 0.45)
                x += u + gap
            elif ch == ".":
                p.setPen(Qt.NoPen)
                p.setBrush(self._color)
                p.drawRoundedRect(
                    QRectF(x + (u * 0.45 - dot_w) / 2.0, y + avail_h - dot_h, dot_w, dot_h),
                    dot_w / 2.0,
                    dot_h / 2.0,
                )
                x += u * 0.45 + gap
        p.end()


class FreqDisplay(QWidget):
    """频率显示面板（VFO A 主行 + VFO B 副行 + 步进选择）。"""

    tuned = pyqtSignal(int)          # 用户调谐后的新频率（Hz）
    stepChanged = pyqtSignal(int)    # 步进改变（Hz）
    vfoClicked = pyqtSignal(str)     # 点击 A/B 行，切换主/副 VFO

    def __init__(self, parent=None, settings=None):
        super().__init__(parent)
        self._freq = 7_074_000
        self._b_freq = 7_074_000
        self._split = False
        self._tunable = False
        self._active_vfo = "A"
        # settings 可注入（自测用独立作用域，避免污染真实用户配置）
        self._settings = settings or QSettings("IcomRemote", "IcomRemote")
        self.step_clamped = 0        # 启动钳制记录：0=未钳制，非 0=被纠正的原值

        self.lab_a = QLabel("A")
        self.lab_a.setFixedWidth(20)
        self.lab_a.setAlignment(Qt.AlignCenter)
        self.lab_a.setStyleSheet("color: %s; font-weight: bold; font-size: 15pt;" % theme.ACCENT)
        self.seg_a = SevenSegment(theme.ACCENT)
        self.seg_a.setMinimumHeight(62)

        row_a = QHBoxLayout()
        row_a.setSpacing(4)
        row_a.addWidget(self.lab_a)
        row_a.addWidget(self.seg_a, 1)

        self.lab_b = QLabel("B")
        self.lab_b.setFixedWidth(20)
        self.lab_b.setAlignment(Qt.AlignCenter)
        self.lab_b.setStyleSheet("color: %s; font-weight: bold; font-size: 12pt;" % theme.B_ROW)
        self.seg_b = SevenSegment(theme.B_ROW)
        self.seg_b.setMinimumHeight(40)
        self.seg_b.setMaximumHeight(46)
        self.b_hint = QLabel("接收频率")
        self.b_hint.setObjectName("hint")
        self.b_hint.setStyleSheet("color: %s; font-size: 8pt;" % theme.TEXT_FAINT)

        row_b = QHBoxLayout()
        row_b.setSpacing(4)
        row_b.addWidget(self.lab_b)
        row_b.addWidget(self.seg_b, 1)
        row_b.addWidget(self.b_hint)

        step_label = QLabel("步进")
        step_label.setStyleSheet("color: %s;" % theme.TEXT_DIM)
        self.cmb_step = QComboBox()
        for value, label in STEPS:
            self.cmb_step.addItem(label, value)
        saved = int(self._settings.value("freq/step", 1000))
        # 启动钳制：步进小于 1 kHz 一律纠正为 1 kHz 并回写设置。
        # 10 Hz 这类过小步进在扫描/回读场景下会让 VFO 抖动，实测必须兜住。
        if saved < 1000:
            self.step_clamped = saved
            saved = 1000
            self._settings.setValue("freq/step", 1000)
        index = self.cmb_step.findData(saved)
        self.cmb_step.setCurrentIndex(index if index >= 0 else 3)
        self.cmb_step.setFixedWidth(88)

        hint = QLabel("滚轮 / ↑↓ 调频")
        hint.setObjectName("hint")
        hint.setStyleSheet("color: %s; font-size: 8pt;" % theme.TEXT_FAINT)

        row_step = QHBoxLayout()
        row_step.setSpacing(6)
        row_step.addWidget(step_label)
        row_step.addWidget(self.cmb_step)
        row_step.addStretch(1)
        row_step.addWidget(hint)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(row_a)
        layout.addLayout(row_b)
        layout.addLayout(row_step)

        self.cmb_step.currentIndexChanged.connect(self._on_step_changed)
        self.setFocusPolicy(Qt.StrongFocus)
        self.set_tunable(False)
        self._refresh()

    # ------------------------------------------------------------ 对外接口
    def frequency(self) -> int:
        return self._freq

    def set_frequency(self, hz: int) -> None:
        self._freq = max(0, int(hz))
        if not self._split:
            self._b_freq = self._freq
        self._refresh()

    def set_b_frequency(self, hz: int) -> None:
        self._b_freq = max(0, int(hz))
        self._refresh()

    def set_split(self, on: bool) -> None:
        self._split = bool(on)
        self.b_hint.setText("发射频率（分离）" if self._split else "接收频率")
        self.lab_b.setStyleSheet(
            "color: %s; font-weight: bold; font-size: 12pt;" % (theme.TX if self._split else theme.B_ROW)
        )
        self.seg_b.set_color(theme.TX if self._split else theme.B_ROW)
        self._refresh()

    def set_active_vfo(self, which: str) -> None:
        """高亮当前操作的 VFO（A/B）。"""
        self._active_vfo = "B" if str(which).upper() == "B" else "A"
        if self._active_vfo == "A":
            self.lab_a.setStyleSheet("color: %s; font-weight: bold; font-size: 15pt;" % theme.ACCENT)
            self.lab_b.setStyleSheet("color: %s; font-weight: bold; font-size: 12pt;" % theme.TEXT_FAINT)
        else:
            self.lab_a.setStyleSheet("color: %s; font-weight: bold; font-size: 15pt;" % theme.TEXT_FAINT)
            self.lab_b.setStyleSheet("color: %s; font-weight: bold; font-size: 12pt;" % theme.B_ROW)

    def active_vfo(self) -> str:
        return self._active_vfo

    def set_tx(self, on: bool) -> None:
        """发射时主行变橙色。"""
        self.seg_a.set_color(theme.TX if on else theme.ACCENT)
        self.lab_a.setStyleSheet(
            "color: %s; font-weight: bold; font-size: 15pt;" % (theme.TX if on else theme.ACCENT)
        )

    def set_tunable(self, on: bool) -> None:
        """未连接时仍保持显示亮度，但禁止滚轮/键盘调谐。"""
        self._tunable = bool(on)
        self.cmb_step.setEnabled(bool(on))
        self.setCursor(Qt.SizeVerCursor if on else Qt.ArrowCursor)

    def step(self) -> int:
        return int(self.cmb_step.currentData() or 1000)

    def set_step(self, hz: int) -> bool:
        """公开设置步进（Hz）：命中档位则同步下拉框并持久化，返回是否成功。

        供扫描前后恢复步进、以及外部模块保证步进不被意外改动。
        """
        hz = int(hz)
        if hz < 1000:                  # 与启动钳制同一口径：拒绝亚 1 kHz 步进
            return False
        index = self.cmb_step.findData(hz)
        if index < 0:
            return False
        self.cmb_step.setCurrentIndex(index)
        # 无条件写回：setCurrentIndex 已让 step()==hz，旧的 != 守位恒为假、永不落盘
        self._settings.setValue("freq/step", hz)
        return True

    # ------------------------------------------------------------ 内部
    def _refresh(self) -> None:
        self.seg_a.set_text(format_frequency(self._freq))
        self.seg_b.set_text(format_frequency(self._b_freq))

    def _on_step_changed(self, _index: int) -> None:
        value = self.step()
        self._settings.setValue("freq/step", value)
        self.stepChanged.emit(value)

    def nudge(self, direction: int, multiplier: int = 1) -> None:
        if not self._tunable:
            return
        delta = self.step() * multiplier * (1 if direction > 0 else -1)
        new_hz = max(10_000, self._freq + delta)
        if new_hz != self._freq:
            self._freq = new_hz
            if not self._split:
                self._b_freq = new_hz
            self._refresh()
            self.tuned.emit(new_hz)

    # ------------------------------------------------------------ 事件
    def wheelEvent(self, event):  # noqa: N802
        if not self._tunable:
            event.ignore()
            return
        self.nudge(1 if event.angleDelta().y() > 0 else -1)
        event.accept()

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        if key in (Qt.Key_Up, Qt.Key_Right):
            self.nudge(1, 10 if key == Qt.Key_Right else 1)
            event.accept()
            return
        if key in (Qt.Key_Down, Qt.Key_Left):
            self.nudge(-1, 10 if key == Qt.Key_Left else 1)
            event.accept()
            return
        if key == Qt.Key_PageUp:
            self.nudge(1, 100)
            event.accept()
            return
        if key == Qt.Key_PageDown:
            self.nudge(-1, 100)
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):  # noqa: N802
        self.setFocus(Qt.MouseFocusReason)
        # 点击 B 行切换到副 VFO（兼容实现 MAIN/SUB 的操作方式）
        pos = event.pos()
        rect_b = self.seg_b.geometry()
        rect_b.moveTop(self.seg_b.mapTo(self, rect_b.topLeft()).y())
        if rect_b.adjusted(-40, -6, 6, 6).contains(pos):
            self.vfoClicked.emit("B")
            event.accept()
            return
        super().mousePressEvent(event)