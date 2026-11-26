# -*- coding: utf-8 -*-
"""网络透传（原始 CI-V over TCP/UDP）测试。

用一个内存里的 CI-V 服务端（复用 SimRadio）验证：
  * TCP / UDP 透传能收到频率、模式、S 表；
  * 透传下 19 00 自动识别型号与 CI-V 地址；
  * IC-7100 的型号风格（VFO 07 00/01、模式 06 单字节）确实按风格发送。
"""
import os
import socket
import sys
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.core import civ  # noqa: E402
from app.core.civ_tunnel import CivTunnelLink  # noqa: E402
from app.core.simulator import SimRadio  # noqa: E402


class CivServer:
    """极简 CI-V 服务端：把收到的字节喂给 SimRadio，把回帧发回去。"""

    def __init__(self, proto="tcp", addr=0x94):
        self.radio = SimRadio(addr=addr)
        self.proto = proto
        self.parser = civ.CivParser()
        self.seen = bytearray()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM if proto == "udp" else socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        if proto == "tcp":
            self.sock.listen(1)
        self._running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _handle(self, data, send):
        self.seen.extend(data)
        for f in self.parser.feed(data):
            self.radio.send(bytes([f.cmd]) + f.data)

    def _run(self):
        if self.proto == "udp":
            self.radio.attach(lambda frame, _p=self.port: None)  # 占位，真正发送在下面
            self.radio._raw_listeners.clear()
            while self._running:
                try:
                    data, addr = self.sock.recvfrom(1024)
                except OSError:
                    return
                if not data:
                    continue
                self.seen.extend(data)
                for f in self.parser.feed(data):
                    out = []
                    self.radio.attach(out.append)
                    self.radio.send(bytes([f.cmd]) + f.data)
                    self.radio.detach(out.append)
                    for frame in out:
                        try:
                            self.sock.sendto(frame, addr)
                        except OSError:
                            pass
            return
        conn = None
        while self._running:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            conn.settimeout(0.05)
            buf_parser = civ.CivParser()
            while self._running:
                try:
                    data = conn.recv(1024)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not data:
                    break
                self.seen.extend(data)
                for f in buf_parser.feed(data):
                    out = []
                    self.radio.attach(out.append)
                    self.radio.send(bytes([f.cmd]) + f.data)
                    self.radio.detach(out.append)
                    for frame in out:
                        try:
                            conn.sendall(frame)
                        except OSError:
                            break
            try:
                conn.close()
            except Exception:
                pass

    def stop(self):
        self._running = False
        try:
            self.sock.close()
        except Exception:
            pass


class TestTunnel(unittest.TestCase):
    def _run_link(self, proto, model_name=None, expect_quirk=False):
        srv = CivServer(proto=proto)
        events = {"freq": [], "mode": [], "meter": [], "model": []}
        link = CivTunnelLink("127.0.0.1", srv.port, proto, radio_addr=0x00,
                             callbacks={
                                 "on_status": lambda m: None,
                                 "on_connected": lambda ok: None,
                                 "on_frequency": lambda hz: events["freq"].append(hz),
                                 "on_mode": lambda n, f: events["mode"].append((n, f)),
                                 "on_meter": lambda k, v: events["meter"].append((k, v)),
                                 "on_model": lambda n, a: events["model"].append((n, a)),
                             })
        try:
            self.assertTrue(link.start(), "透传连接失败")
            deadline = time.time() + 8
            while time.time() < deadline:
                if events["freq"] and events["mode"] and events["model"]:
                    break
                time.sleep(0.1)
            self.assertTrue(events["freq"], "没有收到频率")
            self.assertTrue(events["mode"], "没有收到模式")
            self.assertTrue(events["model"], "没有识别到型号")
            # 发一条设置频率，确认上行也通
            link.set_frequency(14_200_000)
            time.sleep(0.8)
            self.assertEqual(srv.radio.main_freq, 14_200_000)
            return events, srv, link
        finally:
            try:
                link.stop()
            except Exception:
                pass
            srv.stop()

    def test_tcp(self):
        events, srv, _link = self._run_link("tcp")
        self.assertIn((0x94, 0x94), [(e[1], e[1]) for e in events["model"]])

    def test_udp(self):
        events, srv, _link = self._run_link("udp")
        self.assertTrue(events["meter"])

    def test_ic7100_vfo_and_mode_style(self):
        """IC-7100：VFO 选择用 07 00/01，模式用 06 单字节。"""
        srv = CivServer(proto="tcp", addr=0x88)
        link = CivTunnelLink("127.0.0.1", srv.port, "tcp", radio_addr=0x88,
                             callbacks={"on_status": lambda m: None,
                                        "on_connected": lambda ok: None,
                                        "on_frequency": lambda hz: None,
                                        "on_mode": lambda n, f: None,
                                        "on_model": lambda n, a: None})
        try:
            self.assertTrue(link.start())
            time.sleep(0.6)
            srv.seen.clear()
            link.select_vfo("B")
            link.set_mode("USB", 2)
            time.sleep(1.0)
            raw = bytes(srv.seen)
            self.assertIn(bytes([0xFE, 0xFE, 0x88, 0xE0, 0x07, 0x01, 0xFD]), raw, "IC-7100 应为 07 01")
            self.assertIn(bytes([0xFE, 0xFE, 0x88, 0xE0, 0x06, 0x01, 0xFD]), raw, "IC-7100 模式应为单字节")
        finally:
            link.stop()
            srv.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
