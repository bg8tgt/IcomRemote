# -*- coding: utf-8 -*-
"""横向 S 表：S1..S9 + 20/40/60 dB 刻度，指针平滑动画。

标定来源：ModelSpec.meter_scale["S"]（兼容实现 .ini 的 [METER] S 行）。
当型号没有标定数据时退回 Icom 通用 10 点标定。
"""

from __future__ import annotations

from typing import List

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import QSizePolicy, QWidget

from .. import theme

# Icom 通用 S 表标定（0..16383 对应 S1..S9 + 满度）
DEFAULT_SCALE: List[int] = [0, 193, 728, 2366, 4187, 6189, 8192, 10922, 13653, 16383]

# S9 在刻度条上的位置（右侧剩余区域留给 +20/+40/+60 dB）
S_POS = 0.64


class SMeter(QWidget):
    """S 表控件（只负责显示，数据由主窗口从 RadioController 转发）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scale: List[int] = list(DEFAULT_SCALE)
        self._raw = 0
        self._target = 0.0
        self._pos = 0.0
        self._peak = 0.0
        self._peak_age = 0
        self._label = "S0"
        self.setMinimumHeight(96)
        self.setMinimumWidth(190)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)

    # ------------------------------------------------------------ 对外接口
    def set_model(self, spec) -> None:
        """按型号定义更新标定。"""
        scale = None
        if spec is not None:
            scale = getattr(spec, "meter_scale", {}).get("S")
        self._scale = list(scale) if scale and len(scale) >= 2 else list(DEFAULT_SCALE)
        self._target = self._fraction(self._raw)
        self._label = self._label_for(self._target)
        self.update()

    def set_raw(self, raw: int) -> None:
        """输入 S 表原始值（0..16383）。"""
        self._raw = max(0, int(raw))
        self._target = self._fraction(self._raw)
        self._label = self._label_for(self._target)
        if self._target >= self._peak:
            self._peak = self._target
            self._peak_age = 0
        self.update()

    def reset(self) -> None:
        self._raw = 0
        self._target = 0.0
        self._pos = 0.0
        self._peak = 0.0
        self._label = "S0"
        self.update()

    def value_text(self) -> str:
        return self._label

    def fraction(self) -> float:
        return self._target

    # ------------------------------------------------------------ 标定换算
    def _s_points(self) -> List[int]:
        scale = self._scale or DEFAULT_SCALE
        return list(scale[:9]) if len(scale) >= 9 else list(scale)

    def _fraction(self, raw: int) -> float:
        pts = self._s_points()
        if raw <= pts[0]:
            return 0.0 if pts[0] <= 0 else max(0.0, min(1.0, 0.1 * raw / pts[0]))
        n = len(pts)
        if n >= 2:
            for i in range(1, n):
                lo, hi = pts[i - 1], pts[i]
                if raw <= hi:
                    frac = (raw - lo) / (hi - lo) if hi > lo else 1.0
                    return 0.1 + ((i - 1) + frac) * (S_POS - 0.1) / (n - 1)
        tail = self._scale[9] if len(self._scale) > 9 else 16383
        lo = pts[-1]
        if tail <= lo:
            return S_POS
        frac = max(0.0, min(1.0, (raw - lo) / float(tail - lo)))
        return S_POS + (1.0 - S_POS) * frac

    def _label_for(self, pct: float) -> str:
        if pct < 0.1:
            return "S0"
        if pct <= S_POS:
            n = len(self._s_points())
            unit = 1.0 + (pct - 0.1) / (S_POS - 0.1) * (n - 1)
            return "S%d" % int(round(unit))
        db = (pct - S_POS) / (1.0 - S_POS) * 60.0
        return "S9+%d dB" % int(round(db))

    # ------------------------------------------------------------ 动画
    def _tick(self) -> None:
        diff = self._target - self._pos
        if abs(diff) < 0.001:
            self._pos = self._target
        else:
            self._pos += diff * 0.28
        if self._peak > self._pos:
            self._peak_age += 1
            if self._peak_age > 45:
                self._peak = max(self._pos, self._peak - 0.004)
                self._peak_age = 45
        else:
            self._peak = self._pos
            self._peak_age = 0
        self.update()

    # ------------------------------------------------------------ 绘制
    @staticmethod
    def _clamp_rect(rect: QRectF, width: float) -> None:
        """把文字框限制在控件内，避免最右侧标签被裁掉。"""
        if rect.left() < 4:
            rect.moveLeft(4)
        if rect.right() > width - 4:
            rect.moveRight(width - 4)

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())

        # 背景
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor(theme.PANEL_ALT))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 4, 4)

        left = 12.0
        right = w - 12.0
        bar_w = right - left
        bar_top = 42.0
        bar_h = max(18.0, h - bar_top - 30.0)
        bar_rect = QRectF(left, bar_top, bar_w, bar_h)

        def x_at(pct: float) -> float:
            return left + bar_w * max(0.0, min(1.0, pct))

        # 刻度标签（上方）
        small = theme.make_font(7)
        p.setFont(small)
        p.setPen(QColor(theme.TEXT_DIM))
        pts = self._s_points()
        n = len(pts)
        for unit in (1, 3, 5, 7, 9):
            if n <= 1:
                break
            pct = 0.1 + (unit - 1) / float(max(1, n - 1)) * (S_POS - 0.1)
            rect = QRectF(x_at(pct) - 11, 24, 22, 14)
            self._clamp_rect(rect, w)
            p.drawText(rect, Qt.AlignHCenter | Qt.AlignVCenter, "S%d" % unit)
        for i, label in enumerate(("+20", "+40", "+60")):
            pct = S_POS + (1.0 - S_POS) * (i + 1) / 3.0
            rect = QRectF(x_at(pct) - 11, 24, 22, 14)
            self._clamp_rect(rect, w)
            p.drawText(rect, Qt.AlignHCenter | Qt.AlignVCenter, label)

        # 刻度条背景
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#0c1017"))
        p.drawRoundedRect(bar_rect, 3, 3)

        # 已经亮起的部分
        fill_rect = QRectF(bar_rect.left(), bar_rect.top(), bar_rect.width() * self._pos, bar_rect.height())
        if fill_rect.width() > 0.5:
            grad = QLinearGradient(bar_rect.left(), 0, bar_rect.right(), 0)
            grad.setColorAt(0.0, QColor(theme.ACCENT_DARK))
            grad.setColorAt(0.55, QColor(theme.ACCENT))
            grad.setColorAt(0.85, QColor("#e8c65a"))
            grad.setColorAt(1.0, QColor(theme.TX))
            p.setBrush(grad)
            p.drawRoundedRect(fill_rect, 3, 3)

        # 刻度线
        for unit in range(1, 10):
            pct = 0.1 + (unit - 1) / float(max(1, n - 1)) * (S_POS - 0.1)
            x = x_at(pct)
            p.setPen(QPen(QColor(theme.BORDER_HI), 1))
            p.drawLine(int(x), int(bar_rect.top()), int(x), int(bar_rect.bottom()))
        for i in range(1, 4):
            pct = S_POS + (1.0 - S_POS) * i / 3.0
            x = x_at(pct)
            p.setPen(QPen(QColor(theme.BORDER_HI), 1))
            p.drawLine(int(x), int(bar_rect.top()), int(x), int(bar_rect.bottom()))

        # 峰值保持
        if self._peak > 0.01:
            x = x_at(self._peak)
            p.setPen(QPen(QColor(theme.TX), 2))
            p.drawLine(int(x), int(bar_rect.top()) - 3, int(x), int(bar_rect.bottom()) + 3)

        # 指针
        x = x_at(self._pos)
        needle_color = QColor(theme.TX) if self._pos >= S_POS else QColor("#eafffb")
        p.setPen(QPen(needle_color, 2))
        p.drawLine(int(x), int(bar_rect.top()) - 6, int(x), int(bar_rect.bottom()) + 4)
        p.setPen(Qt.NoPen)
        p.setBrush(needle_color)
        p.drawPolygon(QPolygonF([
            QPointF(x - 4, bar_rect.top() - 12),
            QPointF(x + 4, bar_rect.top() - 12),
            QPointF(x, bar_rect.top() - 4),
        ]))

        # 读数（右上角大号）
        big = theme.make_font(15, bold=True)
        p.setFont(big)
        p.setPen(QColor(theme.TX if self._pos >= S_POS else theme.ACCENT))
        p.drawText(QRectF(right - 150, 2, 150, 24), Qt.AlignRight | Qt.AlignVCenter, self._label)

        # 底部说明
        p.setFont(theme.make_font(7))
        p.setPen(QColor(theme.TEXT_FAINT))
        p.drawText(QRectF(left, h - 16, bar_w, 14), Qt.AlignLeft | Qt.AlignVCenter, "弱")
        p.drawText(QRectF(left, h - 16, bar_w, 14), Qt.AlignRight | Qt.AlignVCenter, "强")
        p.end()