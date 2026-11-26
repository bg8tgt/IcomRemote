# -*- coding: utf-8 -*-
"""型号数据库：解析ICOM 网络电台协议 的型号定义文件（IC-*.ini / general_*.ini / models.ini）。

内置型号定义的字段（协议核对自安装包内 21 个 .ini）：
  [DESCRIPTION] MODEL            型号名（含固件版本说明）
  [TYPE]        TYPE 0=单频 1=双频 2=分频；DUAL 0/1
  [COM]         ADR CI-V 地址；BAUD 波特率档位编号
  [CONNECT]     INITIAL / CON0..CON5 连接方式定义
  [COMMAND]     CIV0..CIVn + CMDn：每个功能项的 CI-V 支持级别（0 不支持/1 命令直发/2 需要读改写）
  [INITIAL]     连接后初始命令序列
  [SETTING]     MODE/PRE/ANT/ATT/FIL/TONE/DSQL 等可用档位
  [METER]       S/PO/ALC/SWR/COMP 表头标定点（0..16383 -> 分段线性）
  [SQLVR]       CI-V 与音量旋钮编号映射
  [FREQUENCY] / [ANT BAND] / [BAND GROUP] 频率范围分段
  [FILTER] [BW] [PBT] [MOD] [RX IO] [AGC] [ROOF] [TBW] [CW] [VR] ...
  [TX_POWER] [TRANSPWR] [SCOPE] [CONNECTOR]
"""
from __future__ import annotations

import copy
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "models")


