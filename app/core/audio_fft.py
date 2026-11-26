# -*- coding: utf-8 -*-
"""音频频谱（AF 频谱）：对接收音频做 FFT，给出真正的实时频谱。

用途：IC-7100 这类没有内置频谱的机型，用"音频"也能看到连续实时频谱
（±12 kHz 带宽，覆盖 SSB/CW/AM 的可听范围），刷新率 15~25 fps，
不移动电台频率、不影响守听——这是 S 表扫描做不到的。
"""
from __future__ import annotations

import math
import struct
from typing import List

RATE = 48000
N = 512                      # FFT 点数（≈10.7 ms 窗，频率分辨率 93.75 Hz）
BINS = 128                   # 输出条数
DB_FLOOR = -100.0
DB_CEIL = 0.0


def _hann(n: int) -> List[float]:
    return [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (n - 1)) for i in range(n)]


HANN = _hann(N)
BITREV = [int(format(i, "0%db" % int(math.log2(N)))[::-1], 2) for i in range(N)]


def _fft(a: List[complex], b: List[complex]) -> None:
    """就地迭代 FFT（radix-2）。"""
    for i in range(N):
        j = BITREV[i]
        if i < j:
            a[i], a[j] = a[j], a[i]
            b[i], b[j] = b[j], b[i]
    size = 2
    while size <= N:
        half = size // 2
        ang = -2.0 * math.pi / size
        wlen_r = math.cos(ang)
        wlen_i = math.sin(ang)
        for start in range(0, N, size):
            wr, wi = 1.0, 0.0
            for k in range(half):
                i1 = start + k
                i2 = i1 + half
                tr = a[i2] * wr - b[i2] * wi
                ti = a[i2] * wi + b[i2] * wr
                a[i2] = a[i1] - tr
                b[i2] = b[i1] - ti
                a[i1] += tr
                b[i1] += ti
                wr, wi = wr * wlen_r - wi * wlen_i, wr * wlen_i + wi * wlen_r
        size *= 2


class AudioSpectrum:
    """累积接收音频，按 128 条输出 0..160 的幅度（与频谱控件一致）。"""

    def __init__(self):
        self._buf = [0.0] * N
        self._acc = b""

    def feed(self, pcm: bytes) -> None:
        if not pcm:
            return
        self._acc += pcm
        need = N * 2
        if len(self._acc) > need * 4:
            self._acc = self._acc[-need * 2:]
        if len(self._acc) < need:
            return
        # 只取最新 need 字节（若积压过多先裁掉，保证低延迟）
        if len(self._acc) > need * 3:
            self._acc = self._acc[-need * 2:]
        chunk = self._acc[-need:]
        try:
            mono = struct.unpack("<%dh" % N, chunk)
        except struct.error:
            return
        self._buf = [mono[i] / 32768.0 for i in range(N)]

    def spectrum(self) -> List[int]:
        re = [self._buf[i] * HANN[i] for i in range(N)]
        im = [0.0] * N
        _fft(re, im)
        half = N // 2
        step = max(1, half // BINS)
        out: List[int] = []
        for b in range(BINS):
            lo = b * step
            hi = min(half, lo + step)
            peak = 0.0
            for k in range(lo, hi):
                m2 = re[k] * re[k] + im[k] * im[k]
                if m2 > peak:
                    peak = m2
            mag = math.sqrt(peak) * 2.0 / N
            db = 20.0 * math.log10(mag + 1e-9)
            amp = (db - DB_FLOOR) / (DB_CEIL - DB_FLOOR) * 160.0
            out.append(int(max(0, min(160, amp))))
        return out

    @staticmethod
    def freq_of_bin(index: int, bins: int = BINS) -> float:
        """条形序号 → 音频频率（Hz），用于标注峰值。"""
        half = RATE / 2.0
        return (index + 0.5) * half / bins
