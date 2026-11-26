# -*- coding: utf-8 -*-
"""频谱 / 瀑布（参照 SDR++ 的显示方式重写）。

SDR++ 的显示要点（本文件按同等思路实现）：
  * 频谱整帧替换 + 帧间插值，不做逐点扫描的生长动画；
  * dB 网格：每 10 dB 一条横线并标数值，频率轴在底部标注；
  * 频谱下方填充渐隐色块，曲线高亮；峰值保持可叠加；
  * 瀑布用 SDR++ 同款色图（Classic / Classic Green / Inferno / Viridis /
    GQRX / Electric / Greyscale），带 gamma / 亮度；
  * 自动量程：按当前帧 dB 分布自动定 min/max（也可手动固定）；
  * 鼠标：滚轮缩放、左键拖动平移、单击对准频率、悬停显示频率与 dB。
"""
from __future__ import annotations

import array
import math
import time
import time as _time
from collections import deque
from typing import Deque, List, Optional, Tuple

from PyQt5.QtCore import QPointF, QRectF, QTimer, Qt, pyqtSignal

from app.core.freq_axis import (
    format_freq as _fmt_hz,
    format_span as _fmt_span,
    fraction_at_freq,
    freq_at_fraction,
    nice_div as _nice_div_impl,
    tick_values,
)
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt5.QtWidgets import QWidget

from .. import theme

COLORMAP_STOPS = {
    "Classic": ["#000020", "#000030", "#000050", "#000091", "#1E90FF", "#FFFFFF",
                "#FFFF00", "#FE6D16", "#FE6D16", "#FF0000", "#FF0000", "#C60000",
                "#9F0000", "#750000", "#4A0000"],
    "Classic Green": ["#000000", "#000030", "#002851", "#004993", "#009BE6", "#80FF80",
                      "#80FF80", "#FFA042", "#FF0000", "#C60000", "#9F0000", "#750000",
                      "#4A0000"],
    "Inferno": ["#000004", "#0b0724", "#220a4c", "#450a5c", "#6d0c5b", "#91145b",
                "#b61a53", "#d94b3e", "#f27c2d", "#fbaa2b", "#f6d746", "#f2f2a3", "#fcffa4"],
    "Viridis": ["#440154", "#482878", "#3E4A89", "#31688E", "#26828E", "#1F9E89",
                "#35B779", "#6DCD59", "#B4DE2C", "#FDE725"],
    "GQRX": ["#000000", "#0c0c2b", "#0b2e5e", "#0b5e8c", "#0f9d9d", "#3fbf62",
             "#a8d93a", "#f2e83a", "#f2a13a", "#e6602b", "#a81e1e", "#5e0b0b"],
    "Electric": ["#000000", "#000b2e", "#001a66", "#0033aa", "#0066ff", "#00ccff",
                 "#66ffff", "#ccffff", "#ff99ff", "#ff33cc", "#9900ff", "#330066"],
    "Greyscale": ["#000000", "#ffffff"],
}


def _hex_to_rgb(text: str) -> Tuple[int, int, int]:
    text = text.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def build_lut(stops: List[str], size: int = 256) -> List[Tuple[int, int, int]]:
    rgbs = [_hex_to_rgb(s) for s in stops]
    if len(rgbs) == 1:
        rgbs = rgbs * 2
    lut: List[Tuple[int, int, int]] = []
    for i in range(size):
        t = i / float(size - 1) * (len(rgbs) - 1)
        idx = min(len(rgbs) - 2, int(t))
        f = t - idx
        a, b = rgbs[idx], rgbs[idx + 1]
        lut.append((int(a[0] + (b[0] - a[0]) * f),
                    int(a[1] + (b[1] - a[1]) * f),
                    int(a[2] + (b[2] - a[2]) * f)))
    return lut


LUTS = {name: build_lut(stops) for name, stops in COLORMAP_STOPS.items()}

FREQ_DIVISIONS = (100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 25000,
                  50000, 100000, 250000, 500000)


def _nice_div(span: int) -> int:
    """刻度间隔（与坐标换算同源，见 app/core/freq_axis.py）。"""
    return _nice_div_impl(span)


