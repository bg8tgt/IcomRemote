# -*- coding: utf-8 -*-
"""串口/USB 直连 CI-V 链路（本地电台，无需 Remote Utility）。"""
from __future__ import annotations

import threading
import time
from typing import Callable, Dict, Optional

import serial

from . import civ
from . import icom_models

# 串口自动识别时的波特率尝试顺序（每个约 0.5 s）
AUTO_BAUD_RATES = [115200, 19200, 38400, 9600, 57600, 4800]


class SerialLink:
    """通过串口直接驱动 Icom 电台（USB 线或 CI-V 转换器）。"""

    def __init__(self, port: str, baud: int = 19200, radio_addr: int = 0x94,
                 callbacks: Optional[Dict[str, Callable]] = None, model=None):
        self.port = port
        self.baud = baud
        self.radio_addr = radio_addr
        self.cb: Dict[str, Callable] = callbacks or {}
        self.ser: Optional[serial.Serial] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._parser = civ.CivParser()
        self._last_send = 0.0
        self.meter_kind = "S"
        self._poll_paused = False
        self._meter_waiters = []
        self._waiter_lock = threading.Lock()
        # 型号风格（由 icom_models 注册表给出）：VFO 命令/模式字节/亚音命令
        self.throttle = 0.035                  # CI-V 命令最小间隔（秒），扫描时可临时调小
        self.vfo_style = "main_sub"
        self.mode_single_byte = False
        self.tone_style = "legacy"
        self._apply_model(model)

    # ---- 型号风格 ----
    def _apply_model(self, model) -> None:
        """按型号名（或 CI-V 地址）套用 icom_models 里的命令风格。"""
        try:
            from . import icom_models
            m = None
            if model is not None:
                name = getattr(model, "name", None) or getattr(model, "key", None) or str(model)
                m = icom_models.get_model(name)
            if m is None and self.radio_addr:
                # 没给型号时按 CI-V 地址猜（地址与机型码通常相同）
                m = icom_models.model_from_code(self.radio_addr)
            if m is not None:
                self.vfo_style = m.vfo_style
                self.mode_single_byte = bool(getattr(m, "mode_single_byte", False))
                self.tone_style = m.tone_style
        except Exception:  # noqa: BLE001
            pass

    # ---- 回调 ----
    def _emit(self, name: str, *args):
        fn = self.cb.get(name)
        if fn:
            try:
                fn(*args)
            except Exception:
                pass

    # ---- 传输层（子类可覆盖：串口 / 网络透传） ----
    def _open_transport(self) -> None:
        self.ser = serial.Serial(self.port, self.baud, timeout=0.02, write_timeout=0.5)

    def _close_transport(self) -> None:
        if self.ser:
            try:
                self.ser.close()
            except Exception:  # noqa: BLE001
                pass

    def _transport_write(self, data: bytes) -> None:
        self.ser.write(data)
        self.ser.flush()

    def _transport_read(self, size: int) -> bytes:
        return self.ser.read(size)

    # ---- 生命周期 ----
    def start(self) -> bool:
        try:
            self._open_transport()
        except Exception as e:                                  # noqa: BLE001
            self._emit("on_status", "打开串口失败：%s" % e)
            return False
        # 打开后立即做一次 19 00 广播探测：修正 CI-V 地址并回报型号
        try:
            ident = self.detect_identity(0.6)
        except Exception:  # noqa: BLE001
            ident = None
        if ident is not None:
            name, addr = ident
            if addr:
                self.radio_addr = int(addr)
            self._emit("on_model", name, self.radio_addr)
            if name:
                self._emit("on_status", "已识别电台：%s（CI-V 0x%02X）"
                           % (name, self.radio_addr))
        self._running = True
        self._thread = threading.Thread(target=self._run, name="IcomSerial", daemon=True)
        self._thread.start()
        self._emit("on_connected", True)
        self._emit("on_status", "串口已连接 %s @ %d" % (self.port, self.baud))
        return True

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
        self._close_transport()
        self._emit("on_connected", False)

    def disconnect(self):
        self.stop()

    # ---- 自动识别（CI-V 19 00 读机型） ----
    def detect_identity(self, timeout: float = 0.8):
        """广播 19 00 读机型，返回 (model_name, civ_addr)；无应答返回 None。

        帧格式：FE FE 00 E0 19 00 FD（目标地址 0x00 = 广播），
        回帧：  FE FE E0 <addr> 19 00 <code> ... FD。
        model_name 为 icom_models 注册表里的型号名；机型码未收录时为空串
        （此时 civ_addr 仍然有效，可用于继续通信）。
        """
        if self.ser is None and not getattr(self, "_transport_ready", False):
            return None
        for resetter in ("reset_input_buffer", "reset_output_buffer"):
            try:
                getattr(self.ser, resetter)()
            except Exception:  # noqa: BLE001  （部分假串口/网络透传没有该方法）
                pass
        try:
            self._transport_write(bytes([civ.PREAMBLE, civ.PREAMBLE, 0x00,
                                         civ.CONTROLLER_ADDR, 0x19, 0x00, civ.EOM]))
        except Exception:  # noqa: BLE001
            return None
        deadline = time.monotonic() + max(0.05, float(timeout))
        parser = civ.CivParser()
        while time.monotonic() < deadline:
            try:
                data = self._transport_read(256)
            except Exception:  # noqa: BLE001
                data = b""
            if data:
                for frame in parser.feed(data):
                    if frame.cmd != 0x19 or len(frame.data) < 2:
                        continue
                    if frame.data[0] != 0x00:      # 19 00 = 读机型
                        continue
                    addr = int(frame.frm)
                    code = int(frame.data[1])
                    return (icom_models.guess_model_from_code(code) or "", addr)
            else:
                time.sleep(0.02)
        return None

    @staticmethod
    def probe_port(port: str, baud: int, timeout: float = 0.5):
        """打开串口探测型号；成功返回 (model_name, addr)，失败关闭串口并返回 None。"""
        link = SerialLink(str(port), int(baud), radio_addr=0x00)
        try:
            link.ser = serial.Serial(str(port), int(baud), timeout=0.05, write_timeout=0.5)
        except Exception:  # noqa: BLE001  端口不存在/被占用
            link.ser = None
            return None
        try:
            ident = link.detect_identity(timeout)
            if ident is None:
                return None
            name, addr = ident
            if not addr:
                return None
            return (name or "", int(addr))
        except Exception:  # noqa: BLE001
            return None
        finally:
            try:
                link.ser.close()
            except Exception:  # noqa: BLE001
                pass
            link.ser = None

    # ---- 底层收发 ----
    def _write(self, data: bytes):
        if not (self.ser or getattr(self, "_transport_ready", False)):
            return
        now = time.monotonic()
        wait = self.throttle - (now - self._last_send)
        if wait > 0:
            time.sleep(wait)
        with self._lock:
            try:
                self._transport_write(data)
            except Exception:
                pass
        self._last_send = time.monotonic()

    def set_throttle(self, seconds: float) -> None:
        """临时调整 CI-V 命令间隔（扫描/批量操作时用更小的值加速）。"""
        self.throttle = max(0.002, min(0.08, float(seconds)))

    def send(self, payload: bytes):
        """payload 为不含 FE FE / FD 的 CI-V 命令体。"""
        self._write(bytes([0xFE, 0xFE, self.radio_addr, civ.CONTROLLER_ADDR]) + payload + b"\xFD")

    def _run(self):
        while self._running:
            try:
                self._run_once()
            except Exception:  # noqa: BLE001
                return

    def _run_once(self):
        """一次会话的收发循环；子类（网络透传）可在异常后重连再调用。"""
        # 首次试探机型
        self.send(bytes([0x19, 0x00]))
        tick = 0
        while self._running:
            try:
                data = self._transport_read(4096)
            except Exception:
                data = b""
            if data:
                self._emit("on_raw", data)
                for f in self._parser.feed(data):
                    parsed = civ.parse_frame(f)
                    if not parsed:
                        continue
                    kind, value = parsed
                    if kind == "frequency":
                        self._emit("on_frequency", int(value))
                    elif kind == "mode":
                        code, filt = value
                        self._emit("on_mode", civ.CIV_MODE_NAMES.get(code, "0x%02X" % code), filt)
                    elif kind == "meter":
                        sub, raw = value
                        name = civ.METER_NAMES.get(sub, "S")
                        if name == "S":
                            with self._waiter_lock:
                                waiter = self._meter_waiters.pop(0) if self._meter_waiters else None
                            if waiter is not None:
                                waiter[1]["raw"] = int(raw)
                                waiter[0].set()
                        self._emit("on_meter", name, int(raw))
                    elif kind == "ptt":
                        self._emit("on_ptt", bool(value))
                    elif kind == "model":
                        self._emit("on_model", civ.MODEL_CODES.get(value[1], "未知"), value[0])
                    elif kind == "scope":
                        self._emit("on_spectrum", civ.scope_amplitudes(value))
            tick += 1
            if self._poll_paused:
                time.sleep(0.03)
                continue
            if tick % 10 == 0:               # 约每 0.2 s
                self.send(bytes([0x03]))
            if tick % 30 == 0:
                self.send(bytes([0x04]))
            if tick % 3 == 0:
                self.send(civ.cmd_read_meter(self.radio_addr, self.meter_kind)[4:-1])
            time.sleep(0.02)

    # ---- 命令 API（与 LanClient 对齐）----
    def set_frequency(self, hz: int):
        self.send(civ.cmd_set_frequency(self.radio_addr, hz)[4:-1])

    def set_mode(self, mode: str, filt: int = 1):
        code = civ.CIV_MODE_CODES.get(civ.MODE_ALIASES.get(mode.upper(), mode.upper()), 0x01)
        self.send(civ.cmd_set_mode(self.radio_addr, code, filt,
                                   single_byte=self.mode_single_byte)[4:-1])

    def set_ptt(self, on: bool):
        self.send(civ.cmd_set_ptt(self.radio_addr, on)[4:-1])

    def swap_vfo(self):
        self.send(civ.cmd_swap_vfo(self.radio_addr)[4:-1])

    def set_tone(self, tone_hz: float, on: bool = True) -> None:
        try:
            if getattr(self, "tone_style", "legacy") == "1b03":
                self.send(civ.cmd_set_tone_1b03(self.radio_addr, tone_hz)[4:-1])
            else:
                idx = civ.tone_index(tone_hz)
                self.send(civ.cmd_set_tone_number(self.radio_addr, idx)[4:-1])
                self.send(civ.cmd_set_tone(self.radio_addr, bool(on), 0)[4:-1])
        except Exception:  # noqa: BLE001
            pass

    def set_split(self, on: bool, offset_hz: int = 0):
        self.send(civ.cmd_set_split(self.radio_addr, on, offset_hz)[4:-1])

    def set_agc(self, level: int):
        self.send(civ.cmd_set_agc(self.radio_addr, level)[4:-1])

    def set_preamp(self, on: bool):
        self.send(civ.cmd_set_preamp(self.radio_addr, on)[4:-1])

    def set_attenuator(self, db: int):
        self.send(civ.cmd_set_attenuator(self.radio_addr, db)[4:-1])

    def set_nb(self, on: bool):
        self.send(civ.cmd_set_nb(self.radio_addr, on)[4:-1])

    def set_nr(self, on: bool):
        self.send(civ.cmd_set_nr(self.radio_addr, on)[4:-1])

    def set_notch(self, on: bool):
        self.send(civ.cmd_set_notch(self.radio_addr, on)[4:-1])

    def set_af(self, value: int):
        self.send(civ.cmd_set_af_gain(self.radio_addr, value)[4:-1])

    def set_rf(self, value: int):
        self.send(civ.cmd_set_rf_gain(self.radio_addr, value)[4:-1])

    def set_sql(self, value: int):
        self.send(civ.cmd_set_sql(self.radio_addr, value)[4:-1])

    def set_tx_power(self, value: int):
        self.send(civ.cmd_set_tx_power(self.radio_addr, value)[4:-1])

    def scope_enable(self, span: int = 50000):
        self.send(civ.cmd_scope_on(self.radio_addr, span)[4:-1])

    def scope_disable(self):
        self.send(civ.cmd_scope_off(self.radio_addr)[4:-1])

    def request_scope(self):
        self.send(civ.cmd_scope_data(self.radio_addr)[4:-1])

    # ------------------------------------------------------------ 扫描支持
    def pause_poll(self, on: bool):
        self._poll_paused = bool(on)

    def read_meter_once(self, timeout: float = 0.35) -> int:
        ev = threading.Event()
        box = {}
        waiter = (ev, box)
        with self._waiter_lock:
            self._meter_waiters.append(waiter)
        self.send(civ.cmd_read_meter(self.radio_addr, "S")[4:-1])
        ok = ev.wait(timeout)
        with self._waiter_lock:
            if waiter in self._meter_waiters:
                self._meter_waiters.remove(waiter)
        return int(box.get("raw", 0)) if ok else 0

    def set_meter_kind(self, kind: str):
        self.meter_kind = (kind or "S").upper()

    def select_vfo(self, which: str):
        self.send(civ.cmd_select_vfo(self.radio_addr, which, self.vfo_style)[4:-1])

    def dual_watch(self, on: bool):
        self.send(civ.cmd_dual_watch(self.radio_addr, on)[4:-1])

    def read_split(self):
        self.send(civ.cmd_read_split(self.radio_addr)[4:-1])

    def send_cw(self, text: str):
        self.send(civ.cmd_send_cw(self.radio_addr, text)[4:-1])

    def set_keyer_speed(self, wpm: int):
        self.send(civ.cmd_set_keyer_speed(self.radio_addr, wpm)[4:-1])

    def set_break_in(self, on: bool):
        self.send(civ.cmd_set_break_in(self.radio_addr, on)[4:-1])

    def set_tuner(self, state: int):
        self.send(civ.cmd_set_tuner(self.radio_addr, state)[4:-1])

    def set_antenna(self, number: int):
        self.send(civ.cmd_set_antenna(self.radio_addr, number)[4:-1])

    def set_filter_width(self, wide: bool):
        self.send(civ.cmd_set_filter_width(self.radio_addr, wide)[4:-1])

    def set_ssb_tx_bw(self, narrow: bool):
        self.send(civ.cmd_set_ssb_tx_bw(self.radio_addr, narrow)[4:-1])

    def set_nb_level(self, level: int):
        self.send(civ.cmd_set_nb_level(self.radio_addr, level)[4:-1])

    def set_nr_level(self, level: int):
        self.send(civ.cmd_set_nr_level(self.radio_addr, level)[4:-1])

    def set_monitor(self, on: bool):
        self.send(civ.cmd_set_monitor(self.radio_addr, on)[4:-1])

    def set_vox(self, on: bool):
        self.send(civ.cmd_set_vox(self.radio_addr, on)[4:-1])

    def set_compressor(self, on: bool):
        self.send(civ.cmd_set_compressor(self.radio_addr, on)[4:-1])

    def set_apf(self, on: bool):
        self.send(civ.cmd_set_apf(self.radio_addr, on)[4:-1])

    def set_pbt(self, main: bool, value: int):
        self.send(civ.cmd_set_pbt(self.radio_addr, main, value)[4:-1])

    def stats(self):
        return 0, 0.0

    def _send_audio_pcm(self, pcm: bytes):
        pass                    # 串口模式音频走本机声卡，无需网络传输


def list_serial_ports():
    try:
        from serial.tools import list_ports
        return [(p.device, p.description or "") for p in list_ports.comports()]
    except Exception:
        return []
