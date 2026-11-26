# -*- coding: utf-8 -*-
"""SDR 设备层（API 参照 SoapySDR）。

  SoapySDR::Device::enumerate()   → enumerate_devices()
  SoapySDR::Device::make(args)    → open_device(info)
  setSampleRate / setFrequency    → set_sample_rate() / set_center_freq()
  setGain                         → set_gain()
  setupStream + activateStream    → start()
  readStream                      → read_spectrum()
  deactivateStream + close        → stop()

内置驱动：
  * rtl_tcp（RTL-SDR 驱动包自带 rtl_tcp.exe，8 bit IQ over TCP，无需额外库）
  * soapy（可选，ctypes 加载 SoapySDR.dll；未安装时枚举为空、启用会明确报错）
"""
from __future__ import annotations

import ctypes
import ctypes.util
import math
import os
import socket
import struct
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

FFT_N = 1024
OUT_BINS = 256


def _hann(n: int) -> List[float]:
    return [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (n - 1)) for i in range(n)]


_HANN = _hann(FFT_N)
_BITREV = [int(format(i, "0%db" % int(math.log2(FFT_N)))[::-1], 2) for i in range(FFT_N)]


def _fft(re: List[float], im: List[float]) -> None:
    n = FFT_N
    for i in range(n):
        j = _BITREV[i]
        if i < j:
            re[i], re[j] = re[j], re[i]
            im[i], im[j] = im[j], im[i]
    size = 2
    while size <= n:
        half = size // 2
        ang = -2.0 * math.pi / size
        wr0, wi0 = math.cos(ang), math.sin(ang)
        for start in range(0, n, size):
            wr, wi = 1.0, 0.0
            for k in range(half):
                i1, i2 = start + k, start + k + half
                tr = re[i2] * wr - im[i2] * wi
                ti = re[i2] * wi + im[i2] * wr
                re[i2] = re[i1] - tr
                im[i2] = im[i1] - ti
                re[i1] += tr
                im[i1] += ti
                wr, wi = wr * wr0 - wi * wi0, wr * wi0 + wi * wr0
        size *= 2