class SpectrumWidget(QWidget):
    """SDR++ 风格的频谱 + 瀑布。"""

    tuned = pyqtSignal(int)
    spanChanged = pyqtSignal(int)
    centerPanned = pyqtSignal(int)
    ampChanged = pyqtSignal(float)
    levelChanged = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._data: List[int] = []
        self._peak: List[int] = []
        self._avg_buf: List[List[int]] = []
        self._waterfall: Deque[List[int]] = deque(maxlen=200)
        self._center = 14_074_000
        self._span = 50_000
        self._enabled = False
        self._dark = True
        self._peak_hold = True
        self._avg_count = 1
        self._mode_text = ""
        self._audio_band = False
        self._ref_db = 0
        self._range_db = 80.0
        self._min_db = -90.0
        self._max_db = 0.0
        self._auto_range = False
        self._amp_scale = 1.0        # 波形幅度（纵向增益）
        self._level_offset = 0.0     # 电平偏移（dB）
        self._gamma = 1.0
        self._brightness = 1.0
        self._cmap_name = "Classic"
        self._lut = LUTS[self._cmap_name]
        self._sdr_mode = True
        self._frame_interval = 0.0
        self._last_frame_ts = 0.0
        self._prev_full: List[int] = []
        self._cur_full: List[int] = []
        self._blend = 1.0
        self._sweep_mode = False
        self._smooth_on = True
        self._smooth_timer = QTimer(self)
        self._smooth_timer.setInterval(33)
        self._smooth_timer.timeout.connect(self._emit_blend)
        self._mouse_pos: Optional[QPointF] = None
        self._drag_origin: Optional[QPointF] = None
        self._drag_center = 0
        self._dragged = False
        self._pending_pan = 0
        # 瀑布渲染缓存：只在数据变化时重建 QImage，避免每帧 4 万次 setPixel
        self._wf_img: Optional[QImage] = None
        self._wf_buf = None
        self._wf_dirty = True
        self._wf_built_at = 0.0
        self._wf_build_ms = 0.0
        self._degraded = False
        self._wf_rows_seen = -1
        self._blend_tick = 0
        self._paint_ms = 0.0
        self._paint_count = 0
        self._last_repaint = 0.0
        self._repaint_interval = 0.04
        self._pending_update = False
        self._smoothing_alpha = 0.0
        self._smoothed: List[int] = []
        self._wf_rate = 20.0
        self._wf_next_row = 0.0

    def set_center_frequency(self, hz: int) -> None:
        self._center = int(hz)
        self.update()

    def center_frequency(self) -> int:
        return self._center

    def set_span(self, hz: int) -> None:
        self._span = max(1000, min(5_000_000, int(hz)))
        self.update()

    def span(self) -> int:
        return self._span

    def set_spectrum_enabled(self, on: bool) -> None:
        self._enabled = bool(on)
        if not self._enabled:
            self._data = []
            self._peak = []
            self._avg_buf = []
        self.update()

    def is_spectrum_enabled(self) -> bool:
        return self._enabled

    def set_waterfall_style(self, dark: bool) -> None:
        self._dark = bool(dark)
        self.update()

    def set_colormap(self, name: str) -> None:
        if name in LUTS:
            self._cmap_name = name
            self._lut = LUTS[name]
            self.update()

    def colormap(self) -> str:
        return self._cmap_name

    def set_palette_name(self, name: str) -> None:
        self.set_colormap(name)

    def palette_name(self) -> str:
        return self._cmap_name

    def set_range(self, min_db: float, max_db: float) -> None:
        self._min_db = float(min_db)
        self._max_db = max(float(min_db) + 5.0, float(max_db))
        self.update()

    def set_auto_range(self, on: bool) -> None:
        self._auto_range = bool(on)
        self.update()

    def set_smoothing_alpha(self, alpha: float) -> None:
        self._smoothing_alpha = max(0.0, min(0.95, float(alpha)))
        self._smoothed = []

    def set_waterfall_rate(self, rows_per_sec: float) -> None:
        self._wf_rate = max(1.0, min(60.0, float(rows_per_sec)))

    def set_amp_scale(self, scale: float) -> None:
        """波形幅度：1.0 正常，>1 放大（起伏更明显），<1 压缩。"""
        self._amp_scale = max(0.25, min(5.0, float(scale)))
        self.ampChanged.emit(self._amp_scale)
        self.update()

    def amp_scale(self) -> float:
        return self._amp_scale

    def set_level_offset(self, db: float) -> None:
        """电平偏移：正值把波形整体抬高，负值压低（单位 dB）。"""
        self._level_offset = max(-60.0, min(60.0, float(db)))
        self.levelChanged.emit(self._level_offset)
        self.update()

    def level_offset(self) -> float:
        return self._level_offset

    def nudge_amp(self, factor: float) -> None:
        self.set_amp_scale(self._amp_scale * factor)

    def nudge_level(self, db: float) -> None:
        self.set_level_offset(self._level_offset + db)

    def set_gamma(self, gamma: float) -> None:
        self._gamma = max(0.2, min(3.0, float(gamma)))
        self.update()

    def set_brightness(self, value: float) -> None:
        self._brightness = max(0.2, min(2.5, float(value)))
        self.update()

    def set_sdr_mode(self, on: bool) -> None:
        self._sdr_mode = bool(on)
        if not self._sdr_mode:
            self._prev_full = []
            self._cur_full = []

    def set_audio_band(self, on: bool) -> None:
        self._audio_band = bool(on)
        self.update()

    def set_ref_level(self, db: int) -> None:
        self._ref_db = int(db)
        self.update()

    def set_sweep_mode(self, on: bool) -> None:
        self._sweep_mode = bool(on)
        if self._sweep_mode and self._smooth_on:
            self._smooth_timer.start()
        else:
            self._smooth_timer.stop()
            self._prev_full = []
            self._cur_full = []

    def set_smoothing(self, on: bool) -> None:
        self._smooth_on = bool(on)
        if self._sweep_mode and self._smooth_on:
            self._smooth_timer.start()
        else:
            self._smooth_timer.stop()

    def set_mode_text(self, text: str) -> None:
        self._mode_text = str(text or "")
        self.update()

    def set_peak_hold(self, on: bool) -> None:
        self._peak_hold = bool(on)
        if not on:
            self._peak = []
        self.update()

    def set_average(self, count: int) -> None:
        self._avg_count = max(1, min(64, int(count)))
        self._avg_buf = []
        self.update()

    def clear(self) -> None:
        self._data = []
        self._peak = []
        self._avg_buf = []
        self._waterfall.clear()
        self._wf_img = None
        self._wf_dirty = True
        self.update()

    def _request_repaint(self) -> None:
        """重绘节流：最多 20 fps，避免和音频/CI-V 抢 GIL。"""
        now = _time.monotonic()
        if now - self._last_repaint >= self._repaint_interval:
            self._last_repaint = now
            self._pending_update = False
            self.update()
        elif not self._pending_update:
            self._pending_update = True
            QTimer.singleShot(int(self._repaint_interval * 1000), self._flush_repaint)

    def _flush_repaint(self) -> None:
        if not self._pending_update:
            return
        self._pending_update = False
        now = _time.monotonic()
        if now - self._last_repaint >= self._repaint_interval * 0.8:
            self._last_repaint = now
            self.update()

    def _normalize(self, values: List[int]) -> List[int]:
        if not values:
            return []
        n = len(values)
        if n == 160:
            return [max(0, min(160, int(v))) for v in values]
        # Catmull-Rom：24 个 S 表点 → 160 像素，用平滑曲线而不是直线，避免三角尖峰
        out: List[int] = []
        last = n - 1
        for i in range(160):
            pos = i * last / 159.0
            i0 = int(pos)
            f = pos - i0
            p0 = values[max(0, i0 - 1)]
            p1 = values[i0]
            p2 = values[min(last, i0 + 1)]
            p3 = values[min(last, i0 + 2)]
            v = 0.5 * ((2 * p1) + (-p0 + p2) * f +
                       (2 * p0 - 5 * p1 + 4 * p2 - p3) * f * f +
                       (-p0 + 3 * p1 - 3 * p2 + p3) * f * f * f)
            out.append(int(max(0, min(160, v))))
        return out

    def set_preview(self, values) -> None:
        """扫描过程中的中间帧：只更新曲线，绝不推进瀑布。

        【为什么不能推瀑布】中间帧每帧有 4~36 个（扫描越快越多）。旧实现按
        wf_rate(20/s) 给中间帧推行，一帧扫描就能推二十来行，瀑布被"半成品
        数据"灌爆：屏幕上是一团糊的滚动噪声（用户看到的就是"没有瀑布"），
        同时每推一行就触发一次全画布重绘，200 行 × 1200×520 的绘制量直接把
        UI 线程压死（用户看到的就是"界面严重卡到无响应"）。
        正确做法：瀑布只由 set_data 的「完整帧」推进，慢帧的视觉连续交给
        set_data 里的按时间补插行。
        """
        if not self._enabled or not values:
            return
        if self._sdr_mode:
            return
        self._data = self._normalize([int(v) for v in values])
        self._request_repaint()

    def set_data(self, values) -> None:
        if not self._enabled or not values:
            return
        row = self._normalize([int(v) for v in values])
        if self._avg_count > 1:
            self._avg_buf.append(row)
            if len(self._avg_buf) > self._avg_count:
                self._avg_buf.pop(0)
            row = [int(sum(col) / len(col)) for col in zip(*self._avg_buf)]
        if self._smoothing_alpha > 0.0:
            if len(self._smoothed) != len(row):
                self._smoothed = list(row)
            else:
                a = self._smoothing_alpha
                self._smoothed = [int(b + (a_ - b) * (1.0 - a))
                                  for a_, b in zip(row, self._smoothed)]
            row = list(self._smoothed)
        self._data = row
        if self._peak_hold:
            if not self._peak or len(self._peak) != len(row):
                self._peak = list(row)
            else:
                self._peak = [max(a, b) for a, b in zip(self._peak, row)]
        if self._sweep_mode:
            import time as _t
            now = _t.monotonic()
            if self._last_frame_ts:
                self._frame_interval = max(0.05, min(5.0, now - self._last_frame_ts))
            self._last_frame_ts = now
            self._prev_full = list(self._cur_full) if len(self._cur_full) == len(row) else list(row)
            self._cur_full = list(row)
            self._blend = 0.0
        # 按时间补插行：慢帧（S 表扫描一帧可能上百 ms 到数秒）时，若每帧只推
        # 一行，瀑布就是"一格一格跳"。恢复按"距上一帧过了几个行周期"补插过渡行，
        # 让慢帧也连续滚动。上限放温和：每帧最多补 8 行、积压总量最多 32 行，
        # 避免一次补插冲掉整屏（旧实现最多补 16 行且无积压上限）。
        now = time.monotonic()
        prev_ts = getattr(self, "_last_full_ts", 0.0)
        self._last_full_ts = now
        interval = 1.0 / max(1.0, self._wf_rate)
        emulate = 1
        if prev_ts > 0.0 and interval > 0.0:
            due = int((now - prev_ts) / interval) - 1
            backlog = min(32, int(getattr(self, "_wf_backlog", 0)) + max(0, due))
            pad = min(8, backlog)
            self._wf_backlog = max(0, backlog - pad)
            emulate = 1 + pad
        prev_row = None
        try:
            if self._waterfall and len(self._waterfall[0]) == len(row):
                prev_row = self._waterfall[0]
        except Exception:  # noqa: BLE001
            prev_row = None
        for k in range(emulate):
            if prev_row is not None and k < emulate - 1:
                t = (k + 1) / float(emulate)
                self._waterfall.appendleft(
                    [int(a + (b - a) * t) for a, b in zip(prev_row, row)])
            else:
                self._waterfall.appendleft(list(row))
        self._wf_dirty = True
        self._request_repaint()

    def _emit_blend(self) -> None:
        if not (self._smooth_on and self._sweep_mode):
            return
        if not self._cur_full or len(self._prev_full) != len(self._cur_full):
            return
        if self._blend >= 1.0:
            return
        if self._sdr_mode:
            # 按"距上一帧过去多久"推进：帧越密步长越大，曲线更快跟上新数据
            interval = self._frame_interval or 1.0
            step = max(0.05, min(1.0, 0.033 / max(0.08, interval)))
        else:
            step = 0.18
        self._blend = min(1.0, self._blend + step)
        t = self._blend
        row = [int(a + (b - a) * t) for a, b in zip(self._prev_full, self._cur_full)]
        if self._sdr_mode:
            self._data = row
        now = _time.monotonic()
        interval = 1.0 / max(1.0, self._wf_rate)
        # 与 set_data 的"按时间补插行"协调：补插推进统一由 set_data 负责，
        # 这里只在距上次推进满一个行周期时才追加过渡行，否则两处同时推会让
        # 瀑布出现双推/重影。以"视觉连续"优先——宁可少推一行，也不重复推。
        if now >= self._wf_next_row and (now - getattr(self, "_last_full_ts", 0.0)) >= interval:
            self._wf_next_row = now + interval
            self._waterfall.appendleft(row)
            self._wf_dirty = True
        self._request_repaint()

    def _db_of(self, value: int) -> float:
        return self._ref_db - (1.0 - max(0, min(160, value)) / 160.0) * self._range_db

    def _auto_range_now(self) -> Tuple[float, float]:
        if not self._data:
            return self._min_db, self._max_db
        vals = sorted(self._db_of(v) for v in self._data)
        lo = vals[int(len(vals) * 0.02)]
        hi = vals[max(0, int(len(vals) * 0.995) - 1)]
        if hi - lo < 10.0:
            hi = lo + 10.0
        return lo - 5.0, hi + 3.0

    def _norm_of(self, db: float, lo: float, hi: float) -> float:
        span = (hi - lo) or 1.0
        norm = (db - lo) / span
        norm = (norm - 0.5) * self._amp_scale + 0.5 + self._level_offset / span
        return max(0.0, min(1.0, norm))

    def _eff_range(self) -> Tuple[float, float]:
        if self._auto_range:
            return self._auto_range_now()
        return self._min_db, self._max_db

    def _color_for_db(self, db: float, lo: float, hi: float) -> Tuple[int, int, int]:
        t = 0.0 if hi <= lo else (db - lo) / (hi - lo)
        t = max(0.0, min(1.0, t))
        if self._gamma != 1.0:
            t = t ** self._gamma
        t = max(0.0, min(1.0, t * self._brightness))
        return self._lut[int(t * (len(self._lut) - 1))]

    def paintEvent(self, _event):  # noqa: N802
        _t0 = _time.monotonic()
        try:
            self._paint_impl()
        finally:
            dt = (_time.monotonic() - _t0) * 1000.0
            self._paint_count += 1
            self._paint_ms += (dt - self._paint_ms) * 0.1
            # 自适应：单帧超过 10 ms 就降帧到 15/12 fps，恢复后再回到 20 fps
            if dt > 10.0:
                self._repaint_interval = min(0.2, self._repaint_interval * 1.15)
            elif dt < 5.0 and self._repaint_interval > 0.05:
                self._repaint_interval = max(0.05, self._repaint_interval * 0.97)
            # 自适应降级：绘制或瀑布重建太慢（强信号/弱机）时，减少历史行数
            heavy = (self._paint_ms > 9.0) or (self._wf_build_ms > 14.0)
            if heavy and not self._degraded:
                self._degraded = True
                self._waterfall = deque(list(self._waterfall)[:120], maxlen=120)
                self._wf_img = None
                self._wf_dirty = True
            elif not heavy and self._degraded and self._paint_ms < 5.0 and self._wf_build_ms < 8.0:
                self._degraded = False
                self._waterfall = deque(list(self._waterfall)[:200], maxlen=200)

    def _paint_impl(self):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect())
        p.fillRect(rect, QColor(theme.BG))
        if not self._enabled:
            p.setPen(QColor(theme.TEXT_FAINT))
            f = p.font()
            f.setPointSize(10)
            p.setFont(f)
            p.drawText(rect, Qt.AlignCenter, "频谱未开启")
            return
        margin_l, margin_r, margin_t, margin_b = 46, 10, 24, 18
        inner = QRectF(rect.left() + margin_l, rect.top() + margin_t,
                       rect.width() - margin_l - margin_r,
                       rect.height() - margin_t - margin_b)
        wf_ratio = 0.42
        spec_rect = QRectF(inner.left(), inner.top(), inner.width(), inner.height() * (1 - wf_ratio))
        wf_rect = QRectF(inner.left(), inner.top() + inner.height() * (1 - wf_ratio),
                         inner.width(), inner.height() * wf_ratio)
        lo, hi = self._eff_range()
        self._draw_grid(p, spec_rect, wf_rect, lo, hi)
        self._draw_spectrum(p, spec_rect, lo, hi)
        self._draw_waterfall(p, wf_rect, lo, hi)
        self._draw_header(p, rect)
        self._draw_cursor(p, spec_rect, wf_rect, lo, hi)

    def _draw_grid(self, p: QPainter, spec: QRectF, wf: QRectF, lo: float, hi: float) -> None:
        p.setPen(QPen(QColor(theme.GRID), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(spec)
        p.drawRect(wf)
        f = p.font()
        f.setPointSize(7)
        p.setFont(f)
        db = hi
        while db > lo:
            y = spec.top() + (hi - db) / (hi - lo) * spec.height()
            p.setPen(QPen(QColor(theme.GRID), 1, Qt.DotLine))
            p.drawLine(QPointF(spec.left(), y), QPointF(spec.right(), y))
            p.setPen(QColor(theme.TEXT_FAINT))
            p.drawText(QRectF(2, y - 7, 42, 14), Qt.AlignRight | Qt.AlignVCenter,
                       "%d" % int(round(db)))
            db -= 10.0
        if self._audio_band:
            for k in range(0, 5):
                frac = k / 4.0
                px = spec.left() + frac * spec.width()
                p.setPen(QPen(QColor(theme.GRID), 1, Qt.DotLine))
                p.drawLine(QPointF(px, spec.top()), QPointF(px, wf.bottom()))
                khz = (frac - 0.5) * 48.0
                p.setPen(QColor(theme.TEXT_FAINT))
                p.drawText(QRectF(px - 34, wf.bottom() + 2, 68, 14), Qt.AlignCenter,
                           "%+.1f kHz" % khz)
            return
        # 刻度、光标、峰值共用 freq_at_fraction / fraction_at_freq（单位统一 kHz）
        for hz in tick_values(self._center, self._span):
            px = spec.left() + fraction_at_freq(self._center, self._span, hz) * spec.width()
            p.setPen(QPen(QColor(theme.GRID), 1, Qt.DotLine))
            p.drawLine(QPointF(px, spec.top()), QPointF(px, wf.bottom()))
            p.setPen(QColor(theme.TEXT_FAINT))
            p.drawText(QRectF(px - 34, wf.bottom() + 2, 68, 14), Qt.AlignCenter,
                       _fmt_hz(hz, decimals=0))

    def _draw_spectrum(self, p: QPainter, rect: QRectF, lo: float, hi: float) -> None:
        if not self._data:
            return
        n = len(self._data)
        pts: List[QPointF] = []
        for i, v in enumerate(self._data):
            db = self._db_of(v)
            y = rect.bottom() - self._norm_of(db, lo, hi) * rect.height()
            x = rect.left() + i / (n - 1.0) * rect.width()
            pts.append(QPointF(x, max(rect.top(), min(rect.bottom(), y))))
        path = QPainterPath(QPointF(pts[0].x(), rect.bottom()))
        for pt in pts:
            path.lineTo(pt)
        path.lineTo(pts[-1].x(), rect.bottom())
        path.closeSubpath()
        grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
        _c = self._lut[len(self._lut) // 2]
        base = QColor(int(_c[0]), int(_c[1]), int(_c[2]))
        top = QColor(base)
        top.setAlpha(190)
        bottom = QColor(base)
        bottom.setAlpha(20)
        grad.setColorAt(0.0, top)
        grad.setColorAt(1.0, bottom)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(path)
        p.setPen(QPen(QColor(theme.ACCENT), 1.4))
        p.setBrush(Qt.NoBrush)
        line_path = QPainterPath(pts[0])
        for pt in pts[1:]:
            line_path.lineTo(pt)
        p.drawPath(line_path)
        if self._data:
            peak_v = max(self._data)
            if peak_v > 0:
                idx = self._data.index(peak_v)
                px = rect.left() + idx / (n - 1.0) * rect.width()
                db = self._db_of(peak_v)
                py = rect.bottom() - self._norm_of(db, lo, hi) * rect.height()
                p.setPen(QPen(QColor(theme.WARN), 1.4))
                p.drawLine(QPointF(px, py), QPointF(px, rect.top() + 2))
                if self._audio_band:
                    peak_text = "%.1f kHz" % (idx / (n - 1.0) * 24.0)
                else:
                    peak_text = _fmt_hz(
                        freq_at_fraction(self._center, self._span, idx / (n - 1.0)))
                p.drawText(QPointF(min(rect.right() - 120, px + 4), rect.top() + 12), peak_text)
        if self._peak_hold and self._peak and len(self._peak) == n:
            p.setPen(QPen(QColor(theme.WARN), 1, Qt.DashLine))
            peak_pts = []
            for i, v in enumerate(self._peak):
                db = self._db_of(v)
                y = rect.bottom() - self._norm_of(db, lo, hi) * rect.height()
                x = rect.left() + i / (n - 1.0) * rect.width()
                peak_pts.append(QPointF(x, max(rect.top(), min(rect.bottom(), y))))
            pp = QPainterPath(peak_pts[0])
            for pt in peak_pts[1:]:
                pp.lineTo(pt)
            p.drawPath(pp)

    def _build_color_table(self, lo: float, hi: float) -> List[int]:
        """值 0..160 → 打包成 0xAARRGGBB 的颜色表（每次重建图像只算 161 次）。"""
        span = (hi - lo) or 1.0
        table: List[int] = []
        n = len(self._lut) - 1
        for v in range(161):
            db = self._db_of(v)
            t = (db - lo) / span
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            if self._gamma != 1.0:
                t = t ** self._gamma
            t *= self._brightness
            if t > 1.0:
                t = 1.0
            r, g, b = self._lut[int(t * n)]
            table.append((0xFF << 24) | (r << 16) | (g << 8) | b)
        return table

    def _draw_waterfall(self, p: QPainter, rect: QRectF, lo: float, hi: float) -> None:
        rows = self._waterfall
        if not rows:
            return
        now = _time.monotonic()
        need = (self._wf_img is None or self._wf_dirty or
                self._wf_rows_seen != len(rows))
        # 最多每 60 ms 重建一次，且只在真的需要时重建
        if need and (now - self._wf_built_at) >= 0.1:
            self._rebuild_waterfall(lo, hi)
        if self._wf_img is None:
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.drawImage(rect, self._wf_img)
        p.setRenderHint(QPainter.Antialiasing, True)

    def _rebuild_waterfall(self, lo: float, hi: float) -> None:
        t0 = _time.monotonic()
        try:
            self._rebuild_waterfall_impl(lo, hi)
        finally:
            self._wf_build_ms += ((_time.monotonic() - t0) * 1000.0 - self._wf_build_ms) * 0.2

    def _rebuild_waterfall_impl(self, lo: float, hi: float) -> None:
        rows = list(self._waterfall)
        if not rows:
            self._wf_img = None
            return
        h = len(rows)
        w = len(rows[0])
        if w == 0:
            self._wf_img = None
            return
        table = self._build_color_table(lo, hi)
        buf = array.array("I")
        try:
            for row in rows:
                buf.extend([table[v] for v in row])
        except Exception:  # noqa: BLE001
            return
        self._wf_buf = buf.tobytes()
        self._wf_img = QImage(self._wf_buf, w, h, w * 4, QImage.Format_RGB32)
        self._wf_dirty = False
        self._wf_rows_seen = h
        self._wf_built_at = _time.monotonic()

    def _draw_header(self, p: QPainter, rect: QRectF) -> None:
        f = p.font()
        f.setPointSize(8)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_DIM))
        if self._audio_band:
            text = "音频频谱 0~24 kHz（128 条 · 实时）"
        else:
            text = "中心 %s  跨度 %s" % (_fmt_hz(self._center), _fmt_span(self._span))
        if self._mode_text:
            text = "%s  ·  %s" % (self._mode_text, text)
        p.drawText(QRectF(rect.left() + 52, rect.top() + 4, rect.width() - 60, 16),
                   Qt.AlignRight | Qt.AlignVCenter, text)

    def _draw_cursor(self, p: QPainter, spec: QRectF, wf: QRectF, lo: float, hi: float) -> None:
        if self._mouse_pos is None:
            return
        x = self._mouse_pos.x()
        if x < spec.left() or x > spec.right():
            return
        p.setPen(QPen(QColor(theme.ACCENT), 1, Qt.DotLine))
        p.drawLine(QPointF(x, spec.top()), QPointF(x, wf.bottom()))
        hz = freq_at_fraction(self._center, self._span,
                              (x - spec.left()) / spec.width())
        if self._data:
            idx = int((x - spec.left()) / spec.width() * (len(self._data) - 1))
            idx = max(0, min(len(self._data) - 1, idx))
            db = self._db_of(self._data[idx])
            label = "%s   %.0f dB" % (_fmt_hz(hz), db)
        else:
            label = _fmt_hz(hz)
        f = p.font()
        f.setPointSize(8)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT))
        p.drawText(QPointF(min(spec.right() - 150, x + 6), spec.top() + 14), label)

    def mouseMoveEvent(self, event):  # noqa: N802
        self._mouse_pos = event.pos()
        if self._drag_origin is not None:
            dx = event.pos().x() - self._drag_origin.x()
            if abs(dx) > 3:
                self._dragged = True
            hz = int(self._drag_center - dx / max(1.0, self.width() - 56) * self._span)
            self.set_center_frequency(hz)
            self._pending_pan = hz
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._drag_origin = event.pos()
            self._drag_center = self._center
            self._dragged = False

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() != Qt.LeftButton or self._drag_origin is None:
            return
        if self._dragged:
            if self._pending_pan:
                self.centerPanned.emit(self._pending_pan)
        else:
            inner_l = 46
            width = max(1.0, self.width() - 56)
            x = event.pos().x() - inner_l
            hz = freq_at_fraction(self._center, self._span, x / width)
            self.tuned.emit(hz)
        self._drag_origin = None

    def leaveEvent(self, _event):  # noqa: N802
        self._mouse_pos = None
        self.update()

    def wheelEvent(self, event):  # noqa: N802
        delta = event.angleDelta().y()
        if delta == 0:
            return
        mods = event.modifiers()
        if mods & Qt.ControlModifier:          # Ctrl+滚轮：波形幅度
            self.nudge_amp(0.9 if delta > 0 else 1.1)
            return
        if mods & Qt.ShiftModifier:            # Shift+滚轮：电平高低
            self.nudge_level(-2.0 if delta > 0 else 2.0)
            return
        factor = 0.8 if delta > 0 else 1.25
        new_span = int(max(1000, min(5_000_000, self._span * factor)))
        if new_span != self._span:
            self.set_span(new_span)
            self.spanChanged.emit(new_span)

    @staticmethod
    def _format_mhz(hz: int) -> str:
        return "%.6f" % (hz / 1e6) if hz < 100_000_000 else "%.3f" % (hz / 1e6)

    @staticmethod
    def _format_span(span: int) -> str:
        if span >= 1_000_000:
            return "%.1f MHz" % (span / 1e6)
        if span >= 1000:
            return "%.0f kHz" % (span / 1e3)
        return "%d Hz" % span
