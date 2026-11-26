# -*- coding: utf-8 -*-
"""协议栈单元测试：packets / civ / credentials / 标定。

运行：python -m unittest discover -s tests -v
"""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core import civ, packets as P


class TestPackets(unittest.TestCase):
    def test_control_header(self):
        pkt = P.build_control(P.T_ARE_YOU_THERE, 7, 0x1C350, 0xFFFFFFFF)
        self.assertEqual(len(pkt), 16)
        length, ptype, seq = struct.unpack_from("<IHH", pkt, 0)
        self.assertEqual((length, ptype, seq), (16, P.T_ARE_YOU_THERE, 7))
        my_id, remote_id = struct.unpack_from(">II", pkt, 8)
        self.assertEqual(my_id, 0x1C350)
        self.assertEqual(remote_id, 0xFFFFFFFF)

    def test_ping(self):
        req = P.build_ping(3, 0x10001, 0x10002, reply=False)
        self.assertEqual(len(req), 0x15)
        self.assertEqual(struct.unpack_from("<H", req, 4)[0], P.T_PING)
        self.assertEqual(req[0x10], 0x00)
        rep = P.build_ping(3, 0x10001, 0x10002, reply=True)
        self.assertEqual(rep[0x10], 0x01)

    def test_login_layout(self):
        pkt = P.build_login(1, 0x10001, 0x10002, "user", "pass", 0x1234, 0, "pc")
        self.assertEqual(len(pkt), 0x80)
        self.assertEqual(struct.unpack_from("<I", pkt, 0x10)[0], P.T_LOGIN)
        self.assertEqual(struct.unpack_from("<H", pkt, 0x1A)[0], 0x1234)
        self.assertEqual(pkt[0x14], 0x01)

    def test_token_layout(self):
        pkt = P.build_token(1, 0x10001, 0x10002, 2, 0x1234, 0xDEADBEEF, 1)
        self.assertEqual(len(pkt), 0x40)
        self.assertEqual(struct.unpack_from("<I", pkt, 0x10)[0], P.T_TOKEN)
        self.assertEqual(pkt[0x15], 2)
        self.assertEqual(struct.unpack_from("<I", pkt, 0x1C)[0], 0xDEADBEEF)

    def test_civ_packet(self):
        frame = b"\xfe\xfe\x94\xe0\x03\xfd"
        pkt = P.build_civ(5, 0x10001, 0x10002, 9, frame)
        self.assertEqual(len(pkt), 0x15 + len(frame))
        self.assertEqual(pkt[0x10], P.T_CIV)
        self.assertEqual(struct.unpack_from("<H", pkt, 0x11)[0], len(frame))
        self.assertEqual(pkt[0x15:], frame)

    def test_audio_packet(self):
        pcm = b"\x01\x02" * 480
        pkt = P.build_audio(1, 0x10001, 0x10002, pcm, P.T_AUDIO_TX)
        self.assertEqual(len(pkt), 16 + len(pcm))
        self.assertEqual(struct.unpack_from("<H", pkt, 4)[0], P.T_AUDIO_TX)
        self.assertEqual(pkt[16:], pcm)

    def test_parse(self):
        pkt = P.build_control(P.T_READY, 2, 0x10001, 0x10002)
        parsed = P.parse(pkt)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.ptype, P.T_READY)
        self.assertEqual(parsed.my_id, 0x10001)

    def test_credentials_roundtrip(self):
        for text in ("user", "pass", "bg8tgt", "abcdefghijklmnop"):
            enc = P.encode_credentials(text)
            self.assertEqual(len(enc), len(text))
            self.assertTrue(all(32 <= b < 127 for b in enc))
            self.assertEqual(P.decode_credentials(enc), text)