def spectrum_from_iq(iq: List[complex]) -> List[int]:
    n = FFT_N
    re = [iq[i].real * _HANN[i] for i in range(n)]
    im = [iq[i].imag * _HANN[i] for i in range(n)]
    _fft(re, im)
    step = max(1, n // OUT_BINS)
    out: List[int] = []
    for b in range(OUT_BINS):
        lo = b * step
        hi = min(n, lo + step)
        peak = 0.0
        for k in range(lo, hi):
            kk = (k + n // 2) % n
            m2 = re[kk] * re[kk] + im[kk] * im[kk]
            if m2 > peak:
                peak = m2
        mag = math.sqrt(peak) * 2.0 / n
        db = 20.0 * math.log10(mag + 1e-9)
        out.append(int(max(0, min(160, (db + 120.0) / 120.0 * 160.0))))
    return out


@dataclass
class SDRInfo:
    driver: str
    label: str
    args: Dict[str, str] = field(default_factory=dict)


def _load_soapy():
    names = ["SoapySDR.dll", "libSoapySDR.so", "libSoapySDR.dylib",
             ctypes.util.find_library("SoapySDR") or ""]
    root = os.environ.get("SOAPY_SDR_ROOT")
    if root:
        names.insert(0, os.path.join(root, "bin", "SoapySDR.dll"))
    for name in names:
        if not name:
            continue
        try:
            return ctypes.CDLL(name)
        except OSError:
            continue
    return None


def enumerate_devices() -> List[SDRInfo]:
    found: List[SDRInfo] = []
    lib = _load_soapy()
    if lib is not None:
        try:
            count = ctypes.c_size_t(0)
            res = lib.SoapySDRDevice_enumerate(None, ctypes.byref(count))
            for i in range(int(count.value)):
                found.append(SDRInfo("soapy", "SoapySDR 设备 #%d" % (i + 1)))
            lib.SoapySDRDevice_freeList(res)
        except Exception:  # noqa: BLE001
            pass
    found.append(SDRInfo("rtl_tcp", "RTL-SDR（rtl_tcp 网络）"))
    return found


class SDRDevice:
    def __init__(self, info: SDRInfo):
        self.info = info
        self.sample_rate = 2_400_000
        self.center_freq = 100_000_000
        self.gain = 20.0

    def set_sample_rate(self, rate: int) -> None:
        self.sample_rate = int(rate)

    def set_center_freq(self, hz: int) -> None:
        self.center_freq = int(hz)

    def set_gain(self, db: float) -> None:
        self.gain = float(db)

    def start(self) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

    def read_spectrum(self, timeout: float = 0.2) -> Optional[List[int]]:
        raise NotImplementedError

    def span_hz(self) -> int:
        return int(self.sample_rate)


class RtlTcpDevice(SDRDevice):
    def __init__(self, host: str = "127.0.0.1", port: int = 1234,
                 sample_rate: int = 2_400_000, center_freq: int = 100_000_000,
                 rf_offset_hz: int = 0, direct_sampling: int = 0, ppm: int = 0):
        super().__init__(SDRInfo("rtl_tcp", "RTL-TCP %s:%d" % (host, port)))
        self.host = host
        self.port = int(port)
        self.sample_rate = int(sample_rate)
        self.rf_center = int(center_freq)      # 显示的射频中心
        self.offset_hz = int(rf_offset_hz)     # 上变频器本振偏移
        self.direct = max(0, min(2, int(direct_sampling)))  # 0=关 1=I 2=Q
        self.ppm = int(ppm)
        self.center_freq = int(center_freq)
        self.sock: Optional[socket.socket] = None
        self._buf = b""

    def _cmd(self, cmd: int, value: int) -> None:
        if self.sock is None:
            return
        try:
            self.sock.sendall(bytes([cmd]) + struct.pack(">I", int(value) & 0xFFFFFFFF))
        except OSError:
            pass

    def tuner_freq(self) -> int:
        """rtl_tcp 实际调谐频率 = 射频中心 + 上变频器本振（上变频把低频搬到高处）。"""
        return int(self.rf_center + self.offset_hz)

    def start(self) -> None:
        self.sock = socket.create_connection((self.host, self.port), timeout=3.0)
        self.sock.settimeout(0.5)
        try:
            self.sock.recv(12)
        except OSError:
            pass
        self._cmd(0x02, self.sample_rate)
        # rtl_tcp 协议：0x05=ppm 校正，0x09=直接采样（0 关 / 1 I / 2 Q），0x0E=bias tee
        self._cmd(0x05, int(self.ppm) & 0xFFFF)
        self._cmd(0x09, int(self.direct))
        self._cmd(0x01, self.tuner_freq())
        self._cmd(0x03, 0)
        self._cmd(0x04, int(max(0, min(50, self.gain)) * 10))
        self.sock.settimeout(0.2)

    def set_center_freq(self, hz: int) -> None:
        self.rf_center = int(hz)
        self.center_freq = int(hz)
        self._cmd(0x01, self.tuner_freq())

    def set_sample_rate(self, rate: int) -> None:
        self.sample_rate = int(rate)
        self._cmd(0x02, rate)

    def set_gain(self, db: float) -> None:
        self.gain = float(db)
        self._cmd(0x04, int(max(0, min(50, self.gain)) * 10))

    def stop(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def read_spectrum(self, timeout: float = 0.2) -> Optional[List[int]]:
        if self.sock is None:
            return None
        need = FFT_N * 2
        deadline = time.monotonic() + max(0.05, timeout)
        while len(self._buf) < need and time.monotonic() < deadline:
            try:
                chunk = self.sock.recv(65536)
            except (socket.timeout, OSError):
                break
            if not chunk:
                break
            self._buf += chunk
        if len(self._buf) < need:
            return None
        # 关键：取"最新"的一段，并清空 socket 积压，避免延迟随时间累积
        try:
            self.sock.settimeout(0.0)
            while True:
                more = self.sock.recv(65536)
                if not more:
                    break
                self._buf += more
                if len(self._buf) > need * 32:      # 防止无限增长
                    self._buf = self._buf[-need * 8:]
        except (socket.timeout, BlockingIOError, OSError):
            pass
        finally:
            try:
                self.sock.settimeout(0.2)
            except OSError:
                pass
        raw = self._buf[-need:]
        self._buf = self._buf[-need:]
        iq = [complex((raw[2 * i] - 127.5) / 128.0, (raw[2 * i + 1] - 127.5) / 128.0)
              for i in range(FFT_N)]
        return spectrum_from_iq(iq)


class SoapyDevice(SDRDevice):
    def __init__(self, info: SDRInfo, sample_rate: int = 2_400_000,
                 center_freq: int = 100_000_000):
        super().__init__(info)
        self.sample_rate = int(sample_rate)
        self.center_freq = int(center_freq)
        self._lib = _load_soapy()
        self.dev = None
        self.stream = None

    def start(self) -> None:
        if self._lib is None:
            raise RuntimeError("未安装 SoapySDR 运行库（SoapySDR.dll）")
        raise RuntimeError("当前构建未捆绑 SoapySDR 模块；请用 rtl_tcp 或自行安装 SoapySDR 后扩展")

    def stop(self) -> None:
        self.dev = None
        self.stream = None


def open_device(info: SDRInfo, host: str = "127.0.0.1", port: int = 1234,
                sample_rate: int = 2_400_000, center_freq: int = 100_000_000,
                rf_offset_hz: int = 0, direct_sampling: int = 0, ppm: int = 0) -> SDRDevice:
    if info.driver == "soapy":
        return SoapyDevice(info, sample_rate, center_freq)
    return RtlTcpDevice(host, port, sample_rate, center_freq,
                        rf_offset_hz=rf_offset_hz, direct_sampling=direct_sampling, ppm=ppm)
