# -*- coding: utf-8 -*-
"""本机音频引擎：扬声器播放（接收）与麦克风采集（发射）。

使用 QtMultimedia **推送/拉取设备模式**（QAudioOutput.start() / QAudioInput.start()
返回的 QIODevice），避免在只写设备上被 Qt 反向读取。
格式固定 48 kHz / 16 bit / 单声道 小端 PCM，与 LAN 音频一致。
"""
from __future__ import annotations

from typing import Callable, List, Optional

from PyQt5.QtCore import QObject, QTimer
from PyQt5.QtMultimedia import QAudio, QAudioDeviceInfo, QAudioFormat, QAudioInput, QAudioOutput


def _soft_limit(pcm: bytes, threshold: int = 22000, ratio: float = 4.0) -> bytes:
    """发射侧软限幅（自研）：超过阈值的部分按 1/ratio 压缩，避免削顶爆音。"""
    import array
    try:
        buf = array.array("h")
        buf.frombytes(pcm[:len(pcm) // 2 * 2])
    except Exception:  # noqa: BLE001
        return pcm
    out = array.array("h", [0]) * len(buf)
    for i, v in enumerate(buf):
        if v > threshold:
            out[i] = int(threshold + (v - threshold) / ratio)
        elif v < -threshold:
            out[i] = int(-threshold + (v + threshold) / ratio)
        else:
            out[i] = v
    return out.tobytes()


def _apply_gain(pcm: bytes, gain: float) -> bytes:
    """对 16bit 小端 PCM 做定点增益（带削顶保护）。"""
    try:
        import numpy as np
        arr = np.frombuffer(pcm, dtype="<i2").astype("float32") * gain
        return np.clip(arr, -32767, 32767).astype("<i2").tobytes()
    except Exception:
        return pcm


def make_format(rate: int = 48000, channels: int = 1, bits: int = 16) -> QAudioFormat:
    fmt = QAudioFormat()
    fmt.setSampleRate(rate)
    fmt.setChannelCount(channels)
    fmt.setSampleSize(bits)
    fmt.setCodec("audio/pcm")
    fmt.setByteOrder(QAudioFormat.LittleEndian)
    fmt.setSampleType(QAudioFormat.SignedInt)
    return fmt


def _device_by_name(name: str, is_input: bool):
    """按名字找设备，找不到返回默认设备。"""
    mode = QAudio.AudioInput if is_input else QAudio.AudioOutput
    default = QAudioDeviceInfo.defaultInputDevice() if is_input else QAudioDeviceInfo.defaultOutputDevice()
    if not name:
        return default
    for d in QAudioDeviceInfo.availableDevices(mode):
        if d.deviceName() == name:
            return d
    return default


def output_devices() -> List[str]:
    try:
        return [d.deviceName() for d in QAudioDeviceInfo.availableDevices(QAudio.AudioOutput)]
    except Exception:
        return []


def input_devices() -> List[str]:
    try:
        return [d.deviceName() for d in QAudioDeviceInfo.availableDevices(QAudio.AudioInput)]
    except Exception:
        return []


class AudioEngine(QObject):
    """接收（播放）与发射（采集）两路音频。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fmt = make_format()
        self.out: Optional[QAudioOutput] = None
        self.out_dev = None
        self.inp: Optional[QAudioInput] = None
        self.in_dev = None
        self.rx_active = False
        self.tx_active = False
        self._tx_cb: Optional[Callable[[bytes], None]] = None
        self._tx_timer: Optional[QTimer] = None
        self._rx_buffer = bytearray()
        self._volume = 1.0
        self._tx_gain = 1.0
        self._tx_comp = False

    # ---------------- 接收（播放电台音频） ----------------
    def start_rx(self, device_name: str = "", volume: float = 1.0) -> bool:
        self.stop_rx()
        info = _device_by_name(device_name, is_input=False)
        if not info.isFormatSupported(self.fmt):
            self.fmt = info.nearestFormat(self.fmt)
        self._volume = max(0.0, min(1.0, float(volume)))
        self.out = QAudioOutput(info, self.fmt, self)
        self.out.setVolume(self._volume)
        self.out.setBufferSize(int(48000 * 2 * 0.25))       # 250 ms 缓冲
        self.out_dev = self.out.start()                     # 推送模式：往里 write
        self.rx_active = self.out_dev is not None
        return self.rx_active

    def feed_rx(self, pcm: bytes):
        if self.out_dev is not None and pcm:
            try:
                self.out_dev.write(pcm)
            except Exception:
                pass

    def set_volume(self, value: float):
        self._volume = max(0.0, min(1.0, float(value)))
        if self.out:
            self.out.setVolume(self._volume)

    def stop_rx(self):
        if self.out:
            try:
                self.out.stop()
            except Exception:
                pass
            self.out = None
        self.out_dev = None
        self.rx_active = False

    # ---------------- 发射（采集麦克风） ----------------
    def start_tx(self, device_name: str = "", callback: Optional[Callable[[bytes], None]] = None,
                 gain: float = 1.0) -> bool:
        self.stop_tx()
        info = _device_by_name(device_name, is_input=True)
        if not info.isFormatSupported(self.fmt):
            self.fmt = info.nearestFormat(self.fmt)
        self._tx_cb = callback
        self._tx_gain = max(0.0, min(4.0, float(gain)))
        self.inp = QAudioInput(info, self.fmt, self)
        self.inp.setBufferSize(int(48000 * 2 * 0.05))       # 50 ms
        self.in_dev = self.inp.start()                      # 拉取模式：从里 read
        if self.in_dev is None:
            self.inp = None
            return False
        self._tx_timer = QTimer(self)
        self._tx_timer.setInterval(20)
        self._tx_timer.timeout.connect(self._pump_tx)
        self._tx_timer.start()
        self.tx_active = True
        return True

    def _pump_tx(self):
        if self.in_dev is None or self._tx_cb is None:
            return
        try:
            data = self.in_dev.readAll()
        except Exception:
            return
        if data:
            try:
                pcm = bytes(data.data())
                if self._tx_gain != 1.0:
                    pcm = _apply_gain(pcm, self._tx_gain)
                if self._tx_comp:
                    pcm = _soft_limit(pcm)
                self._tx_cb(pcm)
            except Exception:
                pass

    def set_tx_compressor(self, on: bool) -> None:
        """发射侧软压缩开关（软件实现，不依赖电台 MIC SET 命令）。"""
        self._tx_comp = bool(on)

    def stop_tx(self):
        if self._tx_timer is not None:
            self._tx_timer.stop()
            self._tx_timer = None
        if self.inp:
            try:
                self.inp.stop()
            except Exception:
                pass
            self.inp = None
        self.in_dev = None
        self.tx_active = False
        self._tx_cb = None