class TestCiv(unittest.TestCase):
    def test_bcd_roundtrip(self):
        for hz in (7_074_000, 14_074_000, 145_500_000, 1_296_000_000, 30_000):
            self.assertEqual(civ._from_bcd(civ._bcd(hz, 5)), hz)

    def test_set_frequency_frame(self):
        f = civ.cmd_set_frequency(0x94, 14_074_000)
        self.assertEqual(f[:5], bytes([0xFE, 0xFE, 0x94, 0xE0, 0x05]))
        self.assertEqual(f[-1], 0xFD)
        self.assertEqual(civ._from_bcd(f[5:10]), 14_074_000)

    def test_parse_frequency(self):
        f = civ.CivFrame(to=0xE0, frm=0x94, cmd=0x03, data=civ._bcd(7_074_000, 5))
        self.assertEqual(civ.parse_frame(f), ("frequency", 7_074_000))

    def test_parse_mode(self):
        f = civ.CivFrame(to=0xE0, frm=0x94, cmd=0x04, data=bytes([0x01, 0x02]))
        self.assertEqual(civ.parse_frame(f), ("mode", (0x01, 2)))

    def test_parse_meter(self):
        # IC-7100 等实机：高字节在前（大端）
        f = civ.CivFrame(to=0xE0, frm=0x94, cmd=0x15, data=bytes([0x02, 0x12, 0x34]))
        self.assertEqual(civ.parse_frame(f), ("meter", (0x02, 0x1234)))
        f2 = civ.CivFrame(to=0xE0, frm=0x94, cmd=0x15, data=bytes([0x13, 0x40, 0x00]))
        self.assertEqual(civ.parse_frame(f2), ("meter", (0x13, 0x4000)))
        # 小信号（弱台）必须读成小值，不能被当成 0xC800 而顶到满度
        f3 = civ.CivFrame(to=0xE0, frm=0x94, cmd=0x15, data=bytes([0x02, 0x00, 0xC8]))
        self.assertEqual(civ.parse_frame(f3), ("meter", (0x02, 0x00C8)))
        f4 = civ.CivFrame(to=0xE0, frm=0x94, cmd=0x15, data=bytes([0x02, 0x3F, 0xFF]))
        self.assertEqual(civ.parse_frame(f4), ("meter", (0x02, 0x3FFF)))

    def test_parse_ptt(self):
        f = civ.CivFrame(to=0xE0, frm=0x94, cmd=0x1C, data=bytes([0x00, 0x01]))
        self.assertEqual(civ.parse_frame(f), ("ptt", True))

    def test_parse_model(self):
        f = civ.CivFrame(to=0xE0, frm=0x94, cmd=0x19, data=bytes([0x00, 0x94, 0x00]))
        self.assertEqual(civ.parse_frame(f), ("model", (0x94, 0x94, 0x00)))

    def test_parser_multiframe(self):
        p = civ.CivParser()
        s1 = civ.cmd_set_frequency(0x94, 1_234_000)
        s2 = civ.cmd_set_mode(0x94, 0x01, 1)
        frames = p.feed(s1 + s2)
        self.assertEqual(len(frames), 2)
        self.assertEqual(frames[0].cmd, 0x05)
        self.assertEqual(frames[1].cmd, 0x06)

    def test_parser_partial(self):
        p = civ.CivParser()
        f = civ.cmd_set_mode(0x94, 0x05, 3)
        self.assertEqual(p.feed(f[:4]), [])
        frames = p.feed(f[4:])
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].data, bytes([0x05, 3]))

    def test_meter_percent(self):
        scale = [0, 193, 728, 2366, 4187, 6189, 8192, 10922, 13653, 16383]
        self.assertAlmostEqual(civ.meter_percent(scale, 0), 0.0)
        self.assertAlmostEqual(civ.meter_percent(scale, 16383), 1.0)
        mid = civ.meter_percent(scale, 8192)
        self.assertTrue(0.5 < mid < 0.95)

    def test_scope_amplitudes(self):
        payload = bytes([0x27, 0x00, 0x01, 0x00, 0x02]) + bytes(range(50))
        amps = civ.scope_amplitudes(payload)
        self.assertEqual(len(amps), 50)


