# -*- coding: utf-8 -*-
"""大型 PTT 按钮：按下发射、松开接收。

键盘空格由主窗口统一处理（避免与按钮/输入框争抢焦点）。
"""

from __future__ import annotations

from PyQt5.QtCore import QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QLinearGradient, QPainter, QPen
from PyQt5.QtWidgets import QSizePolicy, QWidget

from .. import theme


class PTTButton(QWidget):
    """自绘的收发按钮。"""

    pressed = pyqtSignal()
    released = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tx = False
        self._mouse_down = False
        self._connected = False
        self.setMinimumHeight(88)
        self.setMinimumWidth(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("按住鼠标左键发射，松开恢复接收；也可以按住空格键发射")
        self.setFocusPolicy(Qt.ClickFocus)

    # ------------------------------------------------------------ 对外接口
    def set_tx(self, on: bool) -> None:
        on = bool(on)
        if on != self._tx:
            self._tx = on
            self.update()

    def is_tx(self) -> bool:
        return self._tx

    def set_connected(self, connected: bool) -> None:
        self._connected = bool(connected)
        self.setEnabled(self._connected)
        self.setCursor(Qt.PointingHandCursor if connected else Qt.ForbiddenCursor)
        self.update()

    # ------------------------------------------------------------ 事件
    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton and self.isEnabled():
            self._mouse_down = True
            if not self._tx:
                self.pressed.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton and self._mouse_down:
            self._mouse_down = False
            if self._tx:
                self.released.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        event.accept()

    # ------------------------------------------------------------ 绘制
    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        rect = QRectF(1.5, 1.5, w - 3, h - 3)
        enabled = self.isEnabled()

        if self._tx:
            grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
            grad.setColorAt(0.0, QColor(theme.TX))
            grad.setColorAt(1.0, QColor(theme.TX_DARK))
            p.setBrush(grad)
            p.setPen(QPen(QColor("#ffd0ad"), 2))
        elif enabled:
            p.setBrush(QColor(theme.PANEL_ALT))
            p.setPen(QPen(QColor(theme.ACCENT_DARK), 2))
        else:
            p.setBrush(QColor("#171b25"))
            p.setPen(QPen(QColor(theme.BORDER), 1))

        p.drawRoundedRect(rect, 10, 10)

        if self._tx:
            main_color = QColor("#1a0d05")
            sub_color = QColor("#57270c")
        elif enabled:
            main_color = QColor(theme.ACCENT)
            sub_color = QColor(theme.TEXT_DIM)
        else:
            main_color = QColor(theme.TEXT_FAINT)
            sub_color = QColor(theme.TEXT_FAINT)

        p.setFont(theme.make_font(22, bold=True))
        p.setPen(main_color)
        p.drawText(QRectF(0, h * 0.16, w, h * 0.42), Qt.AlignCenter, "TX 发射" if self._tx else "PTT")

        p.setFont(theme.make_font(8))
        p.setPen(sub_color)
        if self._tx:
            text = "发射中 · 松开停止"
        elif enabled:
            text = "按住发射 · 或按住空格"
        else:
            text = "未连接电台"
        p.drawText(QRectF(0, h * 0.6, w, h * 0.28), Qt.AlignCenter, text)
        p.end()
