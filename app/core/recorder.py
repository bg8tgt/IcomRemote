# -*- coding: utf-8 -*-
"""音频录制 / 回放（对应ICOM 网络电台协议 的 REC / PLAY）。

只处理接收（RX）音频：把送进扬声器的 PCM 同步写进 WAV；回放时按实时速率
把 WAV 喂回音频引擎。48 kHz / 16 bit / 单声道，与 LAN 音频格式一致。
"""
from __future__ import annotations

import os
import time
import wave
from typing import List, Optional, Tuple

RATE = 48000
CHANNELS = 1
SAMPLE_BYTES = 2


def default_dir() -> str:
    base = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    path = os.path.join(base, "Music", "RigDeck录音")
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:  # noqa: BLE001
        path = os.environ.get("TEMP", ".")
    return path


def default_name() -> str:
    return time.strftime("RX_%Y%m%d_%H%M%S.wav")


class WavRecorder:
    """把 PCM 片段写入 WAV 文件。"""

    def __init__(self):
        self.path = ""
        self._wf: Optional[wave.Wave_write] = None   # type: ignore[attr-defined]
        self._frames = 0

    @property
    def recording(self) -> bool:
        return self._wf is not None

    def start(self, path: str = "") -> str:
        if self.recording:
            return self.path
        path = path or os.path.join(default_dir(), default_name())
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        wf = wave.open(path, "wb")
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_BYTES)
        wf.setframerate(RATE)
        self._wf = wf
        self.path = path
        self._frames = 0
        return path

    def write(self, pcm: bytes) -> None:
        if self._wf is None or not pcm:
            return
        try:
            self._wf.writeframes(pcm)
            self._frames += len(pcm)
        except Exception:  # noqa: BLE001
            self.stop()

    def stop(self) -> Tuple[str, float]:
        """返回 (文件路径, 秒数)。"""
        seconds = self._frames / float(RATE * CHANNELS * SAMPLE_BYTES)
        if self._wf is not None:
            try:
                self._wf.close()
            except Exception:  # noqa: BLE001
                pass
            self._wf = None
        return self.path, seconds


class WavPlayer:
    """按实时速率把 WAV 切片喂给回调（用于本地回放）。"""

    def __init__(self, chunk_ms: int = 60):
        self.path = ""
        self._pcm = b""
        self._pos = 0
        self.chunk = max(1, int(RATE * chunk_ms / 1000.0)) * SAMPLE_BYTES

    @property
    def playing(self) -> bool:
        return bool(self._pcm) and self._pos < len(self._pcm)

    def load(self, path: str) -> float:
        """加载 WAV（同格式直接读；其它采样率/声道按最近邻简单转换）。"""
        with wave.open(path, "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            rate = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        pcm = self._to_pcm(raw, ch, sw, rate)
        self.path = path
        self._pcm = pcm
        self._pos = 0
        return len(pcm) / float(RATE * SAMPLE_BYTES)

    @staticmethod
    def _to_pcm(raw: bytes, ch: int, sw: int, rate: int) -> bytes:
        if ch == 1 and sw == 2 and rate == RATE:
            return raw
        # 8bit → 16bit
        if sw == 1:
            raw = bytes(v for b in raw for v in (b - 128 & 0xFF, (b - 128) >> 7 & 0xFF))
            sw = 2
        # 多声道取第一声道
        if ch > 1 and sw == 2:
            step = 2 * ch
            raw = b"".join(raw[i:i + 2] for i in range(0, len(raw), step))
            ch = 1
        # 简单线性重采样到 48k
        if rate != RATE and sw == 2:
            import array
            src = array.array("h")
            src.frombytes(raw)
            n_out = int(len(src) * RATE / float(rate))
            out = array.array("h")
            for i in range(n_out):
                j = int(i * rate / float(RATE))
                out.append(src[j] if j < len(src) else 0)
            raw = out.tobytes()
        return raw

    def next_chunk(self) -> bytes:
        if not self._pcm or self._pos >= len(self._pcm):
            return b""
        chunk = self._pcm[self._pos:self._pos + self.chunk]
        self._pos += len(chunk)
        return chunk

    def stop(self) -> None:
        self._pcm = b""
        self._pos = 0