class TestNewCommands(unittest.TestCase):
    """新增命令：双频、表头、CW、键控、天调、滤波、电平。"""

    def test_meter_commands(self):
        for kind, sub in (("S", 0x02), ("PO", 0x11), ("SWR", 0x12), ("ALC", 0x13), ("COMP", 0x14)):
            f = civ.cmd_read_meter(0x94, kind)
            self.assertEqual(f[:5], bytes([0xFE, 0xFE, 0x94, 0xE0, 0x15]))
            self.assertEqual(f[5], sub)

    def test_vfo_commands(self):
        self.assertEqual(civ.cmd_select_vfo(0x94, "A")[4:6], bytes([0x07, 0xD0]))
        self.assertEqual(civ.cmd_select_vfo(0x94, "B")[4:6], bytes([0x07, 0xD1]))
        self.assertEqual(civ.cmd_dual_watch(0x94, True)[4:6], bytes([0x07, 0xC1]))
        self.assertEqual(civ.cmd_dual_watch(0x94, False)[4:6], bytes([0x07, 0xC0]))
        self.assertEqual(civ.cmd_swap_vfo(0x94)[4:6], bytes([0x07, 0xB0]))

    def test_cw(self):
        f = civ.cmd_send_cw(0x94, "cq test")
        self.assertEqual(f[4], 0x17)
        self.assertEqual(f[5:-1], b"CQ TEST")
        self.assertEqual(len(civ.cmd_send_cw(0x94, "A" * 60)[5:-1]), 30)
        self.assertEqual(civ.cmd_send_cw(0x94, "中文AB")[5:-1], b"AB")

    def test_keyer_and_break_in(self):
        f = civ.cmd_set_keyer_speed(0x94, 25)
        self.assertEqual(f[4], 0x14)
        self.assertEqual(f[5], 0x0C)
        self.assertEqual(civ._from_bcd(f[6:8]), 25)
        self.assertEqual(civ.cmd_set_break_in(0x94, True)[4:6], bytes([0x16, 0x47]))

    def test_tuner_and_antenna(self):
        self.assertEqual(civ.cmd_set_tuner(0x94, 2)[4:6], bytes([0x1C, 0x01]))
        f = civ.cmd_set_antenna(0x94, 2)
        self.assertEqual(f[4], 0x12)
        self.assertEqual(f[5], 2)

    def test_filter_and_levels(self):
        self.assertEqual(civ.cmd_set_filter_width(0x94, True)[4:6], bytes([0x1A, 0x03]))
        self.assertEqual(civ.cmd_set_nb_level(0x94, 7)[4:6], bytes([0x14, 0x12]))
        self.assertEqual(civ.cmd_set_nr_level(0x94, 9)[4:6], bytes([0x14, 0x06]))
        self.assertEqual(civ.cmd_set_monitor(0x94, True)[4:6], bytes([0x16, 0x45]))
        self.assertEqual(civ.cmd_set_vox(0x94, True)[4:6], bytes([0x16, 0x46]))
        self.assertEqual(civ.cmd_set_compressor(0x94, True)[4:6], bytes([0x16, 0x44]))
        self.assertEqual(civ.cmd_set_apf(0x94, True)[4:6], bytes([0x16, 0x32]))
        self.assertEqual(civ.cmd_set_pbt(0x94, True, 128)[4:6], bytes([0x14, 0x07]))

    def test_split_read(self):
        f = civ.cmd_read_split(0x94)
        self.assertEqual(f[:5], bytes([0xFE, 0xFE, 0x94, 0xE0, 0x0F]))
        self.assertEqual(f[-1], 0xFD)


class TestModelCapabilities(unittest.TestCase):
    def test_capability_map(self):
        from app.core.models import ModelDatabase, bands_for
        db = ModelDatabase()
        spec = db.get("IC-7300")
        self.assertIsNotNone(spec)
        self.assertEqual(spec.civ_addr, 0x94)
        self.assertTrue(spec.supports(35))
        self.assertFalse(spec.supports(1000))
        self.assertIn("S", spec.meter_kinds())
        bands = [b[0] for b in bands_for(spec)]
        self.assertIn("20m", bands)
        self.assertNotIn("23cm", bands)

    def test_default_baud(self):
        from app.core.models import ModelDatabase
        db = ModelDatabase()
        self.assertEqual(db.get("IC-7300").default_baud(), 115200)
        self.assertEqual(db.get("IC-9100").default_baud(), 19200)


class TestSimulatorDual(unittest.TestCase):
    def test_vfo_and_meters(self):
        from app.core.simulator import SimRadio
        r = SimRadio()
        frames = []
        r.attach(frames.append)
        parser = civ.CivParser()

        def run(body):
            del frames[:]
            r.send(body)
            out = []
            for raw in frames:
                out.extend(parser.feed(raw))
            return [civ.parse_frame(f) for f in out]

        run(bytes([0x07, 0xD1]))
        res = run(bytes([0x03]))
        self.assertEqual(res[-1][0], "frequency")
        self.assertEqual(res[-1][1], 14_074_000)
        run(bytes([0x07, 0xD0]))
        res = run(bytes([0x03]))
        self.assertEqual(res[-1][1], 7_074_000)
        res = run(bytes([0x15, 0x02]))
        self.assertEqual(res[-1][0], "meter")
        self.assertEqual(res[-1][1][0], 0x02)
        res = run(bytes([0x0F]))
        self.assertEqual(res[-1][0], "split")


if __name__ == "__main__":
    unittest.main()
