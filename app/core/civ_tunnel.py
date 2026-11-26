# -*- coding: utf-8 -*-
"""网络透传（原始 CI-V over TCP/UDP）。

用途与来源
----------
把"串口服务器 / 串口转网络"设备后面的 Icom 电台当成直连电台使用：
  * ser2net / ESP-Link / USR-TCP232 等「TCP Server 透明传输」；
  * 易舟 DTrac / ESP32-S3 固件（TCP 4532 原始 CI-V 透传）；
  * WizFi / ICOM 网络电台 之外的第三方网桥。

与「网络连接（Icom LAN）」的区别：
  * Icom LAN 是 Icom 自己的 UDP 协议（握手/登录/Token/端口协商）；
  * 本模块是**裸字节透传**：我们把 CI-V 帧原样写进 TCP/UDP，
    收到的字节原样当 CI-V 解析，没有握手与音频。

参考实现：OrbitLink（pc_upgrade/pc_protocols）的 TcpTransport/UdpTransport 与
IcomCivRadio 的透传路径；本文件是同一语义在 IcomRemote 里的 PyQt/线程版实现。
"""
from __future__ import annotations

import socket
import threading
import time
from typing import Callable, Dict, Optional

from . import civ
from .serial_link import SerialLink


class TunnelClosed(Exception):
    """连接被对端关闭 / 网络错误，需要重连。"""


class CivTunnelLink(SerialLink):
    """通过 TCP/UDP 透传 CI-V 字节的链路（接口与 SerialLink 完全一致）。"""

    def __init__(self, host: str, port: int = 4001, proto: str = "tcp",
                 radio_addr: int = 0x00, callbacks: Optional[Dict[str, Callable]] = None,
                 model=None, timeout: float = 3.0, reconnect: bool = True):
        super().__init__("", 0, radio_addr=radio_addr, callbacks=callbacks, model=model)
        self.host = str(host)
        self.port = int(port)
        self.proto = "udp" if str(proto).lower() == "udp" else "tcp"
        self.timeout = max(0.5, float(timeout))
        self.reconnect = bool(reconnect)
        self.sock: Optional[socket.socket] = None
        self._transport_ready = False
        self._connect_attempts = 0

    # ------------------------------------------------------------ 传输层
    def _open_transport(self) -> None:
        if self.proto == "udp":
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(self.timeout)
            s.connect((self.host, self.port))
            s.settimeout(0.02)
        else:
            s = socket.create_connection((self.host, self.port), timeout=self.timeout)
            s.settimeout(0.02)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except Exception:  # noqa: BLE001   UDP 或无权限时忽略
            pass
        self.sock = s
        self._transport_ready = True

    def _close_transport(self) -> None:
        self._transport_ready = False
        if self.sock is not None:
            try:
                self.sock.close()
            except Exception:  # noqa: BLE001
                pass
            self.sock = None

    def _transport_write(self, data: bytes) -> None:
        if self.sock is None:
            raise TunnelClosed("连接未建立")
        try:
            if self.proto == "udp":
                self.sock.send(data)
            else:
                self.sock.sendall(data)
        except OSError as exc:
            raise TunnelClosed("发送失败：%s" % exc) from exc

    def _transport_read(self, size: int) -> bytes:
        if self.sock is None:
            return b""
        try:
            return self.sock.recv(size)
        except socket.timeout:
            return b""
        except OSError as exc:
            raise TunnelClosed("接收失败：%s" % exc) from exc

    # ------------------------------------------------------------ 生命周期
    def start(self) -> bool:
        try:
            self._open_transport()
        except Exception as e:                                  # noqa: BLE001
            self._emit("on_status", "连接透传服务器失败 %s:%d — %s" % (self.host, self.port, e))
            return False
        # 透传链路同样用广播 19 00 识别型号/地址
        try:
            ident = self.detect_identity(0.8)
        except Exception:  # noqa: BLE001
            ident = None
        if ident is not None:
            name, addr = ident
            if addr:
                self.radio_addr = int(addr)
            self._emit("on_model", name or "", self.radio_addr)
            if name:
                self._emit("on_status", "已识别电台：%s（CI-V 0x%02X）" % (name, self.radio_addr))
        self._running = True
        self._thread = threading.Thread(target=self._run, name="IcomTunnel", daemon=True)
        self._thread.start()
        self._emit("on_connected", True)
        self._emit("on_status", "透传已连接 %s %s:%d" % (self.proto.upper(), self.host, self.port))
        return True

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.5)
        self._close_transport()
        self._emit("on_connected", False)

    # ------------------------------------------------------------ 收发循环（带重连）
    def _run(self):
        while self._running:
            try:
                self._run_once()
            except TunnelClosed as exc:
                self._emit("on_status", "透传连接断开：%s" % exc)
            except Exception as exc:                            # noqa: BLE001
                self._emit("on_status", "透传连接异常：%s" % exc)
            if not self._running or not self.reconnect:
                return
            if not self._reconnect():
                return

    def _reconnect(self) -> bool:
        """断线重连：1s/2s/3s… 最多等 30s，期间可被 stop() 打断。"""
        self._close_transport()
        delay = 0.0
        while self._running:
            delay = min(30.0, delay + 1.0)
            self._emit("on_status", "透传连接已断开，%.0f 秒后重连…" % delay)
            slept = 0.0
            while slept < delay and self._running:
                time.sleep(0.2)
                slept += 0.2
            if not self._running:
                return False
            try:
                self._open_transport()
            except Exception as exc:                            # noqa: BLE001
                self._emit("on_status", "重连失败：%s" % exc)
                continue
            self._emit("on_status", "透传已重连 %s %s:%d" % (self.proto.upper(), self.host, self.port))
            return True
        return False

    # ------------------------------------------------------------ 其它
    def stats(self):
        # 透传没有协议层心跳，RTT 由界面显示为“透传”
        return 0, 0.0
