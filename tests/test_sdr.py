# -*- coding: utf-8 -*-
"""SDR 低频频段（540 kHz）测试：rtl_tcp 命令、上变频偏移、直接采样、FFT 映射。"""
import math
import os
import socket
import struct
import sys
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.core.sdr import FFT_N, OUT_BINS, RtlTcpDevice, spectrum_from_iq  # noqa: E402


class FakeRtlTcp:
    """最小 rtl_tcp 服务端：记录命令，回送 12 字节头 + 连续 IQ。"""

    def __init__(self, tone_hz: float = 5000.0, rate: int = 2_400_000):
        self.tone = float(tone_hz)
        self.rate = rate
        self.commands = []
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.sock.listen(1)
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        conn, _ = self.sock.accept()
        conn.sendall(b"RTL0" + b"\x00\x00\x00\x00" + b"\x00\x00\x00\x00")
        phase = 0.0
        while self.running:
            try:
                conn.settimeout(0.05)
                data = conn.recv(1024)
                if data:
                    self._buf = getattr(self, "_buf", b"") + data
                    i = 0
                    while i + 5 <= len(self._buf):
                        cmd = self._buf[i]
                        val = struct.unpack(">I", self._buf[i + 1:i + 5])[0]
                        self.commands.append((cmd, val))
                        i += 5
                    self._buf = self._buf[i:]
            except socket.timeout:
                pass
            except OSError:
                break
            buf = bytearray()
            for _ in range(FFT_N):
                phase += 2 * math.pi * self.tone / self.rate
                buf += bytes([int(127.5 + 100 * math.cos(phase)), int(127.5 + 100 * math.sin(phase))])
            try:
                conn.sendall(bytes(buf))
            except OSError:
                break

    def stop(self):
        self.running = False
        try:
            self.sock.close()
        except Exception:
            pass


class TestSdrLowFrequency(unittest.TestCase):
    def test_540k_upconverter_and_direct_sampling_commands(self):
        srv = FakeRtlTcp()
        time.sleep(0.2)
        dev = RtlTcpDevice("127.0.0.1", srv.port, 2_400_000, 540_000,
                           rf_offset_hz=125_000_000, direct_sampling=2, ppm=5)
        dev.start()
        time.sleep(0.3)
        sp = None
        t0 = time.time()
        while time.time() - t0 < 3 and sp is None:
            sp = dev.read_spectrum()
        dev.stop()
        srv.stop()
        cmds = dict(srv.commands)
        # 上变频：实际调谐 = 125.54 MHz
        self.assertEqual(cmds.get(0x01), 125_540_000, "tuner freq 应为 125.54 MHz")
        self.assertEqual(cmds.get(0x09), 2, "应设置直接采样 Q")
        self.assertEqual(cmds.get(0x05), 5, "应设置 ppm 校正")
        self.assertIsNotNone(sp)
        self.assertEqual(len(sp), OUT_BINS)

    def test_540k_fft_bin_mapping(self):
        # 540 kHz 中心、2.4 MS/s：+5 kHz 音调应落在中心附近若干 bin（OUT_BINS=256，步进 4）
        rate = 2_400_000
        tone = 5000.0
        iq = [complex(math.cos(2 * math.pi * tone * i / rate),
                      math.sin(2 * math.pi * tone * i / rate)) for i in range(FFT_N)]
        sp = spectrum_from_iq(iq)
        idx = sp.index(max(sp))
        expected = 128 + round(tone / (rate / FFT_N) / 4)
        self.assertLessEqual(abs(idx - expected), 2, "峰值 bin=%d 期望≈%d" % (idx, expected))
        self.assertGreater(max(sp), 80)

    def test_no_offset_plain_frequency(self):
        srv = FakeRtlTcp()
        time.sleep(0.2)
        dev = RtlTcpDevice("127.0.0.1", srv.port, 2_400_000, 7_074_000)
        dev.start()
        time.sleep(0.2)
        dev.stop()
        srv.stop()
        cmds = dict(srv.commands)
        self.assertEqual(cmds.get(0x01), 7_074_000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
