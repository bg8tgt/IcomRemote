# -*- coding: utf-8 -*-
"""现代 Icom 型号注册表 / 19 00 自动识别 / 串口自动波特率 测试。

约束：不连接真实电台、不打开真实串口 —— 全部用假 serial 或 monkeypatch。
运行：python -m unittest discover -s tests -v
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.core import civ, icom_models  # noqa: E402
from app.core import serial_link as serial_mod  # noqa: E402
from app.core.serial_link import AUTO_BAUD_RATES, SerialLink  # noqa: E402


def _model_reply(addr, code):
    """构造 19 00 回帧：FE FE E0 <addr> 19 00 <code> 00 FD"""
    return bytes([0xFE, 0xFE, 0xE0, addr & 0xFF, 0x19, 0x00, code & 0xFF, 0x00, 0xFD])


class FakeSerial:
    """最小假串口：记录写入、按脚本回读。"""

    script = []          # 类级默认脚本（每项为一次 read 返回的 bytes）
    instances = []

    def __init__(self, port=None, baudrate=19200, timeout=0.05, write_timeout=0.5, **_kw):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.write_timeout = write_timeout
        self.written = []
        self.closed = False
        self._chunks = list(FakeSerial.script)
        FakeSerial.instances.append(self)

    # ---- pyserial 常用接口 ----
    def write(self, data):
        self.written.append(bytes(data))
        return len(data)

    def flush(self):
        pass

    def read(self, _size=1):
        if self._chunks:
            return self._chunks.pop(0)
        return b""

    def reset_input_buffer(self):
        pass

    def reset_output_buffer(self):
        pass

    def close(self):
        self.closed = True

    @property
    def is_open(self):
        return not self.closed


class FakeLink:
    """替换 radio 模块里的 SerialLink，避免真实串口。"""

    probe_results = {}
    probe_calls = []
    created = []

    def __init__(self, port, baud, radio_addr=0x94, callbacks=None, model=None):
        self.port = port
        self.baud = int(baud)
        self.radio_addr = int(radio_addr)
        self.cb = callbacks or {}
        self.model = model
        self.started = False
        FakeLink.created.append(self)

    @staticmethod
    def probe_port(port, baud, timeout=0.5):
        FakeLink.probe_calls.append((str(port), int(baud)))
        return FakeLink.probe_results.get(int(baud))

    def start(self):
        self.started = True
        return True

    def stop(self):
        pass


class TestRegistry(unittest.TestCase):
    """注册表字段：地址 / 机型码 / 波特率 / VFO / 亚音 / 频谱 / 频率范围。"""

    def test_modern_models(self):
        cases = [
            ("IC-705", 0xA4, 0xA4, 115200, "ic705"),
            ("IC-9700", 0xA2, 0xA2, 115200, "main_sub"),
            ("IC-7610", 0x98, 0x98, 115200, "main_sub"),
            ("IC-7300", 0x94, 0x94, 115200, "single"),
            ("IC-7100", 0x88, 0x88, 19200, "ic7100"),
            ("IC-9100", 0x7C, 0x7C, 19200, "main_sub"),
            ("IC-905", 0xAC, 0xAC, 115200, "main_sub"),
            ("ID-52", 0xA6, 0xA6, 19200, "single"),
        ]
        for name, addr, code, baud, vfo in cases:
            m = icom_models.get_model(name)
            self.assertIsNotNone(m, name)
            self.assertEqual(m.civ_addr, addr, name)
            self.assertEqual(m.model_code, code, name)
            self.assertEqual(m.baud, baud, name)
            self.assertEqual(m.vfo_style, vfo, name)
            self.assertEqual(m.default_baud(), baud, name)
            self.assertEqual(m.baud_options[0], baud, name)

    def test_legacy_models_and_scope(self):
        expected = {
            "IC-7000": 0x70, "IC-7200": 0x76, "IC-7410": 0x80, "IC-7600": 0x7A,
            "IC-7700": 0x74, "IC-7800": 0x6A, "IC-7851": 0x8E, "IC-7850": 0x8E,
            "IC-756PRO3": 0x6E,
        }
        for name, addr in expected.items():
            m = icom_models.get_model(name)
            self.assertIsNotNone(m, name)
            self.assertEqual(m.civ_addr, addr, name)
        for name in ("IC-7850", "IC-7851", "IC-7300", "IC-7610", "IC-9700", "IC-705", "IC-905"):
            self.assertTrue(icom_models.get_model(name).scope_spans, name)
        for name in ("IC-7100", "IC-9100", "ID-52", "IC-7200"):
            self.assertFalse(icom_models.get_model(name).scope_spans, name)

    def test_ic7100_tone_style(self):
        m = icom_models.get_model("IC-7100")
        self.assertEqual(m.tone_style, "1b03")
        self.assertEqual(m.vfo_style, "ic7100")
        self.assertEqual(icom_models.get_model("IC-7300").tone_style, "legacy")

    def test_lan_capable(self):
        for name in ("IC-705", "IC-9700", "IC-7610", "IC-905"):
            self.assertTrue(icom_models.get_model(name).lan_capable, name)
        for name in ("IC-7300", "IC-7100", "ID-52"):
            self.assertFalse(icom_models.get_model(name).lan_capable, name)

    def test_frequency_range(self):
        self.assertLessEqual(icom_models.get_model("IC-9700").freq_min, 144_000_000)
        self.assertGreaterEqual(icom_models.get_model("IC-9700").freq_max, 1_240_000_000)
        self.assertGreaterEqual(icom_models.get_model("IC-7300").freq_max, 50_000_000)
        self.assertLess(icom_models.get_model("ID-52").freq_max, 500_000_000)

    def test_all_models_unique_and_count(self):
        models = icom_models.all_models()
        self.assertGreaterEqual(len(models), 17)
        names = [m.name for m in models]
        self.assertEqual(len(names), len(set(names)))

    def test_default_baud(self):
        self.assertEqual(icom_models.default_baud("IC-705"), 115200)
        self.assertEqual(icom_models.default_baud("IC-7100"), 19200)
        self.assertEqual(icom_models.default_baud("不存在的型号"), 19200)


class TestGuess(unittest.TestCase):
    def test_from_code(self):
        self.assertEqual(icom_models.guess_model_from_code(0xA4), "IC-705")
        self.assertEqual(icom_models.guess_model_from_code(0xA2), "IC-9700")
        self.assertEqual(icom_models.guess_model_from_code("0x98"), "IC-7610")
        self.assertEqual(icom_models.guess_model_from_code("0x88"), "IC-7100")
        self.assertEqual(icom_models.guess_model_from_code("164"), "IC-705")   # 十进制 164 = 0xA4
        self.assertEqual(icom_models.guess_model_from_code(0x6E), "IC-756PRO3")
        self.assertIsNone(icom_models.guess_model_from_code(0x01))
        self.assertIsNone(icom_models.guess_model_from_code(None))
        self.assertIsNone(icom_models.guess_model_from_code("zz"))

    def test_from_name(self):
        self.assertEqual(icom_models.guess_model_from_name("IC-9700"), "IC-9700")
        self.assertEqual(icom_models.guess_model_from_name("Icom IC-705 (Ver1.20)"), "IC-705")
        self.assertEqual(icom_models.guess_model_from_name("icom ic-7100"), "IC-7100")
        self.assertEqual(icom_models.guess_model_from_name("IC-7851"), "IC-7851")
        self.assertEqual(icom_models.guess_model_from_name("ic 905"), "IC-905")
        self.assertIsNone(icom_models.guess_model_from_name(""))
        self.assertIsNone(icom_models.guess_model_from_name("unknown radio"))

    def test_model_code_table_matches_registry(self):
        self.assertEqual(civ.MODEL_CODES.get(0xA4), "IC-705")
        self.assertEqual(civ.MODEL_CODES.get(0xA2), "IC-9700")
        self.assertEqual(civ.MODEL_CODES.get(0xA6), "ID-52")
        self.assertEqual(civ.MODEL_CODES.get(0x8E), "IC-7850")


class TestModelDatabase(unittest.TestCase):
    """models.py 应把注册表里没有 ini 的现代型号并入数据库。"""

    @classmethod
    def setUpClass(cls):
        from app.core.models import ModelDatabase, bands_for
        cls.db = ModelDatabase()
        cls.bands_for = staticmethod(bands_for)

    def test_modern_models_present(self):
        for name in ("IC-705", "IC-9700", "IC-905", "ID-52", "IC-7851"):
            self.assertIsNotNone(self.db.get(name), name)

    def test_fields_overridden(self):
        spec = self.db.get("IC-705")
        self.assertEqual(spec.civ_addr, 0xA4)
        self.assertEqual(spec.baud_options[0], 115200)
        self.assertTrue(spec.scope_spans)
        self.assertEqual(spec.freq_max, 470_000_000)
        self.assertIn("S", spec.meter_kinds())
        spec = self.db.get("IC-9700")
        self.assertEqual(spec.civ_addr, 0xA2)
        self.assertEqual(spec.radio_type, 1)          # MAIN/SUB
        spec = self.db.get("ID-52")
        self.assertEqual(spec.civ_addr, 0xA6)
        self.assertEqual(spec.radio_type, 2)          # 单接收 + 分频

    def test_band_buttons(self):
        names = [b[0] for b in self.bands_for(self.db.get("IC-9700"))]
        self.assertIn("2m", names)
        self.assertIn("70cm", names)
        self.assertIn("23cm", names)
        self.assertNotIn("160m", names)
        names = [b[0] for b in self.bands_for(self.db.get("ID-52"))]
        self.assertIn("2m", names)
        self.assertIn("70cm", names)

    def test_keys_unique(self):
        keys = self.db.keys()
        self.assertEqual(len(keys), len(set(keys)))
        self.assertGreaterEqual(len(keys), 23)   # 纯内置型号库（不依赖原厂 ini）


class TestDetectIdentity(unittest.TestCase):
    def setUp(self):
        FakeSerial.script = []
        FakeSerial.instances = []

    def test_detect_identity_ok(self):
        fake = FakeSerial()
        fake._chunks = [_model_reply(0xA2, 0xA2)]
        link = SerialLink("COM_TEST", 115200, 0x94)
        link.ser = fake
        result = link.detect_identity(0.2)
        self.assertEqual(result, ("IC-9700", 0xA2))
        self.assertEqual(fake.written[0], b"\xFE\xFE\x00\xE0\x19\x00\xFD")
        self.assertEqual(civ.MODEL_CODES.get(0xA2), "IC-9700")

    def test_detect_identity_unknown_code(self):
        fake = FakeSerial()
        fake._chunks = [_model_reply(0x99, 0x99)]
        link = SerialLink("COM_TEST", 19200)
        link.ser = fake
        self.assertEqual(link.detect_identity(0.2), ("", 0x99))

    def test_detect_identity_no_reply(self):
        fake = FakeSerial()
        link = SerialLink("COM_TEST", 19200)
        link.ser = fake
        self.assertIsNone(link.detect_identity(0.1))

    def test_detect_identity_without_serial(self):
        link = SerialLink("COM_TEST", 19200)
        self.assertIsNone(link.detect_identity(0.05))


class TestProbePort(unittest.TestCase):
    def setUp(self):
        self._orig_serial = serial_mod.serial.Serial
        FakeSerial.script = []
        FakeSerial.instances = []

    def tearDown(self):
        serial_mod.serial.Serial = self._orig_serial

    def test_probe_success_closes_port(self):
        serial_mod.serial.Serial = FakeSerial
        FakeSerial.script = [_model_reply(0xA4, 0xA4)]
        result = SerialLink.probe_port("COM_TEST", 115200)
        self.assertEqual(result, ("IC-705", 0xA4))
        self.assertTrue(FakeSerial.instances)
        self.assertTrue(FakeSerial.instances[0].closed)

    def test_probe_no_reply_closes_port(self):
        serial_mod.serial.Serial = FakeSerial
        FakeSerial.script = []
        self.assertIsNone(SerialLink.probe_port("COM_TEST", 19200))
        self.assertTrue(FakeSerial.instances)
        self.assertTrue(FakeSerial.instances[0].closed)

    def test_probe_open_failure(self):
        class BoomSerial(object):
            def __init__(self, *a, **kw):
                raise OSError("Access is denied")

        serial_mod.serial.Serial = BoomSerial
        self.assertIsNone(SerialLink.probe_port("COM_DENIED", 115200))


class TestAutoBaudScan(unittest.TestCase):
    """RadioController.open_serial(baud=0) 用假 SerialLink 验证扫描顺序。"""

    @classmethod
    def setUpClass(cls):
        from app.core import radio as radio_mod
        cls.radio_mod = radio_mod
        cls._orig_link = radio_mod.SerialLink
        radio_mod.SerialLink = FakeLink
        cls.db_mod = __import__("app.core.models", fromlist=["ModelDatabase"])
        cls.statuses = []

    @classmethod
    def tearDownClass(cls):
        cls.radio_mod.SerialLink = cls._orig_link

    def setUp(self):
        FakeLink.probe_results = {}
        FakeLink.probe_calls = []
        FakeLink.created = []
        del self.statuses[:]

    def _controller(self):
        ctrl = self.radio_mod.RadioController(self.db_mod.ModelDatabase())
        ctrl.statusChanged.connect(self.statuses.append)
        return ctrl

    def test_scan_finds_model_and_baud(self):
        FakeLink.probe_results = {19200: ("IC-7100", 0x88)}
        ctrl = self._controller()
        try:
            self.assertTrue(ctrl.open_serial("COM_TEST"))
        finally:
            ctrl.close()
        self.assertEqual([b for _p, b in FakeLink.probe_calls], [115200, 19200])
        self.assertEqual(FakeLink.created[0].baud, 19200)
        self.assertEqual(FakeLink.created[0].radio_addr, 0x88)
        self.assertEqual(ctrl.model.key, "IC-7100")
        self.assertEqual(ctrl.last_detected, ("IC-7100", 0x88))
        self.assertTrue(any("自动识别" in s for s in self.statuses))

    def test_scan_falls_back_to_19200(self):
        ctrl = self._controller()
        try:
            self.assertTrue(ctrl.open_serial("COM_TEST"))
        finally:
            ctrl.close()
        self.assertEqual(len(FakeLink.probe_calls), len(AUTO_BAUD_RATES))
        self.assertEqual(FakeLink.created[0].baud, 19200)
        self.assertTrue(any("未识别到电台" in s and "19200" in s for s in self.statuses))
        self.assertEqual(ctrl.model.key, "IC-7300")

    def test_manual_baud_no_scan(self):
        ctrl = self._controller()
        try:
            self.assertTrue(ctrl.open_serial("COM_TEST", 115200))
        finally:
            ctrl.close()
        self.assertEqual(FakeLink.probe_calls, [])
        self.assertEqual(FakeLink.created[0].baud, 115200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
