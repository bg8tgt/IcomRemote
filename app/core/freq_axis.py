# -*- coding: utf-8 -*-
"""频谱频率坐标换算（纯逻辑，无 Qt 依赖）。

刻度、光标读数、峰值标注必须共用这里的换算，保证"标在 500 kHz 的点就是 500 kHz"。
单位统一：<1 MHz 用 kHz，>=1 MHz 用 MHz。
"""
from __future__ import annotations

import math

FREQ_DIVISIONS = (100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 25000,
                  50000, 100000, 250000, 500000)


def axis_bounds(center, span):
    """返回 (lo, hi)：扫描器实际下发的起止频率。"""
    span = max(1, int(span))
    center = int(center)
    lo = center - span // 2
    return lo, lo + span


def freq_at_fraction(center, span, frac):
    """横向比例 0..1 -> Hz（光标、峰值、点击共用）。"""
    lo, hi = axis_bounds(center, span)
    return int(round(lo + float(frac) * (hi - lo)))


def fraction_at_freq(center, span, hz):
    """Hz -> 横向比例 0..1（刻度线定位共用）。"""
    lo, hi = axis_bounds(center, span)
    width = hi - lo
    if width <= 0:
        return 0.0
    return (float(hz) - lo) / float(width)


def nice_div(span):
    """按跨度挑一个合适的刻度间隔。"""
    want = max(1.0, int(span) / 5.0)
    for d in FREQ_DIVISIONS:
        if d >= want:
            return d
    return FREQ_DIVISIONS[-1]


def tick_values(center, span, div=None):
    """返回落在 [lo, hi] 内的全部刻度频率（Hz，升序）。"""
    lo, hi = axis_bounds(center, span)
    div = int(div or nice_div(span))
    if div <= 0:
        return []
    first = int(math.ceil(lo / float(div))) * div
    out = []
    v = first
    while v <= hi:
        out.append(int(v))
        v += div
    return out


def format_freq(hz, decimals=1):
    """统一频率标注：<1 MHz 用 kHz，>=1 MHz 用 MHz。"""
    hz = int(round(hz))
    if abs(hz) >= 1000000:
        return "%.4f MHz" % (hz / 1e6)
    return "%.*f kHz" % (int(decimals), hz / 1e3)


def format_span(span):
    span = int(span)
    if span >= 1000000:
        return "%.1f MHz" % (span / 1e6)
    if span >= 1000:
        return "%.0f kHz" % (span / 1e3)
    return "%d Hz" % span
