# -*- coding: utf-8 -*-
"""现代 Icom 电台型号注册表（CI-V 地址 / 机型码 / 默认波特率 / 能力）。

ICOM 网络电台协议 只带 19 个老型号的 .ini 定义（app/data/models/*.ini），
本模块补上 2010 年之后的现代机型（IC-705 / IC-9700 / IC-905 / ID-52 …），
并用同一份数据驱动：

  * SerialLink / LanClient 的 19 00「读机型」自动识别；
  * ModelDatabase 里没有 ini 的型号（能力从 IC-7300 的 ModelSpec 派生）；
  * 连接对话框 / 状态栏的型号与 CI-V 地址提示。

设计约束：
  * Python 3.8 兼容（不使用 X | Y 类型、match、str.removeprefix）；
  * 纯数据 + 纯函数，不依赖 PyQt5 / pyserial，可在单元测试里直接调用；
  * 与 civ.MODEL_CODES 保持同一来源（见 civ.py 末尾的合并逻辑）。

字段说明：
  civ_addr      电台默认 CI-V 地址（帧里的 <radio addr>）
  model_code    19 00 回帧里的机型码（多数机型与 CI-V 地址相同）
  baud          默认波特率（串口自动识别时的首选）
  baud_options  可用波特率，第一项为默认值
  vfo_style     主/副 VFO 语义：
                  single   单接收 + 分频（IC-7300 / ID-52）
                  main_sub 独立的 MAIN/SUB（IC-7610 / IC-9700 / IC-905 / IC-9100）
                  ic705    IC-705 专用（分频与双守听的组合行为）
                  ic7100   IC-7100 专用（亚音走 1B 03）
  tone_style    亚音命令风格：legacy（16 42/43）或 1b03（1B 00/01+03）
  scope_spans   内置频谱跨度档（空 = 无内置频谱，界面会退回 S 表扫描）
  lan_capable   电台自带 LAN/WiFi 服务器（可直连，无需 ICOM 网络电台 Remote Utility）
  freq_min / freq_max  可用频率范围（Hz，用于生成波段按钮）
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

# IC-7300/7610/9700/7850/7851 的 [SCOPE] SPAN（单位 Hz）
SCOPE_SPANS = (2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000)

# 常见波特率（顺序仅用于生成 baud_options）
_STD_BAUDS = (4800, 9600, 19200, 38400, 57600, 115200)


def _baud_options(baud: int) -> Tuple[int, ...]:
    """默认波特率放首位，其余常见档位按从小到大补齐。"""
    out = [int(baud)]
    for b in _STD_BAUDS:
        if b not in out:
            out.append(b)
    return tuple(out)


@dataclass(frozen=True)
class IcomModel:
    """一个 Icom 机型的静态描述。"""

    name: str
    civ_addr: int
    model_code: int
    baud: int
    vfo_style: str = "single"          # single / main_sub / ic705 / ic7100
    tone_style: str = "legacy"         # legacy / 1b03
    lan_capable: bool = False
    scope_spans: Tuple[int, ...] = ()
    freq_min: int = 30_000
    freq_max: int = 74_800_000
    baud_options: Tuple[int, ...] = ()
    mode_single_byte: bool = False     # True = 06 命令只发模式码（IC-7100 手册要求）

    def __post_init__(self) -> None:
        if not self.baud_options:
            object.__setattr__(self, "baud_options", _baud_options(self.baud))
        if not self.scope_spans:
            object.__setattr__(self, "scope_spans", ())

    @property
    def is_dual(self) -> bool:
        return self.vfo_style in ("main_sub", "ic705", "ic7100")

    @property
    def has_scope(self) -> bool:
        return bool(self.scope_spans)

    def default_baud(self) -> int:
        return int(self.baud)

    def addr_text(self) -> str:
        return "0x%02X" % int(self.civ_addr)


# 注册表：顺序决定 all_models() 的展示顺序，也决定重复机型码的优先匹配。
_MODELS: Tuple[IcomModel, ...] = (
    # ---- 现代机型（第一批重点） ----
    IcomModel("IC-705", 0xA4, 0xA4, 115200, "ic705", "legacy", True,
              SCOPE_SPANS, 30_000, 470_000_000),
    IcomModel("IC-9700", 0xA2, 0xA2, 115200, "main_sub", "legacy", True,
              SCOPE_SPANS, 144_000_000, 1_300_000_000),
    IcomModel("IC-7610", 0x98, 0x98, 115200, "main_sub", "legacy", True,
              SCOPE_SPANS, 30_000, 60_000_000),
    IcomModel("IC-7300MK2", 0xB6, 0xB6, 115200, "single", "legacy", True,
              SCOPE_SPANS, 30_000, 74_800_000),
    IcomModel("IC-7760", 0xB2, 0xB2, 115200, "main_sub", "legacy", True,
              SCOPE_SPANS, 30_000, 74_800_000),
    IcomModel("IC-7300", 0x94, 0x94, 115200, "single", "legacy", False,
              SCOPE_SPANS, 30_000, 74_800_000),
    IcomModel("IC-905", 0xAC, 0xAC, 115200, "main_sub", "legacy", True,
              SCOPE_SPANS, 144_000_000, 10_500_000_000),
    IcomModel("IC-7100", 0x88, 0x88, 19200, "ic7100", "1b03", False,
              (), 30_000, 470_000_000, mode_single_byte=True),
    IcomModel("IC-9100", 0x7C, 0x7C, 19200, "main_sub", "legacy", False,
              (), 30_000, 1_300_000_000),
    IcomModel("ID-52", 0xA6, 0xA6, 19200, "single", "legacy", False,
              (), 108_000_000, 480_000_000),
    # ---- 老机型（补齐型号码，便于 19 00 识别） ----
    IcomModel("IC-7000", 0x70, 0x70, 19200, "main_sub"),
    IcomModel("IC-7200", 0x76, 0x76, 19200, "single", freq_min=30_000,
              freq_max=60_000_000),
    IcomModel("IC-7410", 0x80, 0x80, 19200, "main_sub", freq_min=30_000,
              freq_max=60_000_000),
    IcomModel("IC-7600", 0x7A, 0x7A, 19200, "main_sub", freq_min=30_000,
              freq_max=60_000_000),
    IcomModel("IC-7700", 0x74, 0x74, 19200, "main_sub", freq_min=30_000,
              freq_max=60_000_000),
    IcomModel("IC-7800", 0x6A, 0x6A, 19200, "main_sub", freq_min=30_000,
              freq_max=60_000_000),
    # IC-7850 放前面：两机共用 0x8E 机型码时优先返回 IC-7850（与内置型号库 一致）
    IcomModel("IC-7850", 0x8E, 0x8E, 19200, "main_sub", "legacy", False,
              SCOPE_SPANS, 30_000, 60_000_000),
    IcomModel("IC-7851", 0x8E, 0x8E, 19200, "main_sub", "legacy", False,
              SCOPE_SPANS, 30_000, 60_000_000),
    IcomModel("IC-756PRO", 0x5C, 0x5C, 19200, "main_sub", "legacy", False,
              (), 30_000, 74_800_000),
    IcomModel("IC-756PRO2", 0x64, 0x64, 19200, "main_sub", "legacy", False,
              (), 30_000, 74_800_000),
    IcomModel("IC-7400", 0x66, 0x66, 19200, "main_sub", "legacy", False,
              (), 30_000, 74_800_000),
    IcomModel("IC-746", 0x56, 0x56, 19200, "single", "legacy", False,
              (), 30_000, 74_800_000),
    IcomModel("IC-756PRO3", 0x6E, 0x6E, 19200, "main_sub", freq_min=30_000,
              freq_max=60_000_000),
)

_BY_NAME: Dict[str, IcomModel] = {}
for _m in _MODELS:
    _BY_NAME[_m.name.upper()] = _m

# 机型码 -> 型号名（同码机型取注册顺序里的第一个）
MODEL_CODES: Dict[int, str] = {}
for _m in _MODELS:
    MODEL_CODES.setdefault(int(_m.model_code), _m.name)

# CI-V 地址 -> 型号名（同址机型取第一个）
MODEL_ADDRESSES: Dict[int, str] = {}
for _m in _MODELS:
    MODEL_ADDRESSES.setdefault(int(_m.civ_addr), _m.name)


def _normalize(text: str) -> str:
    """去掉空格/连字符/下划线并转大写，便于宽松匹配。"""
    return "".join(ch for ch in str(text or "").upper()
                   if ch not in " \t\r\n-_/")


def _parse_code(code) -> Optional[int]:
    """把 int / "0xA4" / "A4" / "164" 统一成机型码；非法返回 None。"""
    if code is None:
        return None
    if isinstance(code, bool):
        return None
    if isinstance(code, int):
        return code & 0xFF
    text = str(code).strip()
    if not text:
        return None
    try:
        if text.lower().startswith("0x"):
            return int(text, 16) & 0xFF
        # 纯数字按十进制（如 "164"）；含 A-F 按十六进制（如 "A4"）
        if any(c in "abcdefABCDEF" for c in text):
            return int(text, 16) & 0xFF
        return int(text, 10) & 0xFF
    except ValueError:
        return None


def all_models() -> List[IcomModel]:
    """按注册顺序返回全部机型。"""
    return list(_MODELS)


def get_model(name) -> Optional[IcomModel]:
    """按型号名取机型（大小写、空格、连字符宽松匹配）。"""
    if not name:
        return None
    text = str(name).strip()
    model = _BY_NAME.get(text.upper())
    if model is not None:
        return model
    norm = _normalize(text)
    if not norm:
        return None
    for m in _MODELS:
        if _normalize(m.name) == norm:
            return m
    return None


def guess_model_from_code(code) -> Optional[str]:
    """由 19 00 回帧的机型码猜型号名；未知返回 None。"""
    value = _parse_code(code)
    if value is None:
        return None
    return MODEL_CODES.get(value)


def guess_model_from_name(text) -> Optional[str]:
    """从任意文本（0x90 型号名、日志、用户输入）里猜型号名。

    先做精确匹配，再按型号名长度从长到短做子串匹配，避免
    "IC-7100" 被 "IC-710" 之类的短前缀抢先命中。
    """
    if not text:
        return None
    raw = str(text)
    model = get_model(raw)
    if model is not None:
        return model.name
    norm = _normalize(raw)
    if not norm:
        return None
    candidates = sorted(_MODELS, key=lambda m: len(_normalize(m.name)), reverse=True)
    for m in candidates:
        if _normalize(m.name) in norm:
            return m.name
    return None


def model_from_code(code) -> Optional[IcomModel]:
    """机型码 -> IcomModel（同码取注册顺序第一个）。"""
    name = guess_model_from_code(code)
    return get_model(name) if name else None


def default_baud(name) -> int:
    """型号默认波特率；未知型号按 19200。"""
    model = get_model(name)
    return int(model.baud) if model is not None else 19200


def model_for_addr(addr) -> Optional[IcomModel]:
    """CI-V 地址 -> IcomModel（仅用于兜底提示，不保证唯一）。"""
    try:
        value = int(addr)
    except (TypeError, ValueError):
        return None
    name = MODEL_ADDRESSES.get(value)
    return get_model(name) if name else None


def lookup_by_address_or_name(addr=None, name=None) -> Optional[IcomModel]:
    """先按型号名、再按 CI-V 地址查找（连接识别后的统一入口）。"""
    model = get_model(name) if name else None
    if model is not None:
        return model
    if addr is not None:
        try:
            return get_model(MODEL_ADDRESSES.get(int(addr)))
        except (TypeError, ValueError):
            return None
    return None
