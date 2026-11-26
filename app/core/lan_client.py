# -*- coding: utf-8 -*-
"""Icom LAN 客户端（等价于控制端 的网络部分）。

在独立线程里跑 asyncio，通过回调把频率/模式/表头/频谱/音频送到界面线程。
采用“单收包任务 + 事件驱动状态机”，避免多协程抢同一 socket。

可连接：
  * Icom 内置网络服务器的电台（IC-9700 / IC-705 / IC-7610 等）；
  * ICOM 网络电台服务端 建立的服务器；
  * 本软件自带的“远程电台服务器”（lan_server.py）。
"""
from __future__ import annotations

import asyncio
import socket
import struct
import sys
import threading
import time
from typing import Callable, Dict, List, Optional

from . import civ
from . import icom_models
from . import packets as P
from .udp import UdpEndpoint, open_udp

# 完整机型码表（与 icom_models 注册表同源，civ.MODEL_CODES 已合并）
MODEL_CODES: Dict[int, str] = dict(civ.MODEL_CODES)


class LanClient:
    def __init__(self, host: str, port: int = 50001, user: str = "", password: str = "",
                 model=None, callbacks: Optional[Dict[str, Callable]] = None,
                 model_db=None):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.model = model
        self.model_db = model_db          # 可选：0x90 型号名 -> ModelSpec
        self.cb: Dict[str, Callable] = callbacks or {}

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._tasks: List[asyncio.Task] = []

        self.ctrl_udp: Optional[UdpEndpoint] = None
        self.civ_udp: Optional[UdpEndpoint] = None
        self.audio_udp: Optional[UdpEndpoint] = None
        self.ctrl_addr = (host, port)
        self.civ_addr = (host, 50002)
        self.audio_addr = (host, 50003)

        self.my_id = 0
        self.remote_id = 0
        self.civ_my_id = 0
        self.civ_remote_id = 0
        self.token = 0
        self.token_request = 0
        self.auth_seq = 0
        self.civ_port = 50002
        self.audio_port = 50003
        self.civ_seq = 0
        self.seq = 0
        self.connected = False
        self.radio_addr = 0
        self.model_name = ""
        self.last_freq = 0
        self.last_mode = ("USB", 1)
        self.civ_parser = civ.CivParser()
        self._last_civ_send = 0.0
        self.throttle = 0.035
        self._audio_out: Optional[asyncio.Queue] = None
        self.meter_kind = "S"                 # 当前读取的表头（S/PO/SWR/ALC/COMP）
        self._ping_sent: Dict[int, float] = {}
        self._rtt_ms = 0
        self._pings_sent = 0
        self._pings_lost = 0
        self._poll_tick = 0
        self._reading_sub = False
        self._tx = False
        self._poll_paused = False
        self._meter_waiters = []
        self._waiter_lock = threading.Lock()

        # 握手/登录事件
        self._ev_ready: Optional[asyncio.Event] = None
        self._ev_login: Optional[asyncio.Event] = None
        self._ev_info: Optional[asyncio.Event] = None
        self._ev_civ_ready: Optional[asyncio.Event] = None
        self._login_ok = False
        # 连接诊断：区分“登录超时 / 认证失败 / 端口信息缺失”
        self._login_denied = False
        self._login_responded = False
        self._login_error = ""
        self._port_info_received = False

    # ------------------------------------------------------------ 生命周期
    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="IcomLanClient", daemon=True)
        self._thread.start()

    def _run(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._main())
        except Exception as e:                                  # noqa: BLE001
            self._emit("on_status", "连接异常：%s" % e)
        finally:
            try:
                self._loop.run_until_complete(self._async_close())
            except Exception:
                pass
            try:
                self._loop.close()
            except Exception:
                pass
            self._running = False
            self.connected = False
            self._emit("on_connected", False)

    def stop(self):
        self._running = False
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(lambda: [t.cancel() for t in self._tasks])

    def disconnect(self):
        self.stop()

    def _emit(self, name: str, *args):
        fn = self.cb.get(name)
        if fn:
            try:
                fn(*args)
            except Exception:
                pass

    # ------------------------------------------------------------ 套接字
    async def _open_endpoints(self):
        self.ctrl_udp = await open_udp()
        self.my_id = P.make_my_id(self.ctrl_udp.local_port)
        self.civ_udp = await open_udp()
        self.civ_my_id = P.make_my_id(self.civ_udp.local_port)
        self.audio_udp = await open_udp()

    def _next_seq(self) -> int:
        self.seq = (self.seq + 1) & 0xFFFF
        return self.seq

    def _send_ctrl(self, data: bytes):
        if self.ctrl_udp is not None:
            self.ctrl_udp.sendto(data, self.ctrl_addr)

    def _send_civ(self, data: bytes):
        # 端口可能由电台在登录后下发，这里每次按最新 civ_port 计算，避免竞态
        if self.civ_udp is not None:
            self.civ_udp.sendto(data, (self.host, self.civ_port))

    async def _recv_loop(self, endpoint: UdpEndpoint, handler):
        while self._running:
            try:
                data, _addr = await endpoint.recv()
            except (asyncio.CancelledError, OSError):
                return
            try:
                handler(data)
            except Exception:
                pass

    # ------------------------------------------------------------ 主流程
    async def _main(self):
        await self._open_endpoints()
        self._audio_out = asyncio.Queue(maxsize=64)
        self._ev_ready = asyncio.Event()
        self._ev_login = asyncio.Event()
        self._ev_info = asyncio.Event()
        self._ev_civ_ready = asyncio.Event()
        self._tasks = [
            asyncio.create_task(self._recv_loop(self.ctrl_udp, self._on_ctrl)),
            asyncio.create_task(self._recv_loop(self.civ_udp, self._on_civ)),
            asyncio.create_task(self._recv_loop(self.audio_udp, self._on_audio)),
            asyncio.create_task(self._keepalive()),
        ]

        self._emit("on_status", "正在握手 %s:%d" % (self.host, self.port))
        if not await self._handshake():
            self._emit("on_status", "握手失败：电台无响应（检查 IP/端口、防火墙与网络）")
            return
        self._emit("on_status", "正在登录…")
        if not await self._login():
            self._emit("on_status", self._login_error or "登录失败")
            return
        self._send_token(2)
        # 等待电台下发端口信息（0x90 / 0x50 报文），否则会退回默认 50002
        try:
            await asyncio.wait_for(self._ev_info.wait(), 1.5)
            self._port_info_received = True
        except asyncio.TimeoutError:
            self._port_info_received = False
        self.civ_addr = (self.host, self.civ_port)
        self.audio_addr = (self.host, self.audio_port)
        self._send_conninfo()
        await self._civ_handshake()
        self._send_open_stream(True)
        self._send_audio_start()
        await asyncio.sleep(0.1)

        self.connected = True
        self._emit("on_connected", True)
        if self._port_info_received:
            self._emit("on_status", "已连接 %s（%s）" % (self.model_name or "电台", self.host))
        else:
            self._emit("on_status",
                       "已连接 %s（%s）；未收到电台端口信息（0x90/0x50），使用默认端口 %d/%d"
                       % (self.model_name or "电台", self.host, self.civ_port, self.audio_port))
        await self._detect_radio()
        self._tasks.append(asyncio.create_task(self._poll_loop()))
        self._tasks.append(asyncio.create_task(self._audio_send_loop()))
        self._tasks.append(asyncio.create_task(self._token_renew()))
        while self._running:
            await asyncio.sleep(0.2)

    async def _handshake(self) -> bool:
        for _ in range(12):
            self._ev_ready.clear()
            self._send_ctrl(P.build_control(P.T_ARE_YOU_THERE, self._next_seq(), self.my_id, 0xFFFFFFFF))
            try:
                await asyncio.wait_for(self._ev_ready.wait(), 1.0)
            except asyncio.TimeoutError:
                continue
            if self.remote_id:
                self._send_ctrl(P.build_control(P.T_READY, self._next_seq(), self.my_id, self.remote_id))
                return True
        return False

    async def _login(self) -> bool:
        self._ev_login.clear()
        self._login_denied = False
        self._login_responded = False
        self._login_error = ""
        self.token_request = P.random_token_request()
        self._send_ctrl(P.build_login(self._next_seq(), self.my_id, self.remote_id,
                                      self.user, self.password, self.token_request, self.auth_seq))
        self.auth_seq += 1
        end = time.monotonic() + 5.0
        while time.monotonic() < end:
            try:
                await asyncio.wait_for(self._ev_login.wait(), 0.4)
                break
            except asyncio.TimeoutError:
                continue
        if self._login_ok and self.token:
            return True
        if self._login_denied:
            self._login_error = "认证失败：用户名或密码错误（电台返回 0xFEFFFFFF）"
        elif self._login_responded:
            self._login_error = "登录失败：电台拒绝登录（请检查用户名/密码与电台的远程设置）"
        else:
            self._login_error = "登录超时：电台在 5 秒内未响应登录请求（检查 UDP 50001 与网络）"
        return False

    async def _civ_handshake(self):
        for _ in range(8):
            self._ev_civ_ready.clear()
            self._send_civ(P.build_control(P.T_ARE_YOU_THERE, self._next_seq(), self.civ_my_id, 0xFFFFFFFF))
            try:
                await asyncio.wait_for(self._ev_civ_ready.wait(), 0.8)
            except asyncio.TimeoutError:
                continue
            if self.civ_remote_id:
                self._send_civ(P.build_control(P.T_READY, self._next_seq(), self.civ_my_id, self.civ_remote_id))
                return

    def _send_token(self, magic: int):
        self._send_ctrl(P.build_token(self._next_seq(), self.my_id, self.remote_id,
                                      magic, self.token_request, self.token, self.auth_seq))
        self.auth_seq += 1

    def _send_conninfo(self):
        local_audio = self.audio_udp.local_port if self.audio_udp else 0
        pkt = bytearray(P.build_conninfo(self._next_seq(), self.my_id, self.remote_id,
                                         self.token_request, self.token, self.auth_seq,
                                         self.civ_udp.local_port if self.civ_udp else 0, local_audio))
        pkt.extend(b"\x00\x00\x00\x00")
        struct.pack_into(">I", pkt, 0x8C, local_audio)
        self.auth_seq += 1
        self._send_ctrl(bytes(pkt))

    def _send_audio_start(self):
        pkt = bytearray(0x20)
        struct.pack_into("<I", pkt, 0, 0x20)
        struct.pack_into("<H", pkt, 4, P.T_AUDIO_START)
        struct.pack_into("<H", pkt, 6, self._next_seq())
        struct.pack_into(">I", pkt, 8, self.my_id)
        struct.pack_into(">I", pkt, 12, self.remote_id)
        struct.pack_into(">I", pkt, 0x10, self.audio_udp.local_port if self.audio_udp else 0)
        struct.pack_into(">I", pkt, 0x14, P.AUDIO_RATE)
        pkt[0x18] = 0x01
        self._send_ctrl(bytes(pkt))

    def _send_open_stream(self, on: bool):
        self._send_civ(P.build_open_stream(self._next_seq(), self.civ_my_id, self.civ_remote_id,
                                           self.civ_seq, on))
        self.civ_seq = (self.civ_seq + 1) & 0xFFFF

    def _resolve_spec(self, name: str):
        """按型号名在 ModelDatabase 里找 spec（也接受注册表别名）。"""
        name = str(name or "").strip()
        if not name or self.model_db is None:
            return None
        spec = self.model_db.get(name)
        if spec is not None:
            return spec
        registry_name = icom_models.guess_model_from_name(name)
        if registry_name:
            return self.model_db.get(registry_name)
        return None

    def _match_model(self, name: str) -> None:
        """0x90 / 19 00 的型号名 -> ModelSpec（匹配到就更新 self.model）。"""
        spec = self._resolve_spec(name)
        if spec is not None:
            self.model = spec
            self.model_name = getattr(spec, "name", name) or name

    async def _detect_radio(self):
        """广播 19 00 读机型；无应答时按 0x90 型号名 / 预选型号 / 默认地址兜底。"""
        self.send(civ.cmd_read_id(0x00)[4:-1])
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if self.radio_addr:
                return
            await asyncio.sleep(0.1)
        # 19 00 无应答：优先用 0x90 下发的型号名，其次用用户预选型号
        spec = self._resolve_spec(self.model_name) if self.model_name else None
        if spec is None and self.model is not None:
            spec = self.model
        if spec is not None:
            self.model = spec
            self.model_name = getattr(spec, "name", "") or self.model_name
            self.radio_addr = int(getattr(spec, "civ_addr", 0) or 0x94)
            self._emit("on_model", self.model_name, self.radio_addr)
            self._emit("on_status", "未收到 19 00 应答，按型号 %s 使用 CI-V 0x%02X"
                       % (self.model_name or "未知", self.radio_addr))
            return
        addr = self._guess_addr()
        self.radio_addr = addr
        self._emit("on_status",
                   "未收到 19 00 应答，按默认 CI-V 0x%02X 尝试（型号可能识别不准）" % addr)

    def _guess_addr(self) -> int:
        name = self.model_name or ""
        registry_name = icom_models.guess_model_from_name(name) if name else None
        model = icom_models.get_model(registry_name) if registry_name else None
        if model is not None:
            return int(model.civ_addr)
        if self.model is not None and getattr(self.model, "civ_addr", 0):
            return int(self.model.civ_addr)
        return 0x94

    # ------------------------------------------------------------ 收包
    def _on_ctrl(self, data: bytes):
        if len(data) < 6:
            return
        ptype = struct.unpack_from("<H", data, 4)[0]
        seq = struct.unpack_from("<H", data, 6)[0] if len(data) >= 8 else 0
        sender = struct.unpack_from(">I", data, 8)[0] if len(data) >= 12 else 0

        if ptype == P.T_PING:
            if len(data) >= 0x11 and data[0x10] == 0x00:
                self._send_ctrl(P.build_ping(seq, self.my_id, sender, reply=True))
            else:
                sent = self._ping_sent.pop(seq, None)
                if sent is not None:
                    self._rtt_ms = max(1, int(round((time.monotonic() - sent) * 1000)))
            return
        if ptype == P.T_ARE_YOU_READY:
            self.remote_id = sender
            if self._ev_ready:
                self._ev_ready.set()
            return
        if ptype == P.T_READY:
            return
        if ptype == P.T_AUDIO or ptype == P.T_AUDIO_TX:
            if len(data) > 16:
                self._emit("on_audio", data[16:])
            return
        if ptype != P.T_CONTROL or len(data) < 0x14:
            return

        sub = struct.unpack_from("<I", data, 0x10)[0]
        if len(data) == 0x60 and sub == P.T_LOGIN:
            err = struct.unpack_from("<I", data, 0x30)[0]
            tok = struct.unpack_from("<I", data, 0x1C)[0]
            t_req = struct.unpack_from("<H", data, 0x1A)[0]
            if t_req == self.token_request:
                self._login_responded = True
                if err == 0xFEFFFFFF:
                    self._login_ok = False
                    self._login_denied = True
                    if self._ev_login:
                        self._ev_login.set()
                else:
                    self.token = tok
                    self._login_ok = True
                    if self._ev_login:
                        self._ev_login.set()
        elif len(data) == 0x90:
            name = data[0x40:0x60].split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
            if name:
                self.model_name = name
                # 0x90 的型号名（如 "IC-9700"）用来匹配型号库，命中后更新 self.model
                self._match_model(name)
            civ_port = struct.unpack_from(">I", data, 0x7C)[0] if len(data) >= 0x80 else 0
            audio_port = struct.unpack_from(">I", data, 0x80)[0] if len(data) >= 0x84 else 0
            if 0 < civ_port < 65536:
                self.civ_port = civ_port
            if 0 < audio_port < 65536:
                self.audio_port = audio_port
            if self._ev_info:
                self._ev_info.set()
        elif len(data) == 0x50:
            port = struct.unpack_from(">H", data, 0x42)[0] if len(data) >= 0x44 else 0
            if port:
                self.civ_port = port
                if self.audio_port == 50003:
                    self.audio_port = port + 1 if port + 1 < 65536 else 50003
            if self._ev_info:
                self._ev_info.set()
        elif data[0x10] == P.T_CIV and len(data) > 0x15:
            self._handle_civ_stream(data[0x15:])

    def _on_civ(self, data: bytes):
        if len(data) < 6:
            return
        ptype = struct.unpack_from("<H", data, 4)[0]
        seq = struct.unpack_from("<H", data, 6)[0] if len(data) >= 8 else 0
        sender = struct.unpack_from(">I", data, 8)[0] if len(data) >= 12 else 0
        if ptype == P.T_PING:
            if len(data) >= 0x11 and data[0x10] == 0x00:
                self._send_civ(P.build_ping(seq, self.civ_my_id, sender, reply=True))
            return
        if ptype == P.T_ARE_YOU_READY:
            self.civ_remote_id = sender
            if self._ev_civ_ready:
                self._ev_civ_ready.set()
            return
        if ptype == P.T_CONTROL and len(data) > 0x15 and data[0x10] == P.T_CIV:
            self._handle_civ_stream(data[0x15:])

    def _handle_civ_stream(self, stream: bytes):
        if not stream:
            return
        for f in self.civ_parser.feed(stream):
            parsed = civ.parse_frame(f)
            if parsed is None:
                continue
            kind, value = parsed
            if kind == "frequency":
                if self._reading_sub:
                    self._emit("on_sub_frequency", int(value))
                else:
                    self.last_freq = int(value)
                    self._emit("on_frequency", int(value))
            elif kind == "mode":
                code, filt = value
                self.last_mode = (civ.CIV_MODE_NAMES.get(code, "0x%02X" % code), filt)
                self._emit("on_mode", self.last_mode[0], filt)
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
                self._tx = bool(value)
                self._emit("on_ptt", bool(value))
            elif kind == "split":
                self._emit("on_split", bool(value[0]), int(value[1]))
            elif kind == "model":
                frm, model_byte = value[0], value[1]
                self.radio_addr = frm
                name = MODEL_CODES.get(model_byte, "")
                if not name and self.model_name:
                    name = icom_models.guess_model_from_name(self.model_name) or self.model_name
                if name:
                    self.model_name = name
                    self._match_model(name)
                self._emit("on_model", self.model_name or name, frm)
            elif kind == "scope":
                self._emit("on_spectrum", civ.scope_amplitudes(value))

    def _on_audio(self, data: bytes):
        if len(data) > 16:
            self._emit("on_audio", data[16:])

    # ------------------------------------------------------------ 后台任务
    async def _keepalive(self):
        seq = 0
        while self._running:
            try:
                self._send_ctrl(P.build_ping(seq, self.my_id, self.remote_id))
                if self.civ_remote_id:
                    self._send_civ(P.build_ping(seq, self.civ_my_id, self.civ_remote_id))
                self._ping_sent[seq] = time.monotonic()
                self._pings_sent += 1
                # 超过 2 秒没回的算丢失
                now = time.monotonic()
                for old in [k for k, t in self._ping_sent.items() if now - t > 2.0]:
                    del self._ping_sent[old]
                    self._pings_lost += 1
                if self._pings_sent % 4 == 0:
                    total = self._pings_sent
                    loss = 100.0 * self._pings_lost / total if total else 0.0
                    self._emit("on_stats", self._rtt_ms, round(loss, 1))
                    if total > 4000:
                        self._pings_sent = self._pings_lost = 0
                seq = (seq + 1) & 0xFFFF
                await asyncio.sleep(0.5)
            except asyncio.CancelledError:
                return

    async def _token_renew(self):
        while self._running and self.connected:
            await asyncio.sleep(45.0)
            if self.connected:
                self._send_token(5)

    async def _poll_loop(self):
        while self._running and self.connected:
            if self._poll_paused:
                await asyncio.sleep(0.1)
                continue
            self._poll_tick += 1
            self.send(civ.cmd_read_frequency(self.radio_addr)[4:-1])
            await asyncio.sleep(0.08)
            self.send(civ.cmd_read_mode(self.radio_addr)[4:-1])
            for _ in range(5):
                await asyncio.sleep(0.12)
                if not self.connected:
                    return
                self.send(civ.cmd_read_meter(self.radio_addr, self.meter_kind)[4:-1])
            # 每 ~2 秒补读一次副频与分频状态（先把主 VFO 切回来，避免影响用户操作）
            if self._poll_tick % 3 == 0 and not self._tx:
                self.send(civ.cmd_select_vfo(self.radio_addr, "B")[4:-1])
                await asyncio.sleep(0.06)
                self._reading_sub = True
                self.send(civ.cmd_read_frequency(self.radio_addr)[4:-1])
                await asyncio.sleep(0.10)
                self._reading_sub = False
                self.send(civ.cmd_select_vfo(self.radio_addr, "A")[4:-1])
                await asyncio.sleep(0.06)
                self.send(civ.cmd_read_split(self.radio_addr)[4:-1])
            await asyncio.sleep(0.3)

    async def _audio_send_loop(self):
        while self._running:
            try:
                pcm = await asyncio.wait_for(self._audio_out.get(), 0.5)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                return
            if self.audio_udp is not None and pcm:
                self.audio_udp.sendto(P.build_audio(self._next_seq(), self.my_id,
                                                    self.remote_id, pcm, P.T_AUDIO_TX),
                                      (self.host, self.audio_port))

    # ------------------------------------------------------------ 命令 API
    def _send_audio_pcm(self, pcm: bytes):
        if self._loop and self._loop.is_running() and self._audio_out is not None:
            try:
                self._loop.call_soon_threadsafe(self._audio_out.put_nowait, pcm)
            except Exception:
                pass

    async def civ_send(self, payload: bytes):
        data = bytes([0xFE, 0xFE, self.radio_addr, civ.CONTROLLER_ADDR]) + payload + b"\xFD"
        elapsed = time.monotonic() - self._last_civ_send
        if elapsed < self.throttle:
            await asyncio.sleep(self.throttle - elapsed)
        self._send_civ(P.build_civ(self._next_seq(), self.civ_my_id, self.civ_remote_id,
                                   self.civ_seq, data))
        self.civ_seq = (self.civ_seq + 1) & 0xFFFF
        self._last_civ_send = time.monotonic()

    def send(self, payload: bytes):
        if self._loop and self._loop.is_running():
            return asyncio.run_coroutine_threadsafe(self.civ_send(payload), self._loop)
        return None

    def _body(self, frame: bytes) -> bytes:
        return frame[4:-1]

    def set_frequency(self, hz: int):
        self.send(self._body(civ.cmd_set_frequency(self.radio_addr, hz)))

    def set_mode(self, mode: str, filt: int = 1):
        code = civ.CIV_MODE_CODES.get(civ.MODE_ALIASES.get(mode.upper(), mode.upper()), 0x01)
        self.send(self._body(civ.cmd_set_mode(self.radio_addr, code, filt)))

    def set_ptt(self, on: bool):
        self._tx = bool(on)
        self.send(self._body(civ.cmd_set_ptt(self.radio_addr, on)))

    def swap_vfo(self):
        self.send(self._body(civ.cmd_swap_vfo(self.radio_addr)))

    def set_tone(self, tone_hz: float, on: bool = True) -> None:
        """设置 CTCSS 亚音：IC-7100 走 1B 03，其它机型走 1B 00 + 16 42/43。"""
        try:
            if getattr(self, "tone_style", "legacy") == "1b03":
                self.send(self._body(civ.cmd_set_tone_1b03(self.radio_addr, tone_hz)))
            else:
                idx = civ.tone_index(tone_hz)
                self.send(self._body(civ.cmd_set_tone_number(self.radio_addr, idx)))
                self.send(self._body(civ.cmd_set_tone(self.radio_addr, bool(on), 0)))
        except Exception:  # noqa: BLE001
            pass

    def set_split(self, on: bool, offset_hz: int = 0):
        self.send(self._body(civ.cmd_set_split(self.radio_addr, on, offset_hz)))

    def set_agc(self, level: int):
        self.send(self._body(civ.cmd_set_agc(self.radio_addr, level)))

    def set_preamp(self, on: bool):
        self.send(self._body(civ.cmd_set_preamp(self.radio_addr, on)))

    def set_attenuator(self, db: int):
        self.send(self._body(civ.cmd_set_attenuator(self.radio_addr, db)))

    def set_nb(self, on: bool):
        self.send(self._body(civ.cmd_set_nb(self.radio_addr, on)))

    def set_nr(self, on: bool):
        self.send(self._body(civ.cmd_set_nr(self.radio_addr, on)))

    def set_notch(self, on: bool):
        self.send(self._body(civ.cmd_set_notch(self.radio_addr, on)))

    def set_af(self, value: int):
        self.send(self._body(civ.cmd_set_af_gain(self.radio_addr, value)))

    def set_rf(self, value: int):
        self.send(self._body(civ.cmd_set_rf_gain(self.radio_addr, value)))

    def set_sql(self, value: int):
        self.send(self._body(civ.cmd_set_sql(self.radio_addr, value)))

    def set_tx_power(self, value: int):
        self.send(self._body(civ.cmd_set_tx_power(self.radio_addr, value)))

    def scope_enable(self, span: int = 50000):
        self.send(self._body(civ.cmd_scope_on(self.radio_addr, span)))

    def scope_disable(self):
        self.send(self._body(civ.cmd_scope_off(self.radio_addr)))

    def request_scope(self):
        self.send(self._body(civ.cmd_scope_data(self.radio_addr)))

    # ------------------------------------------------------------ 扫描支持
    def pause_poll(self, on: bool):
        """扫描频谱时暂停常规轮询，避免与扫描抢 CI-V 通道。"""
        self._poll_paused = bool(on)

    def read_meter_once(self, timeout: float = 0.35) -> int:
        """同步读一次 S 表（供扫描使用），超时返回 0。"""
        ev = threading.Event()
        box = {}
        waiter = (ev, box)
        with self._waiter_lock:
            self._meter_waiters.append(waiter)
        self.send(self._body(civ.cmd_read_meter(self.radio_addr, "S")))
        ok = ev.wait(timeout)
        with self._waiter_lock:
            if waiter in self._meter_waiters:
                self._meter_waiters.remove(waiter)
        return int(box.get("raw", 0)) if ok else 0

    # ------------------------------------------------------------ 扩展命令
    def set_throttle(self, seconds: float) -> None:
        self.throttle = max(0.002, min(0.08, float(seconds)))

    def set_meter_kind(self, kind: str):
        self.meter_kind = (kind or "S").upper()

    def stats(self):
        """(往返时延 ms, 丢包率 %)"""
        return self._rtt_ms, (100.0 * self._pings_lost / self._pings_sent if self._pings_sent else 0.0)

    def select_vfo(self, which: str):
        self.send(self._body(civ.cmd_select_vfo(self.radio_addr, which)))

    def dual_watch(self, on: bool):
        self.send(self._body(civ.cmd_dual_watch(self.radio_addr, on)))

    def read_split(self):
        self.send(self._body(civ.cmd_read_split(self.radio_addr)))

    def send_cw(self, text: str):
        self.send(self._body(civ.cmd_send_cw(self.radio_addr, text)))

    def set_keyer_speed(self, wpm: int):
        self.send(self._body(civ.cmd_set_keyer_speed(self.radio_addr, wpm)))

    def set_break_in(self, on: bool):
        self.send(self._body(civ.cmd_set_break_in(self.radio_addr, on)))

    def set_tuner(self, state: int):
        self.send(self._body(civ.cmd_set_tuner(self.radio_addr, state)))

    def set_antenna(self, number: int):
        self.send(self._body(civ.cmd_set_antenna(self.radio_addr, number)))

    def set_filter_width(self, wide: bool):
        self.send(self._body(civ.cmd_set_filter_width(self.radio_addr, wide)))

    def set_ssb_tx_bw(self, narrow: bool):
        self.send(self._body(civ.cmd_set_ssb_tx_bw(self.radio_addr, narrow)))

    def set_nb_level(self, level: int):
        self.send(self._body(civ.cmd_set_nb_level(self.radio_addr, level)))

    def set_nr_level(self, level: int):
        self.send(self._body(civ.cmd_set_nr_level(self.radio_addr, level)))

    def set_monitor(self, on: bool):
        self.send(self._body(civ.cmd_set_monitor(self.radio_addr, on)))

    def set_vox(self, on: bool):
        self.send(self._body(civ.cmd_set_vox(self.radio_addr, on)))

    def set_compressor(self, on: bool):
        self.send(self._body(civ.cmd_set_compressor(self.radio_addr, on)))

    def set_apf(self, on: bool):
        self.send(self._body(civ.cmd_set_apf(self.radio_addr, on)))

    def set_pbt(self, main: bool, value: int):
        self.send(self._body(civ.cmd_set_pbt(self.radio_addr, main, value)))

    # ------------------------------------------------------------ 关闭
    async def _async_close(self):
        if self.connected:
            try:
                self._send_open_stream(False)
                self._send_token(1)
                await asyncio.sleep(0.1)
            except Exception:
                pass
        self.connected = False
        for t in self._tasks:
            t.cancel()
        self._tasks = []
        for ep in (self.ctrl_udp, self.civ_udp, self.audio_udp):
            if ep is not None:
                ep.close()
