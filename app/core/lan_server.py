# -*- coding: utf-8 -*-
"""远程电台服务器（等价于电台服务端 的服务器端）。

把本机串口/USB 连接的 Icom 电台，用 Icom LAN 协议发布到局域网，
供本软件客户端（lan_client.py）或ICOM 网络电台控制端 连接。

协议要点见 packets.py 顶部说明。服务器实现的是“电台侧”：
  * 应答 0x03 握手、0x05 PING、0x70 登录、0x30 Token、0x80 连接信息；
  * 把客户端的 CI-V 封装解出后转交本机电台后端；
  * 把电台后端返回的原始 CI-V 帧广播给所有已登录客户端；
  * 转发双向音频（PCM 16bit 单声道 48 kHz）。
"""
from __future__ import annotations

import asyncio
import socket
import struct
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from . import packets as P
from .udp import UdpEndpoint, open_udp


@dataclass
class ClientSession:
    ctrl_addr: Tuple[str, int]
    client_id: int = 0
    token: int = 0
    token_request: int = 0
    auth_seq: int = 0
    logged_in: bool = False
    stream_open: bool = False
    civ_addr: Optional[Tuple[str, int]] = None
    audio_addr: Optional[Tuple[str, int]] = None
    last_seen: float = field(default_factory=time.monotonic)
    name: str = ""
    user: str = ""


