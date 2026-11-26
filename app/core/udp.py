# -*- coding: utf-8 -*-
"""跨 Python 版本的 UDP 端点封装。

原因：Windows 上 Python 3.8–3.10 默认 ProactorEventLoop 不支持
loop.sock_recvfrom()，而 SelectorEventLoop 在部分版本上同样缺失该方法。
这里统一用 asyncio DatagramProtocol（3.4+ 全平台可用）实现收包队列，
发包仍走 transport.sendto()。
"""
from __future__ import annotations

import asyncio
import socket
from typing import Optional, Tuple

Addr = Tuple[str, int]


class _Protocol(asyncio.DatagramProtocol):
    def __init__(self):
        self.queue: "asyncio.Queue[Tuple[bytes, Addr]]" = asyncio.Queue(maxsize=2048)

    def datagram_received(self, data: bytes, addr: Addr) -> None:
        if self.queue.full():
            try:
                self.queue.get_nowait()
            except Exception:
                pass
        try:
            self.queue.put_nowait((data, addr))
        except Exception:
            pass

    def error_received(self, exc: Exception) -> None:      # 网络抖动/ICMP 不可达时忽略
        pass

    def connection_lost(self, exc) -> None:
        pass


class UdpEndpoint:
    """一个已绑定的 UDP 端点：sendto() 发包，recv() 异步收包。"""

    def __init__(self, transport, proto: _Protocol, sock: socket.socket):
        self.transport = transport
        self.proto = proto
        self.sock = sock

    @property
    def local_port(self) -> int:
        try:
            return self.sock.getsockname()[1]
        except Exception:
            return 0

    def sendto(self, data: bytes, addr: Optional[Addr] = None) -> None:
        try:
            if addr is None:
                self.transport.sendto(data)
            else:
                self.transport.sendto(data, addr)
        except Exception:
            pass

    async def recv(self) -> Tuple[bytes, Addr]:
        return await self.proto.queue.get()

    def close(self) -> None:
        try:
            self.transport.close()
        except Exception:
            pass


async def open_udp(bind: Addr = ("0.0.0.0", 0)) -> UdpEndpoint:
    """建一个绑定了本地端口的 UDP 端点。"""
    loop = asyncio.get_event_loop()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(bind)
    sock.setblocking(False)
    transport, proto = await loop.create_datagram_endpoint(_Protocol, sock=sock)
    return UdpEndpoint(transport, proto, sock)
