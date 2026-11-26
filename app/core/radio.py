# -*- coding: utf-8 -*-
"""电台控制器：界面层与三种后端（LAN / 串口 / 演示模拟）之间的桥。

界面只与 RadioController 打交道，后端切换不影响界面代码。
"""
from __future__ import annotations

import threading
import time
from typing import Dict, List, Optional

from PyQt5.QtCore import QObject, QTimer, Qt, pyqtSignal

from . import civ
from . import icom_models
from .sweep import SweepScanner
from .scanner import FrequencyScanner
from .audio_fft import AudioSpectrum
from . import sdr as sdr_mod
from .lan_client import LanClient
from .lan_server import LanServer
from .models import ModelDatabase, ModelSpec
from .civ_tunnel import CivTunnelLink
from .serial_link import AUTO_BAUD_RATES, SerialLink, list_serial_ports
from .simulator import SimRadio


class RadioController(QObject):
    """统一电台接口（Qt 信号 + 命令方法）。"""

    statusChanged = pyqtSignal(str)
    connectedChanged = pyqtSignal(bool)
    frequencyChanged = pyqtSignal(int)
    modeChanged = pyqtSignal(str, int)
    meterChanged = pyqtSignal(int)             # 当前表头原始值（兼容旧界面）
    meterValue = pyqtSignal(str, int)          # (表头类型, 原始值)
    splitChanged = pyqtSignal(bool, int)       # (分频开, 偏移 Hz)
    subFrequencyChanged = pyqtSignal(int)      # 副 VFO 频率
    vfoChanged = pyqtSignal(str)               # 当前 VFO（A/B）
    statsChanged = pyqtSignal(int, float)      # (往返 ms, 丢包 %)
    sweepStateChanged = pyqtSignal(bool)       # S 表扫描开始/结束
    sweepProgress = pyqtSignal(int)            # 扫描进度 0..100
    spectrumPartial = pyqtSignal(list)         # 扫描中的半帧（只更新曲线）
    spectrumModeChanged = pyqtSignal(str)
    scanStateChanged = pyqtSignal(bool)
    scanFound = pyqtSignal(int, int)
    scanMoved = pyqtSignal(int)      # internal / sweep / off
    pttChanged = pyqtSignal(bool)
    spectrumReceived = pyqtSignal(list)
    modelDetected = pyqtSignal(str, int)
    clientsChanged = pyqtSignal(int)
    audioReceived = pyqtSignal(bytes)
    audioSpectrumReceived = pyqtSignal(list)
    sdrSpectrumReceived = pyqtSignal(list)
    sdrStateChanged = pyqtSignal(bool)
    sdrError = pyqtSignal(str)
    _audioTimerStart = pyqtSignal()
    _audioTimerStop = pyqtSignal()

    def __init__(self, model_db: ModelDatabase, parent=None):
        super().__init__(parent)
        self.model_db = model_db
        self.model: Optional[ModelSpec] = model_db.get("IC-7300") if model_db.keys() else None
        self.backend = None
        self.server: Optional[LanServer] = None
        self.demo_radio: Optional[SimRadio] = None
        self.mode_kind = "none"
        self.echo_dropped = 0        # 扫描期间被丢弃的电台回读条数（自测判据）
        self.tunnel_proto = "tcp"
        self.connected = False
        self.ptt = False
        self.last_freq = 0
        self.last_mode = ("USB", 1)
        self.meter_kind = "S"
        self.vfo = "A"
        self.stats = (0, 0.0)
        self.last_sub_freq = 0
        self.last_detected = ("", 0)       # 最近一次 19 00 识别结果 (型号名, CI-V 地址)
        self.split_on = False
        self.split_offset = 0
        self.dual_watch_on = False
        self.last_af = 128
        self.spectrum_mode = "off"
        self._last_sweep_frame = []
        self._last_sweep_ms = 0
        self._audio_fft = AudioSpectrum()
        self._sdr = None
        self._sdr_thread = None
        self._sdr_stop = None
        self.sdr_center = 100_000_000
        self.sdr_span = 2_400_000
        self._audio_spec_timer = QTimer(self)
        self._audio_spec_timer.setInterval(66)
        self._audio_spec_timer.timeout.connect(self._emit_audio_spectrum)
        # 跨线程安全：网络线程只发信号，真正 start/stop 在 GUI 线程执行
        self._audioTimerStart.connect(self._audio_spec_timer.start, Qt.QueuedConnection)
        self._audioTimerStop.connect(self._audio_spec_timer.stop, Qt.QueuedConnection)
        self._sweep = None
        self._scanner = None
        self._callbacks: Dict[str, object] = {
            "on_status": self._on_status,
            "on_connected": self._on_connected,
            "on_frequency": self._on_frequency,
            "on_mode": self._on_mode,
            "on_meter": self._on_meter,
            "on_stats": self._on_stats,
            "on_ptt": self._on_ptt,
            "on_model": self._on_model,
            "on_spectrum": self._on_spectrum,
            "on_audio": self._on_audio,
            "on_sub_frequency": self._on_sub_frequency,
            "on_split": self._on_split,
        }

    # ------------------------------------------------------------ 信号桥
    def _on_status(self, msg: str):
        self.statusChanged.emit(str(msg))

    def _on_connected(self, ok: bool):
        self.connected = bool(ok)
        try:
            if self.connected:
                self._audioTimerStart.emit()
            else:
                self._audioTimerStop.emit()
        except Exception:  # noqa: BLE001
            pass
        self.connectedChanged.emit(self.connected)

    def _on_frequency(self, hz: int):
        hz = int(hz)
        pending = getattr(self, "_pending_freq", 0)
        if pending and time.monotonic() - getattr(self, "_local_set_ts", 0.0) < 1.0:
            if hz != pending:
                return          # 电台尚未切换完，旧回读丢弃
            self._pending_freq = 0
        # 扫描期间电台的 VFO 由扫描器独占驱动：此时收到的一切频率回读都是
        # 「扫描自己造成的回显」，必须整体丢弃 —— 不能更新 last_freq，
        # 更不能 stop_sweep（那会让扫描/还原/重启互踢，表现为频率来回跳、
        # 频谱不以设定频率为中心）。扫描结束时由扫描器原子还原起始频率。
        if self.sweeping() or time.monotonic() < getattr(self, "_sweep_grace", 0.0):
            self.echo_dropped += 1
            return
        # 合理性校验：单步跳变超过 20 MHz 视为解析出的脏值，忽略
        if self.last_freq > 0 and abs(hz - int(self.last_freq)) > 20_000_000:
            return
        if self.sweeping():
            self.stop_sweep(silent=True)
        self.last_freq = hz
        self.frequencyChanged.emit(hz)

    def _on_mode(self, name: str, filt: int):
        self.last_mode = (str(name), int(filt))
        self.modeChanged.emit(str(name), int(filt))

    def _on_meter(self, kind: str, raw: int):
        kind = (kind or "S").upper()
        if kind != self.meter_kind:
            return                        # 只把当前选定表头的读数送界面
        self.meterChanged.emit(int(raw))
        self.meterValue.emit(kind, int(raw))

    def _on_stats(self, rtt_ms: int, loss: float):
        self.stats = (int(rtt_ms), float(loss))
        self.statsChanged.emit(self.stats[0], self.stats[1])

    def _on_ptt(self, on: bool):
        self.ptt = bool(on)
        self.pttChanged.emit(self.ptt)

    def _on_model(self, name: str, addr: int):
        """19 00 回帧/0x90 型号名统一入口：记住识别结果并回填型号。"""
        name = str(name or "").strip()
        try:
            addr = int(addr)
        except (TypeError, ValueError):
            addr = 0
        self.last_detected = (name, addr)
        spec = self._spec_from_name(name) if name else None
        if spec is not None:
            self.set_model(spec.key)
            if self.mode_kind == "serial":
                self.statusChanged.emit("识别到电台型号：%s（CI-V 0x%02X）"
                                        % (spec.name, addr))
        self.modelDetected.emit(name, addr)

    def _spec_from_name(self, name: str):
        """按型号名找 ModelDatabase 里的 spec（也接受注册表里的写法）。"""
        name = str(name or "").strip()
        if not name:
            return None
        spec = self.model_db.get(name)
        if spec is not None:
            return spec
        registry_name = icom_models.guess_model_from_name(name)
        if registry_name:
            return self.model_db.get(registry_name)
        return None

    def _on_spectrum(self, values: list):
        self.spectrumReceived.emit(list(values))

    def _on_audio(self, pcm: bytes):
        self.audioReceived.emit(bytes(pcm))
        try:
            self._audio_fft.feed(bytes(pcm))
        except Exception:  # noqa: BLE001
            pass

    # ---- SDR 设备（SoapySDR 风格接口） ----
    def start_sdr(self, host: str = "127.0.0.1", port: int = 1234,
                  sample_rate: int = 2_400_000, center_freq: int = 100_000_000,
                  gain: float = 20.0, rf_offset_hz: int = 0,
                  direct_sampling: int = 0, ppm: int = 0) -> bool:
        self.stop_sdr()
        try:
            dev = sdr_mod.RtlTcpDevice(host, int(port), int(sample_rate), int(center_freq),
                                       rf_offset_hz=int(rf_offset_hz),
                                       direct_sampling=int(direct_sampling),
                                       ppm=int(ppm))
            dev.set_gain(float(gain))
            dev.start()
        except Exception as exc:  # noqa: BLE001
            self.sdrError.emit("SDR 连接失败：%s" % exc)
            return False
        self._sdr = dev
        self.sdr_center = int(center_freq)
        self.sdr_span = int(sample_rate)
        stop = threading.Event()
        self._sdr_stop = stop

        def loop():
            next_emit = 0.0
            while not stop.is_set():
                try:
                    sp = dev.read_spectrum(timeout=0.1)
                except Exception as exc:  # noqa: BLE001
                    self.sdrError.emit("SDR 读取失败：%s" % exc)
                    break
                now = time.monotonic()
                # 限速 15 fps：SDR 原始流远超屏幕需要，限速后 UI 不再被信号洪水拖慢
                if sp and now >= next_emit:
                    next_emit = now + 0.066
                    self.sdrSpectrumReceived.emit(sp)
            try:
                dev.stop()
            except Exception:  # noqa: BLE001
                pass
            self.sdrStateChanged.emit(False)

        self._sdr_thread = threading.Thread(target=loop, name="SdrReader", daemon=True)
        self._sdr_thread.start()
        self.sdrStateChanged.emit(True)
        return True

    def stop_sdr(self) -> None:
        if self._sdr_stop is not None:
            self._sdr_stop.set()
            self._sdr_stop = None
        if self._sdr is not None:
            try:
                self._sdr.stop()
            except Exception:  # noqa: BLE001
                pass
            self._sdr = None

    def sdr_active(self) -> bool:
        return self._sdr is not None

    def _emit_audio_spectrum(self) -> None:
        try:
            self.audioSpectrumReceived.emit(self._audio_fft.spectrum())
        except Exception:  # noqa: BLE001
            self._audio_spec_timer.stop()

    def _on_sub_frequency(self, hz: int):
        if self.sweeping() or time.monotonic() < getattr(self, "_sweep_grace", 0.0):
            return
        self.last_sub_freq = int(hz)
        self.subFrequencyChanged.emit(int(hz))

    def _on_split(self, on: bool, offset: int):
        self.split_on = bool(on)
        self.split_offset = int(offset)
        self.splitChanged.emit(self.split_on, self.split_offset)

    # ------------------------------------------------------------ 连接
    def set_model(self, key: str):
        spec = self.model_db.get(key)
        if spec:
            self.model = spec

    def open_lan(self, host: str, port: int = 50001, user: str = "", password: str = "",
                 model_key: str = "") -> bool:
        """打开网络连接；model_key 为空时交给 LanClient 用 19 00/0x90 自动识别。"""
        self.close()
        model = self.model_db.get(model_key) if model_key else None
        client = LanClient(host, port, user, password, model=model,
                           callbacks=self._callbacks, model_db=self.model_db)
        self.backend = client
        self.mode_kind = "lan"
        client.start()
        return True

    def open_serial(self, port: str, baud: int = 0, model_key: str = None) -> bool:
        """打开串口直连。

        baud <= 0 时按 AUTO_BAUD_RATES 依次试 115200/19200/38400/9600/
        57600/4800，每次广播 19 00 读机型；识别到就用该波特率，并按回帧
        的型号/CI-V 地址自动配置。全部失败则按 19200 尝试并提示。
        """
        self.close()
        if model_key:
            self.set_model(model_key)
        try:
            target_baud = int(baud or 0)
        except (TypeError, ValueError):
            target_baud = 0
        detected_name, detected_addr = "", 0
        if target_baud <= 0:
            for candidate in AUTO_BAUD_RATES:
                self.statusChanged.emit("自动识别：正在尝试 %d 波特率…" % candidate)
                found = SerialLink.probe_port(port, candidate)
                if found is not None:
                    detected_name, detected_addr = found
                    target_baud = candidate
                    break
            if target_baud <= 0:
                target_baud = 19200
                self.statusChanged.emit(
                    "未识别到电台，按 19200 尝试（可在连接对话框手动选择波特率）")
        if detected_name:
            spec = self._spec_from_name(detected_name)
            if spec is not None:
                self.set_model(spec.key)
            self.last_detected = (detected_name, int(detected_addr or 0))
        addr = int(detected_addr or (self.model.civ_addr if self.model else 0x94))
        link = SerialLink(port, target_baud, addr, callbacks=self._callbacks, model=self.model)
        self.backend = link
        self.mode_kind = "serial"
        ok = link.start()
        if ok:
            spec = self.model
            self.statusChanged.emit(
                "串口已打开：%s @ %d；型号 %s，CI-V 0x%02X"
                % (port, target_baud,
                   spec.name if spec is not None else "未识别",
                   int(getattr(link, "radio_addr", addr) or addr)))
        return ok

    def open_tunnel(self, host: str, port: int = 4001, proto: str = "tcp",
                    model_key: str = None) -> bool:
        """连接网络透传服务器（串口服务器 / 易舟 TCP 4532 等），走原始 CI-V 字节。

        与「网络连接」不同：这里不协商 Icom LAN 协议，只把 CI-V 帧原样收发，
        适合 ser2net / ESP-Link / USR-TCP232 / 易舟 DTrac 这类透传设备。
        """
        self.close()
        if model_key:
            self.set_model(model_key)
        link = CivTunnelLink(host, int(port), proto, radio_addr=0x00,
                             callbacks=self._callbacks, model=self.model)
        self.backend = link
        self.mode_kind = "tunnel"
        self.tunnel_proto = str(proto).lower()
        ok = link.start()
        if ok:
            spec = self.model
            self.statusChanged.emit(
                "透传已连接：%s %s:%d；型号 %s，CI-V 0x%02X"
                % (str(proto).upper(), host, int(port),
                   spec.name if spec is not None else "未识别",
                   int(getattr(link, "radio_addr", 0) or 0)))
        return ok

    @staticmethod
    def _free_demo_port() -> int:
        """挑一组连续三个空闲 UDP 端口（演示服务器反复启动时不冲突）。"""
        import socket
        for base in range(55001, 55101):
            ok = True
            for off in (0, 1, 2):
                sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                try:
                    sk.bind(("0.0.0.0", base + off))
                except OSError:
                    ok = False
                finally:
                    sk.close()
                if not ok:
                    break
            if ok:
                return base
        return 55001

    def open_demo(self) -> bool:
        """离线演示：本机启动模拟电台服务器 + 客户端，界面全功能可用。"""
        self.close()
        port = self._free_demo_port()
        self.demo_radio = SimRadio(addr=self.model.civ_addr if self.model else 0x94,
                                   model_code=self.model.civ_addr if self.model else 0x94,
                                   name=self.model.name if self.model else "IC-7300")
        self.server = LanServer(self.demo_radio, port=port, radio_name=(self.model.name if self.model else "IC-7300"),
                                on_event=lambda m: self.statusChanged.emit(m))
        self.server.start()
        # 向模拟器推一路"接收音频"（静音 + 轻噪），演示音频通路
        client = LanClient("127.0.0.1", port, "", "", model=self.model, callbacks=self._callbacks)
        self.backend = client
        self.mode_kind = "demo"
        client.start()
        self._start_demo_audio()
        return True

    def _start_demo_audio(self) -> None:
        """演示模式：让服务器持续推送一路 440 Hz 测试音，便于验证音频与录音。"""
        import math
        import random
        import struct
        self._demo_audio_stop = threading.Event()
        stop = self._demo_audio_stop

        def loop():
            phase = 0.0
            n = 960                      # 20 ms @ 48 kHz
            while not stop.is_set():
                buf = bytearray()
                for _ in range(n):
                    phase += 2 * math.pi * 440.0 / 48000.0
                    v = int(2600 * math.sin(phase) + random.randint(-150, 150))
                    buf += struct.pack("<h", max(-32767, min(32767, v)))
                try:
                    if self.server is not None:
                        self.server.push_audio(bytes(buf))
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.02)

        self._demo_audio_thread = threading.Thread(target=loop, name="DemoAudio", daemon=True)
        self._demo_audio_thread.start()

    def _stop_demo_audio(self) -> None:
        ev = getattr(self, "_demo_audio_stop", None)
        if ev is not None:
            ev.set()
            self._demo_audio_stop = None

    def close(self):
        self.stop_sdr()
        try:
            self._audio_spec_timer.stop()
        except Exception:  # noqa: BLE001
            pass
        self.stop_scan(silent=True)
        self.stop_sweep(silent=True)
        self._stop_demo_audio()
        if self.server:
            try:
                self.server.stop()
            except Exception:
                pass
            self.server = None
        if self.backend:
            try:
                self.backend.stop() if hasattr(self.backend, "stop") else self.backend.disconnect()
            except Exception:
                pass
            self.backend = None
        self.mode_kind = "none"
        self.connected = False
        self.connectedChanged.emit(False)

    # ------------------------------------------------------------ 命令
    def _call(self, name: str, *args):
        if self.backend is None:
            return None
        fn = getattr(self.backend, name, None)
        if fn is None:
            return None
        try:
            return fn(*args)
        except Exception as e:                        # noqa: BLE001
            self.statusChanged.emit("命令失败：%s" % e)
            return None

    def set_frequency(self, hz: int):
        if self.sweeping():
            # 用户主动调频：必须先取消扫描的「还原起始频率」，否则扫描收尾
            # 会把刚设好的频率又掰回扫描起点，表现为频率来回跳。
            try:
                if self._sweep is not None:
                    self._sweep.restore_freq = None
            except Exception:   # noqa: BLE001
                pass
            self.stop_sweep()
        hz = max(10_000, min(1_300_000_000, int(hz)))
        # 用户最后一次主动设定的频率：扫描中心只认它，绝不再从实时 VFO 取
        self.user_freq = hz
        # 本地刚下发过频率：250 ms 内的回读可能是电台尚未切换完的旧值，先忽略
        self._local_set_ts = time.monotonic()
        self._pending_freq = hz
        self._call("set_frequency", hz)
        self.last_freq = hz
        self.frequencyChanged.emit(hz)

    def set_mode(self, mode: str, filt: int = 1):
        self._call("set_mode", mode, filt)
        self.last_mode = (mode, filt)
        self.modeChanged.emit(mode, filt)

    def set_ptt(self, on: bool):
        if not self.connected and self.mode_kind != "serial":
            self.statusChanged.emit("未连接电台，无法发射")
            return
        self._call("set_ptt", bool(on))
        self.ptt = bool(on)
        self.pttChanged.emit(self.ptt)

    def toggle_ptt(self):
        self.set_ptt(not self.ptt)

    def set_tone(self, tone_hz: float, on: bool = True):
        """设置 CTCSS 亚音（0 = 关闭）。"""
        self._call("set_tone", float(tone_hz), bool(on))

    def set_split(self, on: bool, offset_hz: int = 0):
        self._call("set_split", bool(on), int(offset_hz))

    def set_agc(self, level: int):
        self._call("set_agc", int(level))

    def set_preamp(self, on: bool):
        self._call("set_preamp", bool(on))

    def swap_vfo(self):
        """交换主/副 VFO（CI-V 07 B0）。"""
        self._call("swap_vfo")

    def set_attenuator(self, db: int):
        self._call("set_attenuator", int(db))

    def set_nb(self, on: bool):
        self._call("set_nb", bool(on))

    def set_nr(self, on: bool):
        self._call("set_nr", bool(on))

    def set_notch(self, on: bool):
        self._call("set_notch", bool(on))

    def set_af(self, value: int):
        self.last_af = int(value)
        self._call("set_af", int(value))

    def set_rf(self, value: int):
        self._call("set_rf", int(value))

    def set_sql(self, value: int):
        self._call("set_sql", int(value))

    def set_tx_power(self, value: int):
        self._call("set_tx_power", int(value))

    # ---- 表头选择 ----
    def set_meter_kind(self, kind: str):
        kind = (kind or "S").upper()
        self.meter_kind = kind
        self._call("set_meter_kind", kind)

    def meter_percent(self, kind: str, raw: int) -> float:
        scale = (self.model.meter_scale.get(kind) if self.model else None) or []
        return civ.meter_percent(scale, int(raw))

    def meter_label(self, kind: str, raw: int) -> str:
        """把原始值转成给人看的读数文本。"""
        pct = self.meter_percent(kind, raw)
        if kind == "S":
            s = civ.smeter_db(self.model.meter_scale.get("S") if self.model else None, int(raw))
            if s < 1:
                return "S0"
            if s <= 9:
                return "S%d" % int(round(s))
            return "S9+%ddB" % int(round((s - 9) * 6))
        if kind in ("PO", "ALC", "COMP"):
            return "%d%%" % int(round(pct * 100))
        if kind == "SWR":
            return "%.1f" % (1.0 + pct * 2.0)
        return "%d" % int(raw)

    # ---- 双频 / 分频 ----
    def select_vfo(self, which: str):
        which = "B" if str(which).upper() == "B" else "A"
        self.vfo = which
        self._call("select_vfo", which)
        self.vfoChanged.emit(which)

    def toggle_vfo(self):
        self.select_vfo("B" if self.vfo == "A" else "A")

    def set_dual_watch(self, on: bool):
        self.dual_watch_on = bool(on)
        self._call("dual_watch", bool(on))

    def read_split(self):
        self._call("read_split")

    def set_sub_frequency(self, hz: int):
        """设置副 VFO 频率（临时切到 B 再切回）。"""
        if self.mode_kind == "none":
            return
        self._call("select_vfo", "B")
        time.sleep(0.05)
        self._call("set_frequency", int(hz))
        time.sleep(0.05)
        self._call("select_vfo", "A")
        self.subFrequencyChanged.emit(int(hz))

    # ---- CW / 键控 ----
    def send_cw(self, text: str):
        self._call("send_cw", str(text))

    def set_keyer_speed(self, wpm: int):
        self._call("set_keyer_speed", int(wpm))

    def set_break_in(self, on: bool):
        self._call("set_break_in", bool(on))

    # ---- 其他收发开关 ----
    def set_tuner(self, state: int):
        self._call("set_tuner", int(state))

    def set_antenna(self, number: int):
        self._call("set_antenna", int(number))

    def set_filter_width(self, wide: bool):
        self._call("set_filter_width", bool(wide))

    def set_ssb_tx_bw(self, narrow: bool):
        self._call("set_ssb_tx_bw", bool(narrow))

    def set_nb_level(self, level: int):
        self._call("set_nb_level", int(level))

    def set_nr_level(self, level: int):
        self._call("set_nr_level", int(level))

    def set_monitor(self, on: bool):
        self._call("set_monitor", bool(on))

    def set_vox(self, on: bool):
        self._call("set_vox", bool(on))

    def set_compressor(self, on: bool):
        self._call("set_compressor", bool(on))

    def set_apf(self, on: bool):
        self._call("set_apf", bool(on))

    def set_pbt(self, main: bool, value: int):
        self._call("set_pbt", bool(main), int(value))

    # ---- 型号能力 ----
    def supports(self, func_index: int) -> bool:
        return bool(self.model and self.model.supports(func_index))

    def capability(self, func_index: int) -> int:
        return self.model.capability(func_index) if self.model else 0

    def stats(self):
        if self.backend is not None and hasattr(self.backend, "stats"):
            return self.backend.stats()
        return 0, 0.0

    # ---- 频谱能力 / 扫描 ----
    def supports_scope(self) -> bool:
        """型号是否支持电台内置频谱（IC-7300/7610/7850/7851 才有）。"""
        return bool(self.model and self.model.scope_spans)

    def default_sweep_span(self) -> int:
        spans = list(getattr(self.model, "scope_spans", []) or [])
        return int(spans[3]) if len(spans) > 3 else 50_000

    def auto_sweep_points(self, span: int) -> int:
        """按跨度选点数：窄带多取点（细），宽带少取点（快），保证一帧 1 秒级。"""
        span = max(1000, int(span))
        if span <= 40_000:
            return 48
        if span <= 100_000:
            return 36
        if span <= 250_000:
            return 28
        if span <= 600_000:
            return 20
        return 16

    def start_sweep(self, span: int = None, points: int = None, dwell_ms: int = 0,
                    fast: bool = True, center_hz: int = None) -> bool:
        """用 S 表逐点扫描生成一帧"伪频谱"（通用，适用于 IC-7100 等无内置频谱机型）。"""
        if not self.connected or self.backend is None:
            self.statusChanged.emit("未连接电台，无法扫描频谱")
            return False
        self.stop_sweep(silent=True)
        center = int(center_hz or getattr(self, "user_freq", 0) or self.last_freq or 0)
        if center <= 0:
            self.statusChanged.emit("还不知道当前频率，无法扫描")
            return False
        span = int(span or self.default_sweep_span())
        # 限幅到机型频率范围内，避免扫到负频率（低频段 + 宽跨度时常见）
        try:
            fmin = int(getattr(self.model, "freq_min", 30_000))
            fmax = int(getattr(self.model, "freq_max", 74_800_000))
        except Exception:  # noqa: BLE001
            fmin, fmax = 30_000, 74_800_000
        lo = max(fmin, center - span // 2)
        hi = min(fmax, center + span // 2)
        if hi - lo < 1000:
            self.statusChanged.emit("扫描范围超出机型覆盖范围")
            return False
        center = (lo + hi) // 2
        span = hi - lo
        self.sweep_center = int(center)
        self.sweep_span = int(span)
        if points is None:
            points = self.auto_sweep_points(span)
        points = max(8, min(64, int(points)))
        # 重启扫描的间隙也要屏蔽频率回读（否则会把扫描中间值当成用户频率）
        self._sweep_grace = time.monotonic() + 0.8
        self._sweep_grid = set()
        step = span / float(max(1, int(points) - 1))
        self._sweep_step = max(1.0, step)
        start = center - span // 2
        for i in range(int(points)):
            self._sweep_grid.add(int(start + step * i))
        self.spectrum_mode = "sweep"
        self.spectrumModeChanged.emit("sweep")
        scanner = SweepScanner(
            self.backend, center, span, points=points, dwell_ms=dwell_ms, fast=fast,
            on_frame=self._on_sweep_frame,
            on_partial=lambda v: self.spectrumPartial.emit(list(v)),
            on_progress=lambda p: self.sweepProgress.emit(int(p)),
            on_state=self._on_sweep_state,
            restore_freq=center,
            mute_af=int(self.last_af),
            baseline=self._last_sweep_frame,
        )
        self._sweep = scanner
        scanner.start()
        return True

    def _on_sweep_frame(self, values) -> None:
        row = [int(v) for v in values]
        if len(row) >= 8:
            self._last_sweep_frame = row
        self.spectrumReceived.emit(row)

    def _on_sweep_state(self, running: bool):
        if not running:
            if self._sweep is not None:
                self._last_sweep_ms = int(getattr(self._sweep, "last_frame_ms", 0) or 0)
            self._sweep = None
            self._sweep_grace = time.monotonic() + 0.5
        self.sweepStateChanged.emit(bool(running))

    def stop_sweep(self, silent: bool = False):
        self._sweep_grace = max(getattr(self, "_sweep_grace", 0.0), time.monotonic() + 0.4)
        if self._sweep is not None:
            try:
                self._sweep.stop()
            except Exception:
                pass
            self._sweep = None
            if not silent:
                self.sweepStateChanged.emit(False)
        if self.spectrum_mode == "sweep":
            self.spectrum_mode = "off"
            self.spectrumModeChanged.emit("off")

    def sweeping(self) -> bool:
        return self._sweep is not None

    def start_scan(self, start_hz: int, end_hz: int, step_hz: int = 1000,
                   threshold_pct: int = 40, dwell_ms: int = 60) -> bool:
        if self.backend is None or not self.connected:
            self.statusChanged.emit("未连接电台，无法扫描")
            return False
        self.stop_scan(silent=True)
        self.stop_sweep(silent=True)
        scanner = FrequencyScanner(
            self.backend, start_hz, end_hz, step_hz,
            threshold_pct=threshold_pct, dwell_ms=dwell_ms,
            on_move=lambda hz: self.scanMoved.emit(int(hz)),
            on_found=lambda hz, raw: self.scanFound.emit(int(hz), int(raw)),
            on_state=lambda on: self.scanStateChanged.emit(bool(on)),
        )
        self._scanner = scanner
        scanner.start()
        return True

    def stop_scan(self, silent: bool = False):
        if self._scanner is not None:
            try:
                self._scanner.stop()
            except Exception:  # noqa: BLE001
                pass
            self._scanner = None
            if not silent:
                self.scanStateChanged.emit(False)

    def resume_scan(self):
        if self._scanner is not None:
            self._scanner.resume()

    def scanning(self) -> bool:
        return self._scanner is not None

    def last_sweep_ms(self) -> int:
        cur = int(getattr(self._sweep, "last_frame_ms", 0) or 0)
        return max(cur, int(self._last_sweep_ms or 0))

    def scope_enable(self, span: int = 50000):
        self.stop_sweep(silent=True)
        self.spectrum_mode = "internal"
        self.spectrumModeChanged.emit("internal")
        self._call("scope_enable", int(span))

    def scope_disable(self):
        self._call("scope_disable")

    def request_scope(self):
        self._call("request_scope")

    # ------------------------------------------------------------ 音频
    def send_mic_pcm(self, pcm: bytes):
        if self.backend is not None and hasattr(self.backend, "_send_audio_pcm"):
            try:
                self.backend._send_audio_pcm(pcm)
            except Exception:
                pass

    def push_server_audio(self, pcm: bytes):
        """演示/服务器模式下把本机音频转发给客户端。"""
        if self.server is not None:
            try:
                self.server.push_audio(pcm)
            except Exception:
                pass

    # ------------------------------------------------------------ 查询
    @staticmethod
    def available_ports() -> List:
        return list_serial_ports()

    def smeter_db(self, raw: int) -> float:
        scale = self.model.meter_scale.get("S") if self.model else None
        return civ.smeter_db(scale or [], raw)
