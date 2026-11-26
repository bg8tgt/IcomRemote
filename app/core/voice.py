# -*- coding: utf-8 -*-
"""语音记忆（Voice Memory）：录制麦克风到 WAV 槽位，发射时把录音送进 mic 通道。"""
from __future__ import annotations

import os
import wave
from typing import List, Optional, Tuple

RATE = 48000
SLOTS = 4


class VoiceMemory:
    def __init__(self, base_dir: str):
        self.base = base_dir

    def path(self, slot: int) -> str:
        return os.path.join(self.base, "voice_%d.wav" % (int(slot) + 1))

    def ensure_dir(self) -> None:
        os.makedirs(self.base, exist_ok=True)

    def exists(self, slot: int) -> bool:
        return os.path.isfile(self.path(slot))

    def duration(self, slot: int) -> float:
        p = self.path(slot)
        if not os.path.isfile(p):
            return 0.0
        try:
            with wave.open(p, "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate() or RATE
                return frames / float(rate)
        except Exception:  # noqa: BLE001
            return 0.0

    def read_pcm(self, slot: int) -> bytes:
        p = self.path(slot)
        if not os.path.isfile(p):
            return b""
        try:
            with wave.open(p, "rb") as wf:
                return wf.readframes(wf.getnframes())
        except Exception:  # noqa: BLE001
            return b""

    def delete(self, slot: int) -> None:
        try:
            os.remove(self.path(slot))
        except OSError:
            pass

    def clear(self, slot: int) -> None:
        self.delete(slot)
