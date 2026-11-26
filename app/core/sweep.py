# -*- coding: utf-8 -*-
"""通用频谱：用 S 表逐点扫描（适用于没有内置频谱的电台，如 IC-7100）。

原理：按固定步进把电台频率依次挪到每个频点，读一次 S 表（CI-V 15 02），
再把这些读数当作频谱幅度画出来。不是真频谱（没有分辨率带宽），
但在任何支持 CI-V 的 Icom 电台上都能用。

速度（快速模式，默认开）
------------------------
* 扫描期间把 CI-V 节流从 35ms 临时降到 6ms；
* 不再固定 sleep：发完频率立刻读 S 表，**收到回包就进入下一点**；
* 回包超时（默认 120ms）才跳过该点；
* 默认 40 点，一帧约 1~2 秒（19200 波特率），115200 更快。

限制：
  * 读数来自 S 表，动态范围与选择性取决于电台的 S 表/AGC；
  * 扫描过程中电台频率会被临时改动（结束后恢复原频率，并可选静音）。
"""
from __future__ import annotations

import threading
import time
from typing import Callable, List, Optional

from . import civ


class SweepScanner(threading.Thread):
    """按步进扫描 S 表生成一帧频谱。"""

    def __init__(self, backend, center_hz: int, span_hz: int, points: int = 24,
                 dwell_ms: int = 0, on_frame: Optional[Callable[[List[int]], None]] = None,
                 on_partial: Optional[Callable[[List[int]], None]] = None,
                 on_progress: Optional[Callable[[int], None]] = None,
                 on_state: Optional[Callable[[bool], None]] = None,
                 restore_freq: Optional[int] = None,
                 mute_af: Optional[int] = None,
                 fast: bool = True,
                 baseline: Optional[List[int]] = None):
        super().__init__(daemon=True, name="SweepScanner")
        self.backend = backend
        self.center = int(center_hz)
        self.span = max(1000, int(span_hz))
        self.points = max(8, min(200, int(points)))
        self.fast = bool(fast)
        # 快速模式：dwell_ms 是"等回包的最长时间"；慢速模式沿用固定驻留
        # 驻留下限 15 ms：旧版钳到 120 ms，121 点一帧要 14.5 s，瀑布一行等 14 s，
        # 反而比不扫描更不连续。每点 3 次采样自然耗时 20~40 ms 足够等回包；
        # "视觉连续"交给瀑布控件按时间补插行（spectrum.set_data），不靠拖慢扫描。
        self.dwell_ms = max(15, min(300, int(dwell_ms)))
        self.on_frame = on_frame or (lambda _v: None)
        self.on_partial = on_partial or self.on_frame
        self.on_progress = on_progress or (lambda _v: None)
        self.on_state = on_state or (lambda _v: None)
        self.restore_freq = restore_freq
        self.mute_af = mute_af
        self._stop = threading.Event()
        self._af_saved: Optional[int] = None
        self.last_frame_ms = 0
        self.baseline = list(baseline or [])

    # ---- 控制 ----
    def stop(self):
        self._stop.set()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    # ---- 主循环 ----
    def run(self):
        backend = self.backend
        started = time.monotonic()
        old_throttle = None
        try:
            if hasattr(backend, "pause_poll"):
                backend.pause_poll(True)
            if self.fast and hasattr(backend, "set_throttle"):
                old_throttle = getattr(backend, "throttle", 0.035)
                backend.set_throttle(0.005)
            if self.mute_af is not None:
                self._af_saved = int(self.mute_af)
                backend.set_af(0)
                time.sleep(0.01)

            n = self.points
            step = self.span / float(n - 1)
            start = self.center - self.span // 2
            timeout = (self.dwell_ms / 1000.0) if self.fast else 0.35
            if self.fast and timeout <= 0:
                timeout = 0.07
            values: List[int] = []
            self.on_state(True)
            for i in range(n):
                if self._stop.is_set():
                    break
                freq = int(start + step * i)
                backend.set_frequency(freq)
                # 单点采样 3 次取中值：抑制偶发的回包超时/毛刺，瀑布才连续
                raw = 0
                if hasattr(backend, "read_meter_once"):
                    samples = []
                    for _k in range(3):
                        if self._stop.is_set():
                            break
                        if self.fast:
                            time.sleep(self.dwell_ms / 1000.0 / 3.0)
                            samples.append(
                                backend.read_meter_once(timeout=min(0.05, timeout)) or 0)
                        else:
                            time.sleep(self.dwell_ms / 1000.0 / 3.0)
                            samples.append(backend.read_meter_once(timeout=0.35) or 0)
                    if samples:
                        srt = sorted(int(v) for v in samples)
                        raw = srt[len(srt) // 2]
                # S 表线性值动态范围太大，开方压缩让 S1~S5 的噪声底也看得见
                ratio = max(0.0, min(1.0, raw / 16383.0))
                values.append(int(max(0, min(160, round((ratio ** 0.5) * 160)))))

                # 中间帧只用来"扫描线推进"，一帧最多 4 个：每多发一个就要重绘
                # 一次全画布，发得太密 UI 线程会被压死（实测卡到无响应）。
                step_emit = max(1, n // 4)
                if i % step_emit == 0:
                    self.on_partial(self._pad(values, n))
                    self.on_progress(int(100 * (i + 1) / n))
            if not self._stop.is_set():
                self.last_frame_ms = int((time.monotonic() - started) * 1000)
                self.on_frame(self._pad(values, n))
                self.on_progress(100)
        finally:
            try:
                if self._af_saved is not None:
                    self.backend.set_af(self._af_saved)
                if self.restore_freq:
                    self.backend.set_frequency(int(self.restore_freq))
            except Exception:
                pass
            if old_throttle is not None:
                try:
                    self.backend.set_throttle(old_throttle)
                except Exception:
                    pass
            try:
                if hasattr(self.backend, "pause_poll"):
                    self.backend.pause_poll(False)
            except Exception:
                pass
            self.on_state(False)

    @staticmethod
    def _pad(values: List[int], total: int) -> List[int]:
        """未扫到的点用最近值填充（用 0 会在瀑布图上留下黑带）。"""
        if len(values) >= total:
            return list(values[:total])
        if not values:
            return [0] * total
        return list(values) + [int(values[-1])] * (total - len(values))


def svalue_to_percent(raw: int, scale: Optional[List[int]] = None) -> float:
    return civ.meter_percent(scale or [], int(raw))
