# -*- coding: utf-8 -*-
"""电台模拟器：无真机时用于自检与演示。

SimRadio 解析 CI-V 命令并生成回应（频率/模式/双频/表头/PTT/频谱/CW），
被 LanServer（演示模式后端）与单元测试复用。
"""
from __future__ import annotations

import math
import random
import time
from typing import Callable, List, Optional

from . import civ

BAND_FREQS = [1_810_000, 3_573_000, 7_074_000, 10_136_000, 14_074_000, 18_100_000,
              21_074_000, 24_915_000, 28_074_000, 50_313_000, 144_174_000, 430_450_000]

METER_SUBS = civ.METER_SUBS


class SimRadio:
    """最小可用的 Icom 电台模型。"""

    def __init__(self, addr: int = 0x94, model_code: int = 0x94, name: str = "IC-7300"):
        self.addr = addr
        self.model_code = model_code
        self.name = name
        # 双频：主/副各自保存频率与模式
        self.main_freq = 7_074_000
        self.sub_freq = 14_074_000
        self.main_mode = (0x01, 1)
        self.sub_mode = (0x01, 1)
        self.vfo = "A"                 # 当前操作的 VFO
        self.dual = True
        self.ptt = False
        self.split = False
        self.split_offset = 0
        self.af = 128
        self.rf = 200
        self.sql = 40
        self.tx_power = 200
        self.keyer_speed = 20
        self.break_in = False
        self.compressor = False
        self.monitor = False
        self.vox = False
        self.apf = False
        self.tuner = 0
        self.antenna = 1
        self._t0 = time.monotonic()
        self._raw_listeners: List[Callable[[bytes], None]] = []
        self._scope_on = False
        self._last_cw = ""

    # ---- 属性 ----
    @property
    def freq(self) -> int:
        return self.main_freq if self.vfo == "A" else self.sub_freq

    @freq.setter
    def freq(self, value: int) -> None:
        if self.vfo == "A":
            self.main_freq = value
        else:
            self.sub_freq = value

    @property
    def mode(self) -> int:
        return self.main_mode[0] if self.vfo == "A" else self.sub_mode[0]

    @mode.setter
    def mode(self, value: int) -> None:
        if self.vfo == "A":
            self.main_mode = (value, self.main_mode[1])
        else:
            self.sub_mode = (value, self.sub_mode[1])

    @property
    def filter_no(self) -> int:
        return self.main_mode[1] if self.vfo == "A" else self.sub_mode[1]

    @filter_no.setter
    def filter_no(self, value: int) -> None:
        if self.vfo == "A":
            self.main_mode = (self.main_mode[0], value)
        else:
            self.sub_mode = (self.sub_mode[0], value)

    # ---- 订阅 ----
    def attach(self, callback: Callable[[bytes], None]):
        self._raw_listeners.append(callback)

    def detach(self, callback: Callable[[bytes], None]):
        if callback in self._raw_listeners:
            self._raw_listeners.remove(callback)

    def _respond(self, payload: bytes):
        frame = bytes([0xFE, 0xFE, civ.CONTROLLER_ADDR, self.addr]) + payload + b"\xFD"
        for cb in list(self._raw_listeners):
            try:
                cb(frame)
            except Exception:
                pass

    # ---- 表头 ----
    def s_meter(self) -> int:
        t = time.monotonic() - self._t0
        base = 3000 + 2400 * math.sin(t * 0.7) + 900 * math.sin(t * 2.3) + random.randint(-400, 400)
        return max(0, min(16383, int(base)))

    def meter_value(self, sub: int) -> int:
        t = time.monotonic() - self._t0
        if sub == 0x02:                                   # S
            return self.s_meter()
        if not self.ptt and sub != 0x14:                  # PO/SWR/ALC 发射时才有意义
            return 0
        if sub == 0x11:                                   # PO
            return int(self.tx_power / 255.0 * 16383 * (0.9 + 0.1 * math.sin(t * 3)))
        if sub == 0x12:                                   # SWR
            return int(1200 + 400 * math.sin(t * 1.7))
        if sub == 0x13:                                   # ALC
            return int(6000 + 3000 * math.sin(t * 5.1))
        if sub == 0x14:                                   # COMP
            return int(7000 + 2000 * math.sin(t * 2.2)) if self.compressor else 0
        return 0

    # ---- 命令处理 ----
    def send(self, payload: bytes):
        if not payload:
            return
        cmd = payload[0]
        data = payload[1:]
        if cmd == 0x03:                                  # 读频率
            self._respond(bytes([0x03]) + civ._bcd(self.freq, 5))
        elif cmd == 0x05 and len(data) >= 5:             # 设频率
            self.freq = civ._from_bcd(data[:5])
            self._respond(bytes([0x03]) + civ._bcd(self.freq, 5))
        elif cmd == 0x04:                                # 读模式
            self._respond(bytes([0x04, self.mode, self.filter_no]))
        elif cmd == 0x06 and len(data) >= 2:             # 设模式
            self.mode = data[0]
            self.filter_no = max(1, data[1])
            self._respond(bytes([0x04, self.mode, self.filter_no]))
        elif cmd == 0x07:                                # 主/副 VFO 各种操作
            sub = data[0] if data else 0
            if sub == 0xD0:
                self.vfo = "A"
            elif sub == 0xD1:
                self.vfo = "B"
            elif sub == 0xB0:                            # 交换主/副
                self.main_freq, self.sub_freq = self.sub_freq, self.main_freq
                self.main_mode, self.sub_mode = self.sub_mode, self.main_mode
            elif sub == 0xC1:
                self.dual = True
            elif sub == 0xC0:
                self.dual = False
            self._respond(payload)
        elif cmd == 0x0F:                                # 分频
            if len(data) >= 1:
                self.split = bool(data[0])
                if len(data) >= 5:
                    self.split_offset = civ._from_bcd(data[1:5])
                self._respond(bytes([0x0F, 0x01 if self.split else 0x00])
                              + (civ._bcd(self.split_offset, 4) if self.split else b""))
            else:
                self._respond(bytes([0x0F, 0x01 if self.split else 0x00])
                              + (civ._bcd(self.split_offset, 4) if self.split else b""))
        elif cmd == 0x15 and len(data) >= 1:             # 表头
            sub = data[0]
            raw = self.meter_value(sub)
            self._respond(bytes([0x15, sub, (raw >> 8) & 0xFF, raw & 0xFF]))
        elif cmd == 0x17:                                # CW 文本
            self._last_cw = data.decode("ascii", "ignore")
            self._respond(payload)
        elif cmd == 0x1C:
            if len(data) >= 1 and data[0] == 0x00:
                self.ptt = bool(data[1]) if len(data) > 1 else not self.ptt
                self._respond(bytes([0x1C, 0x00, 0x01 if self.ptt else 0x00]))
            elif len(data) >= 1 and data[0] == 0x01:
                self.tuner = data[1] if len(data) > 1 else 0
                self._respond(payload)
            else:
                self._respond(payload)
        elif cmd == 0x19 and data[:1] == b"\x00":        # 读机型
            self._respond(bytes([0x19, 0x00, self.model_code, 0x00]))
        elif cmd == 0x14:                                # 音量/增益/NB/NR/键速 等
            sub = data[0] if data else 0
            val = civ._from_bcd(data[1:3]) if len(data) >= 3 else 0
            if sub == 0x01:
                self.af = val
            elif sub == 0x02:
                self.rf = val
            elif sub == 0x03:
                self.sql = val
            elif sub == 0x0A:
                self.tx_power = val
            elif sub == 0x0C:
                self.keyer_speed = val
            self._respond(payload)
        elif cmd == 0x16:                                # 各种开关
            sub = data[0] if data else 0
            val = bool(data[1]) if len(data) > 1 else False
            if sub == 0x44:
                self.compressor = val
            elif sub == 0x45:
                self.monitor = val
            elif sub == 0x46:
                self.vox = val
            elif sub == 0x47:
                self.break_in = val
            elif sub == 0x32:
                self.apf = val
            self._respond(payload)
        elif cmd == 0x27:                                # 频谱
            if data[:1] == b"\x00":
                self._scope_on = len(data) <= 1 or any(data[1:5])
                if self._scope_on:
                    self._respond(self._scope_payload())
                else:
                    self._respond(bytes([0x27, 0x00, 0x00]))
        elif cmd in (0x11, 0x12, 0x1A, 0x1B):
            self._respond(payload)
        else:
            self._respond(payload)

    def _scope_payload(self) -> bytes:
        n = 160
        t = time.monotonic() - self._t0
        out = bytearray([0x27, 0x00, 0x01, 0x00, 0x02])
        for i in range(n):
            v = 40 + int(60 * math.exp(-((i - 80) ** 2) / 800.0))
            v += int(12 * math.sin((i + t * 30) / 7.0))
            out.append(max(0, min(160, v)))
        return bytes(out)
