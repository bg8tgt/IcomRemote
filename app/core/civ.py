# -*- coding: utf-8 -*-
"""Icom CI-V 协议编解码。

CI-V 帧格式（串口/USB 与 LAN 透传一致）：
    FE FE <电台地址> <控制器地址> <命令> [子命令] [数据...] FD
本模块只做"字节 <-> 语义"的转换，不含传输层。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

PREAMBLE = 0xFE
EOM = 0xFD
CONTROLLER_ADDR = 0xE0

# 模式码（CI-V 06 命令）
CIV_MODE_NAMES = {
    0x00: "LSB",
    0x01: "USB",
    0x02: "AM",
    0x03: "CW",
    0x04: "RTTY",
    0x05: "FM",
    0x06: "WFM",
    0x07: "CW-R",
    0x08: "RTTY-R",
    0x11: "PSK",
    0x12: "PSK-R",
    0x17: "DV",
}
CIV_MODE_CODES = {v: k for k, v in CIV_MODE_NAMES.items()}
# ICOM 网络电台协议 对 SSB 的固定映射：SSB 模式下 TX=LSB / RX=USB（见协议说明）
MODE_ALIASES = {"SSB": "USB", "SSB-D": "USB", "D-STAR": "DV"}
FILTER_NAMES = {1: "FIL1", 2: "FIL2", 3: "FIL3"}


def _bcd(value: int, nbytes: int) -> bytes:
    """频率：低位在前，每字节两位 BCD。"""
    out = bytearray()
    for _ in range(nbytes):
        lo = value % 10
        value //= 10
        hi = value % 10
        value //= 10
        out.append((hi << 4) | lo)
    return bytes(out)


def _from_bcd(data: bytes) -> int:
    value = 0
    for i, b in enumerate(data):
        value += (b & 0x0F) * (10 ** (i * 2))
        value += ((b >> 4) & 0x0F) * (10 ** (i * 2 + 1))
    return value


def frame(to_addr: int, cmd: int, data: bytes = b"", from_addr: int = CONTROLLER_ADDR) -> bytes:
    """构造一帧 CI-V 报文。"""
    return bytes([PREAMBLE, PREAMBLE, to_addr & 0xFF, from_addr & 0xFF, cmd & 0xFF]) + bytes(data) + bytes([EOM])


@dataclass
class CivFrame:
    to: int
    frm: int
    cmd: int
    data: bytes

    @property
    def sub(self) -> Optional[int]:
        return self.data[0] if self.data else None

    @property
    def payload(self) -> bytes:
        return self.data[1:] if self.data else b""


class CivParser:
    """流式 CI-V 解析器：把字节流切成帧（支持一包多帧）。"""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes) -> List[CivFrame]:
        self._buf.extend(data)
        frames: List[CivFrame] = []
        while True:
            start = self._buf.find(b"\xFE\xFE")
            if start < 0:
                if len(self._buf) > 2:
                    del self._buf[:-2]
                break
            if start > 0:
                del self._buf[:start]
            end = self._buf.find(b"\xFD", 4)
            if end < 0:
                if len(self._buf) > 4096:      # 防御：异常长帧丢弃
                    del self._buf[:]
                break
            raw = bytes(self._buf[:end + 1])
            del self._buf[:end + 1]
            if len(raw) >= 6:
                frames.append(CivFrame(to=raw[2], frm=raw[3], cmd=raw[4], data=raw[5:-1]))
        return frames


# ---------------------------------------------------------------- 命令构造
def cmd_read_frequency(to: int) -> bytes:
    return frame(to, 0x03)


def cmd_set_frequency(to: int, hz: int) -> bytes:
    return frame(to, 0x05, _bcd(int(hz), 5))


def cmd_read_mode(to: int) -> bytes:
    return frame(to, 0x04)


def cmd_set_mode(to: int, mode: int, filter_no: int = 1, single_byte: bool = False) -> bytes:
    """设置模式。single_byte=True 时只发模式码（IC-7100 手册要求）。"""
    if single_byte:
        return frame(to, 0x06, bytes([mode & 0xFF]))
    return frame(to, 0x06, bytes([mode & 0xFF, filter_no & 0x03]))


def cmd_read_smeter(to: int) -> bytes:
    return frame(to, 0x15, bytes([0x02]))


def cmd_set_ptt(to: int, on: bool) -> bytes:
    return frame(to, 0x1C, bytes([0x00, 0x01 if on else 0x00]))


def cmd_set_split(to: int, on: bool, offset_hz: int = 0) -> bytes:
    return frame(to, 0x0F, bytes([0x01 if on else 0x00]) + (_bcd(offset_hz, 4) if on else b""))


def cmd_set_agc(to: int, level: int) -> bytes:
    return frame(to, 0x16, bytes([0x12, level & 0x03]))


def cmd_set_preamp(to: int, on: bool) -> bytes:
    return frame(to, 0x16, bytes([0x02, 0x01 if on else 0x00]))


def cmd_set_attenuator(to: int, db: int) -> bytes:
    return frame(to, 0x11, bytes([db & 0xFF]))


def cmd_set_tone(to: int, on: bool, tone_no: int = 0) -> bytes:
    return frame(to, 0x16, bytes([0x42, 0x01 if on else 0x00])) + frame(to, 0x1B, bytes([0x00, tone_no & 0xFF]))


def cmd_set_tsql(to: int, on: bool, level: int = 0) -> bytes:
    return frame(to, 0x16, bytes([0x43, 0x01 if on else 0x00]))


def cmd_set_nb(to: int, on: bool) -> bytes:
    return frame(to, 0x16, bytes([0x22, 0x01 if on else 0x00]))


def cmd_set_nr(to: int, on: bool) -> bytes:
    return frame(to, 0x16, bytes([0x40, 0x01 if on else 0x00]))


def cmd_set_notch(to: int, on: bool) -> bytes:
    return frame(to, 0x16, bytes([0x41, 0x01 if on else 0x00]))


def cmd_set_af_gain(to: int, value: int) -> bytes:
    return frame(to, 0x14, bytes([0x01]) + _bcd(value, 2))


def cmd_set_rf_gain(to: int, value: int) -> bytes:
    return frame(to, 0x14, bytes([0x02]) + _bcd(value, 2))


def cmd_set_sql(to: int, value: int) -> bytes:
    return frame(to, 0x14, bytes([0x03]) + _bcd(value, 2))


def cmd_set_tx_power(to: int, value: int) -> bytes:
    return frame(to, 0x14, bytes([0x0A]) + _bcd(value, 3))


def cmd_scope_on(to: int, span: int) -> bytes:
    return frame(to, 0x27, bytes([0x00]) + _bcd(span, 4))


def cmd_scope_off(to: int) -> bytes:
    return frame(to, 0x27, bytes([0x00, 0x00, 0x00, 0x00, 0x00]))


def cmd_scope_data(to: int) -> bytes:
    return frame(to, 0x27, bytes([0x00]))


def cmd_swap_vfo(to: int) -> bytes:
    """交换主/副 VFO（CI-V 07 B0）。"""
    return frame(to, 0x07, bytes([0xB0]))


def cmd_read_id(to: int = 0x00) -> bytes:
    """读取机型：电台用自己地址 + 19 00 回应（含型号码）。"""
    return frame(to, 0x19, bytes([0x00]))


# ---------------------------------------------------------------- 回应解析
# 老机型的机型码（内置型号库 时代）+ icom_models 注册表里的现代机型码。
# 注册表覆盖同一机型码时以注册表为准（如 0xA6 由 IC-905 修正为 ID-52）。
MODEL_CODES = {
    0x54: "IC-7700", 0x58: "IC-7200", 0x5C: "IC-756PRO", 0x60: "IC-7600",
    0x62: "IC-7800", 0x64: "IC-756PRO2", 0x66: "IC-7400", 0x6A: "IC-7800",
    0x6E: "IC-756PRO3", 0x70: "IC-7000", 0x74: "IC-7700", 0x76: "IC-7200",
    0x7A: "IC-7600", 0x7C: "IC-9100", 0x80: "IC-7410", 0x88: "IC-7100",
    0x8E: "IC-7850", 0x94: "IC-7300", 0x98: "IC-7610", 0xA2: "IC-9700",
    0xA4: "IC-705", 0xA6: "IC-905",
}
try:  # 与现代型号注册表保持同一来源；注册表可用时补全/修正机型码
    from .icom_models import MODEL_CODES as _REGISTRY_MODEL_CODES
    MODEL_CODES.update(_REGISTRY_MODEL_CODES)
except Exception:  # noqa: BLE001  （分析脚本单独加载本模块时可能没有包上下文）
    pass


def parse_frame(f: CivFrame) -> Optional[Tuple[str, object]]:
    """把一帧报文解析成 (语义, 值)。无法识别返回 None。

    注意 f.data 是"命令之后"的全部字节，不同命令的布局不同：
      03 <5 字节 BCD 频率>
      04 <模式> <滤波>
      15 <子命令> <低> <高>
      1C <00> <01 发射 / 00 接收>
      19 <00> <型号码> <00>
      0F <0/1> [偏移 BCD]
      27 <子命令> <数据…>
    """
    if f.to != CONTROLLER_ADDR:
        return None
    d = f.data
    cmd = f.cmd
    if cmd == 0x03 and len(d) >= 5:                       # 频率
        return ("frequency", _from_bcd(d[:5]))
    if cmd == 0x05 and len(d) >= 5:                       # 频率（广播式应答）
        return ("frequency", _from_bcd(d[:5]))
    if cmd == 0x04 and len(d) >= 1:                       # 模式
        return ("mode", (d[0], d[1] if len(d) > 1 else 1))
    if cmd == 0x06 and len(d) >= 1:
        return ("mode", (d[0], d[1] if len(d) > 1 else 1))
    if cmd == 0x15 and len(d) >= 3:                       # 表头（S/PO/SWR/ALC/COMP）
        # IC-7100/IC-705 等实机为「高字节在前」（大端，0~0xFFFF，S 表满度 0x3FFF）
        return ("meter", (d[0], (d[1] << 8) | d[2]))
    if cmd == 0x1C and len(d) >= 2 and d[0] == 0x00:      # 收发状态
        return ("ptt", d[1] == 0x01)
    if cmd == 0x19 and len(d) >= 2 and d[0] == 0x00:      # 机型
        return ("model", (f.frm, d[1], d[2] if len(d) > 2 else 0))
    if cmd == 0x0F and len(d) >= 1:                       # SPLIT
        offset = _from_bcd(d[1:5]) if len(d) >= 5 else 0
        return ("split", (d[0] == 0x01, offset))
    if cmd == 0x27 and len(d) > 1 and d[0] == 0x00:       # 频谱数据
        return ("scope", bytes(d))
    return None


def scope_amplitudes(payload: bytes) -> List[int]:
    """把频谱数据解析成幅度数组（0..160）。

    IC-7300/7610/9700 的 27 00 数据格式：<序号> 00 <标志> 02 <波形...>。
    不同机型头部略有差异，这里按"找到 0x02 标志后取连续波形"的宽松策略处理，
    属实验性实现（无真机验证）。
    """
    if not payload:
        return []
    body = payload
    if len(body) > 3 and body[2] == 0x02:
        body = body[3:]
    elif b"\x02" in body[:5]:
        body = body[body.index(b"\x02") + 1:]
    return [b for b in body if b != 0xFD]


def meter_percent(scale: List[int], raw: int) -> float:
    """按型号定义的分段标定点把原始值转成 0..1。"""
    if not scale:
        return max(0.0, min(1.0, raw / 16383.0))
    if raw <= scale[0]:
        return 0.0
    for i in range(1, len(scale)):
        if raw <= scale[i]:
            lo, hi = scale[i - 1], scale[i]
            if hi == lo:
                return i / (len(scale) - 1)
            part = (raw - lo) / float(hi - lo)
            return (i - 1 + part) / (len(scale) - 1)
    return 1.0


def smeter_db(scale: List[int], raw: int) -> float:
    """S 表：0..9 格 + dB，按兼容实现 10 段标定（S1..S9 + 60dB）。"""
    pct = meter_percent(scale or [0, 193, 728, 2366, 4187, 6189, 8192, 10922, 13653, 16383], raw)
    if pct <= 0:
        return 0.0
    s_units = pct * 10.0            # 0..10 -> S1..S9 + 超 S9
    if s_units <= 9.0:
        return s_units
    return 9.0 + (s_units - 9.0) * 6.0   # 每格 6 dB 近似

# ---------------------------------------------------------------- 双频 / 表头 / 键控
METER_SUBS = {"S": 0x02, "PO": 0x11, "SWR": 0x12, "ALC": 0x13, "COMP": 0x14}
METER_NAMES = {v: k for k, v in METER_SUBS.items()}


def cmd_read_meter(to: int, kind: str = "S") -> bytes:
    """读表头：S/PO/SWR/ALC/COMP（CI-V 15 <sub>）。"""
    sub = METER_SUBS.get((kind or "S").upper(), 0x02)
    return frame(to, 0x15, bytes([sub]))


def cmd_select_vfo(to: int, which: str, style: str = "main_sub") -> bytes:
    """选择主/副 VFO，按型号风格生成子命令。

    main_sub/single : A = 07 D0，B = 07 D1（IC-7300/7610/9700/9100…）
    ic7100          : A = 07 00（接收），B = 07 01（发射）
    ic705           : A = 07 01（发射），B = 07 00（接收）
    """
    is_b = str(which).upper() == "B"
    if style == "ic7100":
        sub = 0x01 if is_b else 0x00
    elif style == "ic705":
        sub = 0x00 if is_b else 0x01
    else:
        sub = 0xD1 if is_b else 0xD0
    return frame(to, 0x07, bytes([sub]))


def cmd_set_tone_1b03(to: int, tone_hz: float) -> bytes:
    """IC-7100 风格亚音：1B 03 + 2 字节 BCD 小端（88.5 Hz → 85 08）。"""
    val = int(round(float(tone_hz or 0) * 10))
    val = max(0, min(9999, val))
    lo = (val % 10) | ((val // 10 % 10) << 4)
    hi = (val // 100 % 10) | ((val // 1000 % 10) << 4)
    return frame(to, 0x1B, bytes([0x03, lo, hi]))


def cmd_dual_watch(to: int, on: bool) -> bytes:
    """双频守听开关：07 C1 开 / 07 C0 关。"""
    return frame(to, 0x07, bytes([0xC1 if on else 0xC0]))


def cmd_read_split(to: int) -> bytes:
    """读分频状态（含偏移）。"""
    return frame(to, 0x0F, b"")


def cmd_send_cw(to: int, text: str) -> bytes:
    """CW 键控器发送文本（CI-V 17 <ASCII>）。"""
    body = "".join(ch for ch in str(text).upper() if 32 <= ord(ch) < 127)[:30]
    return frame(to, 0x17, body.encode("ascii", "ignore"))


def cmd_set_keyer_speed(to: int, wpm: int) -> bytes:
    """电子键速度（WPM，CI-V 14 0C <BCD2>）。"""
    return frame(to, 0x14, bytes([0x0C]) + _bcd(max(1, min(60, int(wpm))), 2))


def cmd_set_break_in(to: int, on: bool) -> bytes:
    """BK-IN 插入发送开关（16 47）。"""
    return frame(to, 0x16, bytes([0x47, 0x01 if on else 0x00]))


def cmd_set_tuner(to: int, state: int) -> bytes:
    """天调：0=关 1=开 2=启动调谐（1C 01）。"""
    return frame(to, 0x1C, bytes([0x01, int(state) & 0x03]))


def cmd_set_antenna(to: int, number: int) -> bytes:
    """天线选择（12 <n>）。"""
    return frame(to, 0x12, bytes([max(1, min(4, int(number)))]))


def cmd_set_filter_width(to: int, wide: bool) -> bytes:
    """滤波宽度档（1A 03）：1=宽 0=窄。"""
    return frame(to, 0x1A, bytes([0x03, 0x01 if wide else 0x00]))


def cmd_set_ssb_tx_bw(to: int, narrow: bool) -> bytes:
    """SSB 发射带宽（16 58）：1=窄 0=宽。"""
    return frame(to, 0x16, bytes([0x58, 0x01 if narrow else 0x00]))


def cmd_set_nb_level(to: int, level: int) -> bytes:
    """NB 等级（14 12）。"""
    return frame(to, 0x14, bytes([0x12]) + _bcd(max(0, min(255, int(level))), 2))


def cmd_set_nr_level(to: int, level: int) -> bytes:
    """NR 等级（14 06）。"""
    return frame(to, 0x14, bytes([0x06]) + _bcd(max(0, min(255, int(level))), 2))


def cmd_set_monitor(to: int, on: bool) -> bytes:
    """监听 MONITOR（16 45）。"""
    return frame(to, 0x16, bytes([0x45, 0x01 if on else 0x00]))


def cmd_set_vox(to: int, on: bool) -> bytes:
    """VOX（16 46）。"""
    return frame(to, 0x16, bytes([0x46, 0x01 if on else 0x00]))


def cmd_set_compressor(to: int, on: bool) -> bytes:
    """语音压缩 COMP（16 44）。"""
    return frame(to, 0x16, bytes([0x44, 0x01 if on else 0x00]))


def cmd_set_apf(to: int, on: bool) -> bytes:
    """音频峰值滤波 APF（16 32）。"""
    return frame(to, 0x16, bytes([0x32, 0x01 if on else 0x00]))


def cmd_set_pbt(to: int, main: bool, value: int) -> bytes:
    """双 PBT：主 14 07 / 副 14 08，值 0..255（中心 128）。"""
    return frame(to, 0x14, bytes([0x07 if main else 0x08]) + _bcd(max(0, min(255, int(value))), 2))


# 标准 CTCSS 亚音表（Hz，索引 0 = 67.0Hz）
TONE_TABLE = [
    67.0, 69.3, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5,
    94.8, 97.4, 100.0, 103.5, 107.2, 110.9, 114.8, 118.8, 123.0, 127.3,
    131.8, 136.5, 141.3, 146.2, 151.4, 156.7, 159.8, 162.2, 165.5, 167.9,
    171.3, 173.8, 177.3, 179.9, 183.5, 186.2, 189.9, 192.8, 196.6, 199.5,
    203.5, 206.5, 210.7, 218.1, 225.7, 229.1, 233.6, 241.8, 250.3, 254.1,
]


def tone_index(hz: float) -> int:
    """最近的亚音编号（0..49），用于 1B 00 命令。"""
    try:
        hz = float(hz)
    except (TypeError, ValueError):
        return 0
    best = 0
    best_d = 1e9
    for i, t in enumerate(TONE_TABLE):
        d = abs(t - hz)
        if d < best_d:
            best_d = d
            best = i
    return best


def cmd_set_tone_number(to: int, tone_no: int, on: bool = True) -> bytes:
    """1B 00 <编号> + 16 42/43 开关：设置 CTCSS 亚音。"""
    return frame(to, 0x1B, bytes([0x00, max(0, min(49, int(tone_no)))]))
