# -*- coding: utf-8 -*-
"""频率扫描（参考 SDR# FrequencyScanner 的用法）。

按步进在 [起始, 结束] 区间内移动频率，逐点读 S 表；超过阈值就停下并回报，
再按"继续"从下一个点接着扫。与 S 表扫描共用后端接口，不依赖具体连接方式。
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Optional

RAW_MAX = 16383.0


class FrequencyScanner(threading.Thread):
    def __init__(self, backend, start_hz: int, end_hz: int, step_hz: int,
                 threshold_pct: int = 40, dwell_ms: int = 60,
                 on_move: Optional[Callable[[int], None]] = None,
                 on_found: Optional[Callable[[int, int], None]] = None,
                 on_state: Optional[Callable[[bool], None]] = None):
        super().__init__(daemon=True, name="FrequencyScanner")
        self.backend = backend
        lo, hi = sorted((int(start_hz), int(end_hz)))
        self.lo = max(10_000, lo)
        self.hi = max(self.lo + 100, hi)
        self.step = max(10, int(step_hz))
        self.threshold = max(1.0, min(100.0, float(threshold_pct))) / 100.0 * RAW_MAX
        self.dwell = max(0.0, min(1.0, dwell_ms / 1000.0))
        self.on_move = on_move or (lambda _f: None)
        self.on_found = on_found or (lambda _f, _l: None)
        self.on_state = on_state or (lambda _v: None)
        self._stop = threading.Event()
        self._resume = threading.Event()
        self._resume.set()
        self.found_hz = 0

    def stop(self):
        self._stop.set()
        self._resume.set()

    def resume(self):
        self.found_hz = 0
        self._resume.set()

    @property
    def paused(self) -> bool:
        return not self._resume.is_set()

    def run(self):
        try:
            if hasattr(self.backend, "pause_poll"):
                self.backend.pause_poll(True)
            if hasattr(self.backend, "set_throttle"):
                try:
                    self.backend.set_throttle(0.008)
                except Exception:  # noqa: BLE001
                    pass
            self.on_state(True)
            freq = self.lo
            while not self._stop.is_set():
                if not self._resume.is_set():
                    time.sleep(0.05)
                    continue
                self.on_move(freq)
                try:
                    self.backend.set_frequency(freq)
                    if self.dwell:
                        time.sleep(self.dwell)
                    raw = 0
                    if hasattr(self.backend, "read_meter_once"):
                        raw = self.backend.read_meter_once(timeout=0.12) or 0
                except Exception:  # noqa: BLE001
                    raw = 0
                if raw >= self.threshold and not self._stop.is_set():
                    self.found_hz = freq
                    self._resume.clear()
                    self.on_found(freq, int(raw))
                    continue
                freq += self.step
                if freq > self.hi:
                    freq = self.lo
        finally:
            try:
                if hasattr(self.backend, "set_throttle"):
                    self.backend.set_throttle(0.035)
            except Exception:  # noqa: BLE001
                pass
            try:
                if hasattr(self.backend, "pause_poll"):
                    self.backend.pause_poll(False)
            except Exception:  # noqa: BLE001
                pass
            self.on_state(False)