def _read_ini(path: str) -> Dict[str, Dict[str, str]]:
    """宽松 INI 解析：兼容实现文件用 Tab 分隔、注释以 ; 开头、值里含中文/日文。"""
    sections: Dict[str, Dict[str, str]] = {}
    cur = None
    with open(path, "rb") as f:
        raw = f.read()
    # 内置型号定义是 CP932(Shift-JIS)；少量文件可能是 UTF-8
    for enc in ("utf-8", "cp932", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("latin-1", "replace")
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(";"):
            continue
        m = re.match(r"^\[(.+?)\]$", s)
        if m:
            cur = m.group(1).strip().upper()
            sections.setdefault(cur, {})
            continue
        if cur is None:
            continue
        if "=" not in s:
            continue
        k, v = s.split("=", 1)
        sections[cur][k.strip().upper()] = v.strip()
    return sections


def _ints(value: str) -> List[int]:
    out: List[int] = []
    for part in re.split(r"[,\s]+", value or ""):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(int(part, 0))
        except ValueError:
            pass
    return out


def _ranges(sec: Dict[str, str], prefix: str = "RANGE", limit: int = 20) -> List[Tuple[int, int, Optional[int]]]:
    out: List[Tuple[int, int, Optional[int]]] = []
    for i in range(limit):
        v = sec.get("%s%d" % (prefix, i), "")
        nums = _ints(v)
        if len(nums) >= 2:
            out.append((nums[0], nums[1], nums[2] if len(nums) > 2 else None))
    return out


@dataclass
class ModelSpec:
    """一个型号的能力描述。"""

    key: str                      # 文件名（不含扩展名），如 IC-7300
    name: str                     # 型号名，如 IC-7300
    description: str              # 完整描述
    civ_addr: int                 # CI-V 地址
    baud_options: List[int]       # 可用波特率
    radio_type: int               # 0=单频 1=双频 2=分频
    dual: int
    modes: List[int]              # [SETTING] MODE 支持的 CI-V 模式码
    preamps: List[int]
    atts: List[int]
    filters: List[int]
    tones: List[int]
    meter_scale: Dict[str, List[int]] = field(default_factory=dict)
    sql_modes: List[int] = field(default_factory=list)
    band_ranges: List[Tuple[int, int, Optional[int]]] = field(default_factory=list)
    ant_ranges: List[Tuple[int, int, Optional[int]]] = field(default_factory=list)
    scope_spans: List[int] = field(default_factory=list)
    scope_ranges: List[Tuple[int, int, Optional[int]]] = field(default_factory=list)
    commands: Dict[int, Tuple[int, str]] = field(default_factory=dict)  # 功能号 -> (支持级别, CMD)
    initial_cmds: List[str] = field(default_factory=list)
    freq_min: int = 30_000
    freq_max: int = 74_800_000
    raw: Dict[str, Dict[str, str]] = field(default_factory=dict)

    # ---- 便捷属性 ----
    @property
    def is_dual(self) -> bool:
        return self.radio_type == 1 or self.dual == 1

    @property
    def is_split_only(self) -> bool:
        return self.radio_type == 2

    def supports(self, func_index) -> bool:
        """该型号是否支持某个功能（编号或英文名，如 COMPRESSOR/MONITOR/VOX/TUNER）。"""
        if isinstance(func_index, str):
            func_index = func_index_of(func_index)
        lvl = self.commands.get(int(func_index), (0, ""))[0]
        return lvl > 0

    def supports_any(self, *indexes: int) -> bool:
        return any(self.supports(i) for i in indexes)

    def capability(self, func_index: int) -> int:
        return self.commands.get(func_index, (0, ""))[0]

    def default_baud(self) -> int:
        try:
            from . import icom_models
            reg = icom_models.get_model(self.key) or icom_models.get_model(self.name)
            if reg is not None and getattr(reg, "baud", 0):
                return int(reg.baud)
        except Exception:  # noqa: BLE001
            pass
        return self.baud_options[0] if self.baud_options else 19200

    def meter_kinds(self) -> List[str]:
        """该型号表头可用的量（按兼容实现 [METER] 定义的段）。"""
        order = ["S", "PO", "ALC", "SWR", "COMP"]
        return [k for k in order if self.meter_scale.get(k)]

    def supported_modes(self) -> List[str]:
        from .civ import CIV_MODE_NAMES  # 延迟导入避免循环
        names = []
        for code in self.modes:
            names.append(CIV_MODE_NAMES.get(code, "0x%02X" % code))
        return names


# 兼容实现 [COMMAND] 段的功能编号 -> 中文名（取自兼容实现注释）
COMMAND_NAMES: Dict[int, str] = {
    0: "发射(Tx)", 1: "XFC", 2: "分频(Split)", 3: "频率(Freq)", 4: "模式(Mode)",
    5: "滤波(Fil)", 6: "双工(Dup)", 7: "双工偏移(Dupofs)", 8: "亚音(Tone)",
    9: "亚音静噪(Tsql)", 10: "数字亚音(Dtcs)", 11: "亚音编号(Toneno)",
    12: "亚音静噪编号(Tsqlno)", 13: "数字亚音编号(Dtcsno)", 14: "数字亚音极性(Dtcsp)",
    15: "取消(Cancel)", 16: "数字静噪(Dsq)", 17: "数字静噪编号(Csqlno)",
    18: "呼号(Calls)", 19: "天调(Tuner)", 20: "天线(Ant)", 21: "接收天线(Rant)",
    22: "RX IO", 23: "前置放大(Pre)", 24: "衰减(Att)", 25: "IP+",
    26: "AGC 状态", 27: "AGC 数值", 28: "AGC 电压", 29: "监听(Moni)",
    30: "VOX", 31: "VOX 延时", 32: "VOX 语音延时", 33: "压缩(Comp)",
    34: "语音压缩(Vsc)", 35: "NB", 36: "NR", 37: "APF", 38: "APF 类型",
    39: "APF 频率", 40: "TPF", 41: "数字选择(Digisel)", 42: "AFC", 43: "BK-IN",
    44: "SSB 发射带宽", 45: "自动陷波(Atnotch)", 46: "手动陷波(Mnnotch)",
    47: "手动陷波2", 48: "滤波宽度(Filw)", 49: " roofing", 50: "Slope",
    51: "滤波校准", 52: "滤波校准偏移", 53: "滤波校准值", 54: "手动陷波宽度",
    55: "手动陷波2宽度", 56: "RTTY 音调", 57: "RTTY 频移", 58: "RTTY 键控极性",
    59: "PSK 音调", 60: "Modsel0", 61: "Modsel1", 62: "Modsel2", 63: "Modsel3",
    64: "TX 功率", 65: "TX 功率上限", 66: "TX 功率上限等级", 67: "静噪电平(Sqll)",
    68: "AF 增益(Afg)", 69: "AF 静音(Afmute)", 70: "RF 增益(Rfg)",
    71: "陷波中心(Notcd)", 72: "陷波2中心", 73: "PBT0", 74: "PBT1",
    75: "键速(Kspd)", 76: "BK 延时(Bdly)", 77: "AGC 电压显示", 78: "NR 深度",
    79: "NB 等级(Nbl)", 80: "NB 深度", 81: "NB 深度 HF", 82: "NB 深度 V",
    83: "NB 深度 U", 84: "NB 深度 1.2G", 85: "NB 宽度(Nbw)",
}


FUNC_ALIASES: Dict[str, int] = {
    "COMPRESSOR": 33, "COMP": 33, "VSC": 34,
    "MONITOR": 29, "MONI": 29,
    "VOX": 30,
    "APF": 37,
    "BREAK_IN": 43, "BREAKIN": 43, "BKIN": 43,
    "TUNER": 19, "ATU": 19,
    "PRE": 23, "ATT": 24, "NB": 35, "NR": 36,
    "AGC": 26, "NOTCH": 46,
}


def func_index_of(name) -> int:
    """功能名（英文缩写或中文）→ [COMMAND] 编号，找不到返回 -1。"""
    if isinstance(name, int):
        return name
    key = str(name or "").upper().replace(" ", "").replace("-", "").replace("_", "")
    if key in FUNC_ALIASES:
        return FUNC_ALIASES[key]
    for idx, cn in COMMAND_NAMES.items():
        if key and key in cn.upper().replace(" ", ""):
            return idx
    return -1


class ModelDatabase:
    """加载并缓存全部型号定义。"""

    def __init__(self, data_dir: str = DATA_DIR, registry_only: bool = False):
        self.data_dir = data_dir
        self.registry_only = bool(registry_only) or bool(
            os.environ.get("IC_REMOTE_REGISTRY_ONLY"))
        self._cache: Dict[str, ModelSpec] = {}
        self._order: List[str] = []
        if self.registry_only or not os.path.isdir(self.data_dir):
            self._build_from_registry()
        else:
            self._load()

    # ---------------------------------------------------------------- 纯内置型号库
    def _build_from_registry(self) -> None:
        """只用本项目自己的型号注册表构建 ModelSpec（不读取任何原厂定义文件）。

        参数来源：公开 CI-V 规范（地址/波特率/频率范围/频谱跨度），能力位按
        “现代机型全支持、能力由命令层自行判定”的原则统一置位。
        """
        try:
            from . import icom_models
        except Exception:  # noqa: BLE001
            return
        scale = [int(round(i * 16383 / 10.0)) for i in range(11)]
        for model in icom_models.all_models():
            try:
                spec = ModelSpec(
                    key=model.name,
                    name=model.name,
                    description="%s（内置型号库 · 公开 CI-V 参数）" % model.name,
                    civ_addr=int(model.civ_addr),
                    baud_options=list(model.baud_options) or [int(model.baud)],
                    radio_type=1 if model.vfo_style == "main_sub" else 2,
                    dual=1 if model.vfo_style == "main_sub" else 0,
                    modes=[0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x07, 0x08, 0x09],
                    preamps=[0, 1],
                    atts=[0, 1],
                    filters=[1, 2, 3],
                    tones=list(range(50)),
                    meter_scale={"S": scale},
                    sql_modes=[0, 1, 2, 3],
                    band_ranges=[],
                    ant_ranges=[],
                    scope_spans=list(getattr(model, "scope_spans", []) or []),
                    scope_ranges=[],
                    commands={i: (1, "") for i in range(1, 217)},
                    initial_cmds=[],
                    freq_min=int(getattr(model, "freq_min", 30_000)),
                    freq_max=int(getattr(model, "freq_max", 74_800_000)),
                    raw={},
                )
                self._cache[spec.key] = spec
                self._order.append(spec.key)
            except Exception:  # noqa: BLE001
                continue
        names = [self._cache[k].name for k in self._order]
        self._order.sort(key=lambda k: (names.index(self._cache[k].name), k))

    def _load(self) -> None:
        if not os.path.isdir(self.data_dir):
            return
        # 兼容实现按 models.ini 的顺序展示型号
        order: List[str] = []
        manifest = os.path.join(self.data_dir, "models.ini")
        if os.path.isfile(manifest):
            sec = _read_ini(manifest)
            cnt = _ints(sec.get("DATA", {}).get("CNT", "0"))
            n = cnt[0] if cnt else 0
            for i in range(1, n + 1):
                name = sec.get("MODEL%d" % i, {}).get("NAME", "").strip()
                if name:
                    order.append(name)
        # models.ini 里型号名 -> CI-V 地址，用于把 19 个型号名对齐到定义文件
        adr_names: Dict[int, str] = {}
        adr_bauds: Dict[int, int] = {}
        if os.path.isfile(manifest):
            sec = _read_ini(manifest)
            cnt = _ints(sec.get("DATA", {}).get("CNT", "0"))
            for i in range(1, (cnt[0] if cnt else 0) + 1):
                entry = sec.get("MODEL%d" % i, {})
                name = entry.get("NAME", "").strip()
                try:
                    adr_val = int(entry.get("ADR", "").strip(), 16)   # models.ini 里是十六进制
                except ValueError:
                    continue
                baud = _ints(entry.get("BAUD", ""))
                if name:
                    adr_names.setdefault(adr_val, name)
                    if baud:
                        adr_bauds.setdefault(adr_val, baud[0])
        files = sorted(f for f in os.listdir(self.data_dir) if f.lower().endswith(".ini") and f.lower() != "models.ini")
        for fn in files:
            key = os.path.splitext(fn)[0]
            try:
                spec = self._parse(os.path.join(self.data_dir, fn), key)
            except Exception:
                continue
            if spec.civ_addr in adr_names:
                base = adr_names[spec.civ_addr]
                if key.upper().endswith("_D") and "双频" not in base:
                    base += "（双频）"
                spec.name = base
            # models.ini 的 BAUD 是该型号在实际使用中的默认波特率，放到首位
            entry_baud = adr_bauds.get(spec.civ_addr)
            if entry_baud and entry_baud in spec.baud_options:
                spec.baud_options = [entry_baud] + [b for b in spec.baud_options if b != entry_baud]
            elif entry_baud:
                spec.baud_options = [entry_baud] + spec.baud_options
            # 最终以注册表的推荐波特率为准（models.ini 里的 BAUD 可能只是档位）
            try:
                from . import icom_models
                reg = icom_models.get_model(spec.key) or icom_models.get_model(spec.name)
                if reg is not None:
                    if getattr(reg, "baud", 0):
                        rb = int(reg.baud)
                        spec.baud_options = [rb] + [b for b in spec.baud_options if b != rb]
                    # 注册表的 vfo_style 是 MAIN/SUB 双频语义，按它修正 TYPE
                    if getattr(reg, "vfo_style", "") == "main_sub":
                        spec.radio_type = 1
            except Exception:  # noqa: BLE001
                pass
            self._cache[key] = spec
        # 注册表里、ini 未覆盖的现代型号（IC-705 / IC-9700 / IC-905 / ID-52 …）
        self._add_registry_models()
        # 排序：models.ini 里出现的优先，其余按名字
        def sort_key(k: str) -> Tuple[int, str]:
            base = self._cache[k].name.replace("（双频）", "")
            for idx, n in enumerate(order):
                if n.upper() == base.upper() or n.upper() == k.upper():
                    return (idx, k)
            return (999, k)
        self._order = sorted(self._cache.keys(), key=sort_key)

    def _add_registry_models(self) -> None:
        """把 icom_models 注册表里、ini 未覆盖的现代型号并入数据库。

        能力位/表头/命令从 IC-7300 的 ModelSpec 深拷贝派生（同代 Icom
        的常用命令高度一致），但型号名、CI-V 地址、波特率、VFO 形态、
        频谱跨度与频率范围按注册表覆盖，保证连接对话框能直接选到。
        """
        try:
            from . import icom_models
        except Exception:  # noqa: BLE001
            return
        base = self._cache.get("IC-7300")
        if base is None:
            for spec in self._cache.values():
                if getattr(spec, "scope_spans", None):
                    base = spec
                    break
        if base is None and self._cache:
            base = next(iter(self._cache.values()))
        if base is None:
            return
        existing = set(self._cache.keys())
        for model in icom_models.all_models():
            key = model.name
            if key in existing:
                continue
            spec = copy.deepcopy(base)
            spec.key = key
            spec.name = model.name
            spec.description = "%s（型号注册表）" % model.name
            spec.civ_addr = int(model.civ_addr)
            spec.baud_options = list(model.baud_options)
            # main_sub 为双频独立 MAIN/SUB；其余按兼容实现 TYPE=2（单接收+分频）
            spec.radio_type = 1 if model.vfo_style == "main_sub" else 2
            spec.dual = 0
            spec.scope_spans = list(model.scope_spans)
            spec.freq_min = int(model.freq_min)
            spec.freq_max = int(model.freq_max)
            spec.raw = {}
            self._cache[key] = spec
            existing.add(key)

    @staticmethod
    def _parse(path: str, key: str) -> ModelSpec:
        sec = _read_ini(path)
        desc = sec.get("DESCRIPTION", {})
        typ = sec.get("TYPE", {})
        com = sec.get("COM", {})
        conn = sec.get("CONNECT", {})
        cmd = sec.get("COMMAND", {})
        setting = sec.get("SETTING", {})
        meter = sec.get("METER", {})
        sqlvr = sec.get("SQLVR", {})
        freq = sec.get("FREQUENCY", {})
        ant = sec.get("ANT BAND", {})
        scope = sec.get("SCOPE", {})

        commands: Dict[int, Tuple[int, str]] = {}
        for i in range(0, 200):
            k = "CIV%d" % i
            if k not in cmd:
                continue
            lvl = _ints(cmd.get(k, "0"))
            if not lvl:
                continue
            commands[i] = (lvl[0], cmd.get("CMD%d" % i, "").strip())

        initial: List[str] = []
        for i in range(0, 20):
            v = sec.get("INITIAL", {}).get("CMD%d" % i, "").strip()
            if v:
                initial.append(v)

        meter_scale: Dict[str, List[int]] = {}
        for name in ("S", "PO", "ALC", "SWR", "COMP"):
            vals = _ints(meter.get(name, ""))
            if vals:
                meter_scale[name] = vals
        # 兼容 "S   " 这类带空格的键（解析时已 strip）
        for k, v in meter.items():
            if k.startswith("S") and len(k) <= 2 and k not in meter_scale:
                meter_scale["S"] = _ints(v)

        baud_bits = _ints(com.get("BAUD", ""))
        baud_map = {0: 4800, 1: 9600, 2: 19200, 3: 38400, 4: 57600, 5: 115200, 6: 128000, 7: 256000}
        bauds = [baud_map.get(b, 19200) for b in baud_bits] or [19200]
        try:
            from . import icom_models
            reg = icom_models.get_model(key)
            if reg is not None and getattr(reg, "baud", 0):
                rb = int(reg.baud)
                bauds = [rb] + [b for b in bauds if b != rb]
        except Exception:  # noqa: BLE001
            pass

        ranges = _ranges(freq)
        fmin, fmax = (ranges[0][0], ranges[-1][1]) if ranges else (30_000, 74_800_000)

        # ADR 是十六进制文本（如 "94" = 0x94）
        try:
            civ_addr = int(com.get("ADR", "0").strip(), 16)
        except ValueError:
            civ_addr = 0
        model_name = desc.get("MODEL", key).split("(")[0].strip() or key
        if "(DUAL)" in desc.get("MODEL", "").upper():
            model_name += "（双频）"

        spec = ModelSpec(
            key=key,
            name=model_name,
            description=desc.get("MODEL", key),
            civ_addr=civ_addr,
            baud_options=bauds,
            radio_type=(_ints(typ.get("TYPE", "0")) or [0])[0],
            dual=(_ints(typ.get("DUAL", "0")) or [0])[0],
            modes=_ints(setting.get("MODE", "0,1,2,3,4,5")),
            preamps=_ints(setting.get("PRE", "")),
            atts=_ints(setting.get("ATT", "")),
            filters=_ints(setting.get("FIL", "")),
            tones=_ints(setting.get("TONE", "")),
            meter_scale=meter_scale,
            sql_modes=_ints(setting.get("DSQL", "")),
            band_ranges=_ranges(sec.get("BAND GROUP", {})),
            ant_ranges=_ranges(ant),
            scope_spans=_ints(scope.get("SPAN", "")),
            scope_ranges=_ranges(scope),
            commands=commands,
            initial_cmds=initial,
            freq_min=fmin,
            freq_max=fmax,
            raw=sec,
        )
        return spec
        try:
            from . import icom_models
            reg = icom_models.get_model(key)
            if reg is not None and getattr(reg, "baud_options", None):
                spec.baud_options = list(reg.baud_options)
        except Exception:  # noqa: BLE001
            pass
        return spec

    # ---- 对外接口 ----
    def keys(self) -> List[str]:
        return list(self._order)

    def get(self, key: str) -> Optional[ModelSpec]:
        if key in self._cache:
            return self._cache[key]
        for k, v in self._cache.items():
            if v.name.upper() == key.upper() or k.upper() == key.upper():
                return v
        return None

    def all(self) -> List[ModelSpec]:
        return [self._cache[k] for k in self._order]

# ---------------------------------------------------------------- 波段表（兼容实现 BAND 列的等价物）
# (标签, 起始 Hz, 结束 Hz, 默认频点)
BANDS: List[Tuple[str, int, int, int]] = [
    ("长波", 153_000, 279_000, 198_000),
    ("中波", 530_000, 1_710_000, 540_000),
    ("160m", 1_800_000, 2_000_000, 1_840_000),
    ("80m", 3_500_000, 4_000_000, 3_573_000),
    ("60m", 5_250_000, 5_450_000, 5_332_000),
    ("40m", 7_000_000, 7_300_000, 7_074_000),
    ("30m", 10_100_000, 10_150_000, 10_136_000),
    ("20m", 14_000_000, 14_350_000, 14_074_000),
    ("17m", 18_068_000, 18_168_000, 18_100_000),
    ("15m", 21_000_000, 21_450_000, 21_074_000),
    ("12m", 24_890_000, 24_990_000, 24_915_000),
    ("10m", 28_000_000, 29_700_000, 28_074_000),
    ("6m", 50_000_000, 54_000_000, 50_313_000),
    ("2m", 144_000_000, 148_000_000, 144_174_000),
    ("70cm", 430_000_000, 450_000_000, 430_450_000),
    ("23cm", 1_240_000_000, 1_300_000_000, 1_296_000_000),
]


def bands_for(spec: "ModelSpec") -> List[Tuple[str, int]]:
    """按型号的频率范围挑出可用波段（BAND 按钮）。"""
    out: List[Tuple[str, int]] = []
    for name, lo, hi, default in BANDS:
        if lo <= spec.freq_max and hi >= spec.freq_min:
            out.append((name, default))
    return out