class LanServer:
    """Icom LAN 电台侧服务器。"""

    def __init__(self, backend, port: int = 50001, user: str = "", password: str = "",
                 radio_name: str = "IcomRemote", on_event: Optional[Callable[[str], None]] = None,
                 on_rx_audio: Optional[Callable[[bytes], None]] = None):
        self.backend = backend                 # SimRadio / SerialLink
        self.port = port
        self.user = user
        self.password = password
        self.radio_name = radio_name
        self.on_event = on_event or (lambda msg: None)
        self.on_rx_audio = on_rx_audio

        self.sessions: Dict[Tuple[str, int], ClientSession] = {}
        self.ctrl_udp: Optional[UdpEndpoint] = None
        self.civ_udp: Optional[UdpEndpoint] = None
        self.audio_udp: Optional[UdpEndpoint] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._tasks: List[asyncio.Task] = []
        self.seq = 0
        self.civ_seq = 0
        self._audio_queue: "asyncio.Queue[bytes]" = None       # type: ignore
        self._logged_in_count = 0

    # ------------------------------------------------------------ 生命周期
    def start(self) -> bool:
        if self._running:
            return True
        self._thread = threading.Thread(target=self._run, name="IcomLanServer", daemon=True)
        self._thread.start()
        return True

    def _run(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._main())
        except Exception as e:                       # noqa: BLE001
            self.on_event("服务器异常：%s" % e)
        finally:
            try:
                self._loop.close()
            except Exception:
                pass
            self._running = False

    def stop(self):
        self._running = False
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(lambda: [t.cancel() for t in self._tasks])

    # ------------------------------------------------------------ 初始化
    async def _bind(self):
        self.ctrl_udp = await open_udp(("0.0.0.0", self.port))
        self.civ_udp = await open_udp(("0.0.0.0", self.port + 1))
        self.audio_udp = await open_udp(("0.0.0.0", self.port + 2))

    async def _main(self):
        self._audio_queue = asyncio.Queue(maxsize=256)
        await self._bind()
        self._running = True
        self.on_event("服务器已启动：UDP %d（控制） / %d（CI-V） / %d（音频）"
                      % (self.port, self.port + 1, self.port + 2))
        # 订阅电台后端的原始 CI-V 帧
        try:
            self.backend.attach(self._on_backend_raw)
        except Exception:
            pass
        loop = asyncio.get_running_loop()
        self._tasks = [
            asyncio.create_task(self._recv_loop(self.ctrl_udp, self._on_ctrl)),
            asyncio.create_task(self._recv_loop(self.civ_udp, self._on_civ)),
            asyncio.create_task(self._recv_loop(self.audio_udp, self._on_audio)),
            asyncio.create_task(self._audio_pump()),
        ]
        while self._running:
            await asyncio.sleep(0.25)

    async def _recv_loop(self, endpoint: UdpEndpoint, handler):
        while self._running:
            try:
                data, addr = await endpoint.recv()
            except (asyncio.CancelledError, OSError):
                return
            if not self._running:
                return
            # 客户端 ID 取零地址时用源端口构造
            cid = P.make_my_id(addr[1])
            try:
                handler(data, addr, cid)
            except Exception:
                pass

    # ------------------------------------------------------------ 发送
    def _next_seq(self) -> int:
        self.seq = (self.seq + 1) & 0xFFFF
        return self.seq

    def _send_ctrl(self, data: bytes, addr):
        if self.ctrl_udp is not None:
            self.ctrl_udp.sendto(data, addr)

    def _send_civ(self, data: bytes, addr):
        if self.civ_udp is not None:
            self.civ_udp.sendto(data, addr)

    # ------------------------------------------------------------ 控制通道
    def _session(self, addr, client_id: int) -> ClientSession:
        s = self.sessions.get(addr)
        if s is None:
            s = ClientSession(ctrl_addr=addr, client_id=client_id)
            self.sessions[addr] = s
            self.on_event("客户端接入：%s:%d" % addr)
        s.last_seen = time.monotonic()
        s.client_id = client_id
        return s

    def _on_ctrl(self, data: bytes, addr, cid: int):
        pkt = P.parse(data)
        if pkt is None:
            return
        s = self._session(addr, cid)
        my_id = P.make_my_id(self.port)
        if len(data) < 16:
            return
        ptype = struct.unpack_from("<H", data, 4)[0]
        if ptype == P.T_PING:
            if len(data) >= 0x11 and data[0x10] == 0x00:
                self._send_ctrl(P.build_ping(pkt.seq, my_id, cid, reply=True), addr)
            return
        if ptype == P.T_ARE_YOU_THERE:
            self._send_ctrl(P.build_control(P.T_ARE_YOU_READY, self._next_seq(), my_id, cid), addr)
            return
        if ptype == P.T_READY:
            return
        if ptype == P.T_AUDIO_START:
            port = struct.unpack_from(">I", data, 0x10)[0] if len(data) >= 0x14 else 0
            if 0 < port < 65536:
                s = self._session(addr, cid)
                s.audio_addr = (addr[0], port)
            return
        sub = None
        if len(data) >= 0x18 and data[4] == P.T_CONTROL:
            v = struct.unpack_from("<I", data, 0x10)[0]
            if v in (P.T_LOGIN, P.T_TOKEN, P.T_CONNINFO):
                sub = v
        if sub == P.T_LOGIN:
            self._handle_login(data, addr, s, my_id, cid)
        elif sub == P.T_TOKEN:
            s.token = struct.unpack_from("<I", data, 0x1C)[0] if len(data) >= 0x20 else 0
        elif sub == P.T_CONNINFO:
            self._handle_conninfo(data, addr, s)
        else:
            pass

    def _handle_login(self, data: bytes, addr, s: ClientSession, my_id: int, cid: int):
        token_request = struct.unpack_from("<H", data, 0x1A)[0] if len(data) >= 0x1C else 0
        auth_seq = struct.unpack_from("<H", data, 0x16)[0] if len(data) >= 0x18 else 0
        user = P.decode_credentials(data[0x40:0x50]) if len(data) >= 0x50 else ""
        password = P.decode_credentials(data[0x50:0x60]) if len(data) >= 0x60 else ""
        name = data[0x60:0x68].split(b"\x00", 1)[0].decode("ascii", "ignore") if len(data) >= 0x68 else ""
        ok = True
        if self.user and user != self.user:
            ok = False
        if self.password and password != self.password:
            ok = False
        s.token_request = token_request
        s.auth_seq = auth_seq
        s.name = name
        s.user = user
        s.token = (token_request * 31 + 0x1234) & 0xFFFFFFFF if ok else 0
        s.logged_in = ok
        if ok:
            self._logged_in_count += 1
            self.on_event("客户端 %s 登录成功（用户 %s，来自 %s）" % (name or "?", user or "-", addr[0]))
        else:
            self.on_event("客户端 %s 登录失败（密码错误）" % addr[0])

        # 0x60 长度应答：客户端在 0x1A/0x1C 取 token_request/token，在 0x30 取错误码
        resp = bytearray(0x60)
        struct.pack_into("<I", resp, 0, 0x60)
        struct.pack_into("<H", resp, 4, P.T_CONTROL)
        struct.pack_into("<H", resp, 6, self._next_seq())
        struct.pack_into(">I", resp, 8, my_id)
        struct.pack_into(">I", resp, 12, cid)
        struct.pack_into("<I", resp, 0x10, P.T_LOGIN)
        resp[0x14] = 0x01
        resp[0x15] = 0x00
        struct.pack_into("<H", resp, 0x16, auth_seq)
        struct.pack_into("<H", resp, 0x1A, token_request)
        struct.pack_into("<I", resp, 0x1C, s.token)
        struct.pack_into("<I", resp, 0x30, 0 if ok else 0xFEFFFFFF)
        self._send_ctrl(bytes(resp), addr)

        # 0x90 长度：机型名（客户端在 0x40 取 32 字节）
        info = bytearray(0x90)
        struct.pack_into("<I", info, 0, 0x90)
        struct.pack_into("<H", info, 4, P.T_CONTROL)
        struct.pack_into("<H", info, 6, self._next_seq())
        struct.pack_into(">I", info, 8, my_id)
        struct.pack_into(">I", info, 12, cid)
        struct.pack_into("<I", info, 0x10, P.T_CONNINFO)
        info[0x14] = 0x01
        info[0x15] = 0x00
        struct.pack_into("<H", info, 0x16, auth_seq)
        struct.pack_into("<H", info, 0x1A, token_request)
        struct.pack_into("<I", info, 0x1C, s.token)
        nm = self.radio_name.encode("ascii", "replace")[:31]
        info[0x40:0x40 + len(nm)] = nm
        struct.pack_into(">I", info, 0x74, P.AUDIO_RATE)
        struct.pack_into(">I", info, 0x78, P.AUDIO_RATE)
        struct.pack_into(">I", info, 0x7C, self.port + 1)
        struct.pack_into(">I", info, 0x80, self.port + 2)
        struct.pack_into(">I", info, 0x84, P.AUDIO_PACKET_SAMPLES)
        info[0x88] = 0x01
        self._send_ctrl(bytes(info), addr)

        # 0x50 长度：CI-V 端口（客户端在 0x42 取 BE u16）
        port_info = bytearray(0x50)
        struct.pack_into("<I", port_info, 0, 0x50)
        struct.pack_into("<H", port_info, 4, P.T_CONTROL)
        struct.pack_into("<H", port_info, 6, self._next_seq())
        struct.pack_into(">I", port_info, 8, my_id)
        struct.pack_into(">I", port_info, 12, cid)
        struct.pack_into("<I", port_info, 0x10, P.T_STATUS)
        port_info[0x14] = 0x01
        port_info[0x15] = 0x00
        struct.pack_into("<H", port_info, 0x16, auth_seq)
        struct.pack_into("<H", port_info, 0x1A, token_request)
        struct.pack_into("<I", port_info, 0x1C, s.token)
        struct.pack_into(">H", port_info, 0x42, self.port + 1)
        self._send_ctrl(bytes(port_info), addr)

    def _handle_conninfo(self, data: bytes, addr, s: ClientSession):
        if len(data) >= 0x84:
            civ_port = struct.unpack_from(">I", data, 0x7C)[0]
            audio_port = struct.unpack_from(">I", data, 0x80)[0]
            if 0 < audio_port < 65536:
                s.audio_addr = (addr[0], audio_port)
            if 0 < civ_port < 65536:
                s.civ_addr = (addr[0], civ_port)

    # ------------------------------------------------------------ CI-V 通道
    def _on_civ(self, data: bytes, addr, cid: int):
        my_id = P.make_my_id(self.port)
        if len(data) < 6:
            return
        ptype = struct.unpack_from("<H", data, 4)[0]
        if ptype == P.T_PING:
            if len(data) >= 0x11 and data[0x10] == 0x00:
                pkt = P.parse(data)
                self._send_civ(P.build_ping(pkt.seq if pkt else 0, my_id, cid, reply=True), addr)
            return
        if ptype == P.T_ARE_YOU_THERE:
            self._send_civ(P.build_control(P.T_ARE_YOU_READY, self._next_seq(), my_id, cid), addr)
            return
        if ptype == P.T_READY:
            return
        if len(data) > 0x15 and data[0x10] == P.T_CIV:
            s = self.sessions.get(addr)
            if s is None:
                s = self._session(addr, cid)
            s.civ_addr = addr
            payload = data[0x15:]
            # 去掉 FE FE <to> <from> ... FD，只把命令体交给后端
            start = payload.find(b"\xFE\xFE")
            if start < 0:
                return
            end = payload.find(b"\xFD", start + 2)
            if end < 0:
                return
            body = payload[start + 4:end] if end > start + 4 else b""
            if body:
                try:
                    self.backend.send(body)
                except Exception:
                    pass

    def _on_backend_raw(self, frame: bytes):
        """电台后端回送原始 CI-V 帧 -> 广播给所有已登录客户端。"""
        if not self._running:
            return
        data = P.build_civ(self._next_seq(), P.make_my_id(self.port), 0, self.civ_seq, frame)
        self.civ_seq = (self.civ_seq + 1) & 0xFFFF
        for s in list(self.sessions.values()):
            if s.civ_addr:
                self._send_civ(data, s.civ_addr)

    # ------------------------------------------------------------ 音频
    def _on_audio(self, data: bytes, addr, cid: int):
        pkt = P.parse(data)
        if pkt is None or len(data) <= 16:
            return
        s = self.sessions.get(addr)
        if s is not None:
            s.audio_addr = (addr[0], addr[1])
        if self.on_rx_audio and pkt.ptype in (P.T_AUDIO_TX, P.T_AUDIO):
            try:
                self.on_rx_audio(data[16:])
            except Exception:
                pass

    def push_audio(self, pcm: bytes):
        """把本机麦克风音频推送给所有客户端（线程安全）。"""
        if self._loop and self._loop.is_running() and self._audio_queue is not None:
            try:
                self._loop.call_soon_threadsafe(self._audio_queue.put_nowait, pcm)
            except Exception:
                pass

    async def _audio_pump(self):
        while self._running:
            try:
                pcm = await asyncio.wait_for(self._audio_queue.get(), 0.5)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                return
            data = P.build_audio(self._next_seq(), P.make_my_id(self.port), 0, pcm, P.T_AUDIO)
            for s in list(self.sessions.values()):
                if s.audio_addr:
                    if self.audio_udp is not None:
                        self.audio_udp.sendto(data, s.audio_addr)

    # ------------------------------------------------------------ 状态
    def client_count(self) -> int:
        return sum(1 for s in self.sessions.values() if s.logged_in)
