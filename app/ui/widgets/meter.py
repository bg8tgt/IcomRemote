# -*- coding: utf-8 -*-
"""多功能表头：S 表 / 功率 / 驻波 / ALC / 压缩。

数据由主窗口从 RadioController 转发；标定按型号定义文件 [METER] 段。
"""
from __future__ import annotations

from typing import List, Optional

from PyQt5.QtCore import QRectF, QTimer, Qt
from PyQt5.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PyQt5.QtWidgets import QSizePolicy, QWidget

from .. import theme

DEFAULT_SCALE = [0, 193, 728, 2366, 4187, 6189, 8192, 10922, 13653, 16383]
S_POS = 0.9

KIND_TITLES = {
    "S": "信号强度",
    "PO": "发射功率",
    "SWR": "驻波比",
    "ALC": "ALC",
    "COMP": "压缩",
}


class MultiMeter(QWidget):
    """通用横条表头。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._kind = "S"
        self._spec = None
        self._scales = {}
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
        self._spec = spec
        self._scales = dict(getattr(spec, "meter_scale", {}) or {}) if spec else {}
        self._target = self._fraction(self._raw)
        self._label = self._label_text(self._target)
        self.update()

    def set_kind(self, kind: str) -> None:
        kind = (kind or "S").upper()
        if kind == self._kind:
            return
        self._kind = kind
        self.reset()

    def kind(self) -> str:
        return self._kind

    def set_raw(self, raw: int) -> None:
        self._raw = max(0, int(raw))
        self._target = self._fraction(self._raw)
        self._label = self._label_text(self._target)
        if self._target >= self._peak:
            self._peak = self._target
            self._peak_age = 0
        self.update()

    def reset(self) -> None:
        self._raw = 0
        self._target = 0.0
        self._pos = 0.0
        self._peak = 0.0
        self._label = self._label_text(0.0)
        self.update()

    def value_text(self) -> str:
        return self._label

    def fraction(self) -> float:
        return self._target

    # ------------------------------------------------------------ 标定
    def _scale(self) -> List[int]:
        s = self._scales.get(self._kind)
        if s and len(s) >= 2:
            return list(s)
        return list(DEFAULT_SCALE)

    def _fraction(self, raw: int) -> float:
        if self._kind != "S":
            pts = self._scale()
            # 通用：分段线性映射到 0..1
            if raw <= pts[0]:
                return 0.0
            for i in range(1, len(pts)):
                if raw <= pts[i]:
                    lo, hi = pts[i - 1], pts[i]
                    frac = (raw - lo) / float(hi - lo) if hi > lo else 1.0
                    return (i - 1 + frac) / (len(pts) - 1)
            return 1.0
        # S 表：S1..S9 占 0.1..0.9，S9 以上按 60 dB 线性
        pts = self._scale()
        if len(pts) < 2:
            pts = list(DEFAULT_SCALE)
        if raw <= pts[0]:
            return 0.0 if pts[0] <= 0 else max(0.0, min(1.0, 0.1 * raw / pts[0]))
        core = pts[:9] if len(pts) >= 9 else pts
        n = len(core)
        for i in range(1, n):
            lo, hi = core[i - 1], core[i]
            if raw <= hi:
                frac = (raw - lo) / (hi - lo) if hi > lo else 1.0
                return 0.1 + ((i - 1) + frac) * (S_POS - 0.1) / (n - 1)
        tail = pts[9] if len(pts) > 9 else 16383
        lo = core[-1]
        if tail <= lo:
            return S_POS
        frac = max(0.0, min(1.0, (raw - lo) / float(tail - lo)))
        return S_POS + (1.0 - S_POS) * frac

    def _label_text(self, pct: float) -> str:
        if self._kind == "S":
            if pct < 0.1:
                return "S0"
            if pct <= S_POS:
                n = min(9, len(self._scale()))
                unit = 1.0 + (pct - 0.1) / (S_POS - 0.1) * (n - 1)
                return "S%d" % int(round(unit))
            return "S9+%d dB" % int(round((pct - S_POS) / (1.0 - S_POS) * 60.0))
        if self._kind == "SWR":
            return "%.1f" % (1.0 + pct * 2.0)
        return "%d%%" % int(round(pct * 100))

    def _ticks(self):
        """返回 [(位置0..1, 标签)]。"""
        if self._kind == "S":
            # 只标注 1/3/5/7/9 + 20/40/60，避免文字互相压住
            out = [(0.0, "S1")]
            for i in (3, 5, 7, 9):
                out.append((0.1 + (i - 1) * (S_POS - 0.1) / 8.0, "S%d" % i))
            return out
        if self._kind == "SWR":
            return [(0.0, "1.0"), (0.25, "1.5"), (0.5, "2.0"), (0.75, "2.5"), (1.0, "3.0")]
        return [(0.0, "0"), (0.25, "25"), (0.5, "50"), (0.75, "75"), (1.0, "100")]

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
    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor(theme.PANEL))

        title_font = QFont(theme.FONT_FAMILY, 8)
        p.setFont(title_font)
        p.setPen(QColor(theme.TEXT_DIM))
        p.drawText(QRectF(10, 6, w - 20, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   KIND_TITLES.get(self._kind, self._kind))

        p.setFont(QFont(theme.FONT_FAMILY, 15, QFont.Bold))
        p.setPen(QColor(theme.ACCENT))
        p.drawText(QRectF(0, 4, w - 12, 24), Qt.AlignRight | Qt.AlignVCenter, self._label)

        left, right = 12.0, w - 14.0
        bar_top, bar_h = 38.0, 18.0
        span = right - left

        # 刻度
        p.setFont(QFont(theme.FONT_FAMILY, 7))
        for pos, label in self._ticks():
            x = left + span * pos
            p.setPen(QPen(QColor(theme.BORDER_HI), 1))
            p.drawLine(int(x), int(bar_top + bar_h - 2), int(x), int(bar_top + bar_h + 5))
            p.setPen(QColor(theme.TEXT_FAINT))
            tw = 34
            p.drawText(QRectF(x - tw / 2, bar_top + bar_h + 6, tw, 12),
                       Qt.AlignHCenter | Qt.AlignTop, label)

        # 底槽
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.SLOT))
        p.drawRoundedRect(QRectF(left, bar_top, span, bar_h), 3, 3)

        # 填充
        if self._pos > 0:
            grad = QLinearGradient(left, 0, left + span, 0)
            grad.setColorAt(0.0, QColor(theme.ACCENT_DIM))
            grad.setColorAt(1.0, QColor(theme.ACCENT))
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(left, bar_top, max(3.0, span * self._pos), bar_h), 3, 3)

        # 峰值
        if self._peak > 0.01:
            px = left + span * min(1.0, self._peak)
            p.setPen(QPen(QColor(theme.WARN), 2))
            p.drawLine(int(px), int(bar_top - 3), int(px), int(bar_top + bar_h + 3))

        # 分界（S9 处）
        if self._kind == "S":
            x = left + span * S_POS
            p.setPen(QPen(QColor(theme.TEXT_FAINT), 1, Qt.DashLine))
            p.drawLine(int(x), int(bar_top - 4), int(x), int(bar_top + bar_h + 4))
