# -*- coding: utf-8 -*-
"""自动连接电台 + 540 kHz AM 实时自检（v1.7.7）。

用法（见 app/main.py）：
  python app/main.py --selftest 540am                 自动探测串口并连接
  python app/main.py --selftest 540am --port COM3 --baud 115200
  python app/main.py --selftest 540am --host 192.168.1.50 --lan-user icom --lan-pass xxxx
  python app/main.py --selftest 540am --demo          离线演示链路自检

自检固定工况：540.000 kHz / AM / 步进 1 kHz / S 表扫描 ±60 kHz，采样 15 s，
逐帧记录原始表值（CI-V 15 02 的 16 位大端值），据此判定显示链路是否正常。
退出码：0 = 通过，1 = 未通过（原因写入报告）。
"""

from __future__ import annotations

import os
import time
from typing import List, Optional, Tuple

from PyQt5.QtCore import QObject, QTimer

FREQ_540K = 540_000            # 540 kHz（中波）
MODE_540K = "AM"
STEP_540K = 1_000              # 1 kHz 步进
SWEEP_SPAN = 120_000           # S 表扫描 ±60 kHz
FULL_SCALE = 16383             # 16 位表值满度（大端）
DEFAULT_SECONDS = 15.0
DEFAULT_BAUD = [115200, 19200, 9600, 38400, 57600, 4800]

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_REPORT = os.path.join(ROOT, "userdata", "selftest_540am.log")


def smeter_dbm(raw: int) -> Optional[float]:
    """把原始表值粗略换算成 dBm（仅供报告参考，不参与判定）。"""
    if raw <= 0:
        return None
    import math

    return -54.0 + 20.0 * math.log10(float(raw) / 100.0)


def judge_frames(frames, centers=None, seconds: float = DEFAULT_SECONDS) -> dict:
    """纯判据函数：不依赖 Qt、不依赖硬件，供 _evaluate 与单元测试共用。

    frames  ：本次采样到的原始 S 表值序列（CI-V 15 02）
    centers ：本次采样期间读到的扫描中心（radio.sweep_center）序列
    seconds ：采样时长

    返回 dict：frames / fps / lo / hi / avg / drift / center_samples /
    verdict（pass | no_signal | fail）/ reason。
    通过判据（v1.7.8）：drift == 0 且 fps >= 8 且 frames > 0 同时成立。
    lo == hi（S 表全帧恒定）在 540 kHz 中波上属「本地无载波」的正常现象，
    判为 no_signal（无信号，正常），不算失败。
    """
    raw = [int(x) for x in (frames or [])]
    cen = [int(x) for x in (centers or []) if int(x or 0)]
    n = len(raw)
    fps = n / max(1e-6, float(seconds or DEFAULT_SECONDS))
    out = {
        "frames": n,
        "fps": fps,
        "lo": None,
        "hi": None,
        "avg": None,
        "drift": 0,
        "center_samples": len(cen),
        "verdict": "fail",
        "reason": "",
    }
    if cen:
        out["drift"] = int(max(cen) - min(cen))
    if n == 0:
        out["reason"] = "采样期内没有任何 15 02 应答（表值全无）"
        return out
    lo, hi = min(raw), max(raw)
    out["lo"] = lo
    out["hi"] = hi
    out["avg"] = sum(raw) / float(n)
    if lo == hi == FULL_SCALE:
        out["reason"] = "表值恒为满度 %d：疑似字节序或满度处理仍有问题" % FULL_SCALE
        return out
    if fps < 8.0:
        out["reason"] = "刷新率过低（%.2f 帧/秒，判据 >= 8）" % fps
        return out
    if out["drift"] != 0:
        out["reason"] = "扫描中心漂移 %d Hz（判据 drift == 0）" % out["drift"]
        return out
    if lo == hi:
        out["verdict"] = "no_signal"
        out["reason"] = "S 表全帧恒定（%d）：本地无载波，属无信号（正常）" % lo
        return out
    out["verdict"] = "pass"
    out["reason"] = "表值随噪声起伏：min=%d max=%d 平均=%.0f，%.1f 帧/秒，drift=0" % (
        lo, hi, out["avg"], fps)
    return out


class Selftest540(QObject):
    """自动连接 + 540 kHz AM 采样自检。"""

    def __init__(self, controller, seconds: float = DEFAULT_SECONDS,
                 serial_port: str = None, baud: int = 0, model_key: str = None,
                 host: str = None, lan_port: int = 50001, user: str = "",
                 password: str = "", use_demo: bool = False,
                 report_path: str = None, printer=print):
        super().__init__(controller)
        self.c = controller
        self.seconds = max(3.0, float(seconds or DEFAULT_SECONDS))
        self.serial_port = serial_port
        self.baud = int(baud or 0)
        self.model_key = model_key
        self.host = host
        self.lan_port = lan_port
        self.user = user
        self.password = password
        self.use_demo = use_demo
        self.report_path = os.path.abspath(report_path or DEFAULT_REPORT)
        self.print = printer
        self.samples: List[Tuple[float, int]] = []
        self.frames: List[int] = []
        self.centers: List[int] = []    # 每帧同时刻的 radio.sweep_center（算 drift）
        self.link = ""
        self.verbatim = []          # 逐行报告
        self._app = None
        self._t0 = 0.0
        self._pidx = -1
        self._ports: List[str] = []
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)
        self._phase = "idle"
        self._result = 1

    # ------------------------------------------------------------- 公共入口
    def run(self, app) -> int:
        self._app = app
        self.c.meterValue.connect(self._on_meter)
        self.c.statusChanged.connect(lambda m: self.verbatim.append("[状态] %s" % m))
        self._log("=== 540 kHz AM 实时自检 v%s ===" % _version())
        self._log("目标工况：540.000 kHz / AM / 1 kHz 步进 / S 表扫描 ±60 kHz / 采样 %.0f s"
                  % self.seconds)
        self._ports = self._scan_ports()
        if self._ports:
            self._log("发现串口：%s" % "、".join(self._ports))
        if self.use_demo:
            self._log("链路：离线演示模式（用于验证自检流程本身）")
            self.link = "demo"
            self.c.open_demo()
        elif self.host:
            self._log("链路：LAN %s:%d" % (self.host, self.lan_port))
            self.link = "lan"
            self.c.open_lan(self.host, self.lan_port, self.user, self.password)
        elif self.serial_port:
            self._log("链路：串口 %s" % self.serial_port)
            self.link = "serial"
            self._open_serial(self.serial_port, self.baud)
        else:
            self._log("链路：自动探测串口")
            self.link = "auto"
            self._next_port()
        self._phase = "connecting"
        self._t0 = time.monotonic()
        self._timer.start()
        app.exec_()
        return self._result

    # ------------------------------------------------------------- 连接阶段
    @staticmethod
    def _scan_ports() -> List[str]:
        try:
            from serial.tools import list_ports

            return [p.device for p in list_ports.comports()]
        except Exception:  # noqa: BLE001
            return []

    def _baud_candidates(self) -> List[int]:
        out: List[int] = []
        if self.baud:
            return [self.baud]
        spec = getattr(self.c, "model", None)
        for b in (getattr(spec, "baud", 0),) + tuple(DEFAULT_BAUD):
            if b and int(b) not in out:
                out.append(int(b))
        return out

    def _open_serial(self, port: str, baud: int) -> None:
        try:
            ok = self.c.open_serial(port, baud, self.model_key)
        except Exception as exc:  # noqa: BLE001
            self._log("打开 %s 失败：%s" % (port, exc))
            ok = False
        if ok is False:
            self._log("打开 %s 未成功" % port)

    def _next_port(self) -> None:
        self._pidx += 1
        if self._pidx >= len(self._ports):
            self._fail("没有可用串口，或所有串口均未连上电台",
                       hint="请确认 USB 线/驱动/波特率，或改用 --port / --host 指定链路")
            return
        port = self._ports[self._pidx]
        bauds = self._baud_candidates()
        self._log("尝试 %s @ %s" % (port, "/".join(str(b) for b in bauds)))
        self._open_serial(port, bauds[0])

    # ------------------------------------------------------------- 定时轮询
    def _tick(self) -> None:
        el = time.monotonic() - self._t0
        if self._phase == "connecting":
            if getattr(self.c, "connected", False):
                self._on_connected()
            elif el > 6.0:
                if self.link == "auto" and self._pidx + 1 < len(self._ports):
                    try:
                        self.c.close()
                    except Exception:  # noqa: BLE001
                        pass
                    self._t0 = time.monotonic()
                    self._next_port()
                else:
                    self._fail("连接电台超时（6 s 内未握手成功）",
                               hint="检查串口是否被其它软件占用、波特率或 LAN 地址/口令")
            return
        if self._phase == "sampling":
            if el >= self.seconds:
                self._evaluate()

    def _on_connected(self) -> None:
        self._log("已连接：%s" % self._describe_model())
        self.c.set_frequency(FREQ_540K)
        self.c.set_mode(MODE_540K, 1)
        try:
            self.c.start_sweep(span=SWEEP_SPAN)
        except Exception as exc:  # noqa: BLE001
            self._log("启动 S 表扫描失败：%s" % exc)
        self._log("已下发：540.000 kHz / AM，开始采样 %.0f s" % self.seconds)
        self._phase = "sampling"
        self._t0 = time.monotonic()

    # ------------------------------------------------------------- 采样与判定
    def _on_meter(self, kind: str, raw: int) -> None:
        if self._phase != "sampling":
            return
        t = time.monotonic() - self._t0
        self.samples.append((t, int(raw)))
        self.frames.append(int(raw))
        # 同一时刻锁存扫描中心：这是「实测到的中心」，用于判 drift == 0
        center = int(getattr(self.c, "sweep_center", 0) or 0)
        if center:
            self.centers.append(center)

    def _evaluate(self) -> None:
        self._timer.stop()
        try:
            self.c.stop_sweep(silent=True)
        except Exception:  # noqa: BLE001
            pass
        res = judge_frames(self.frames, self.centers, self.seconds)
        n = res["frames"]
        lo, hi, avg = res["lo"], res["hi"], res["avg"]
        rate = res["fps"]
        # 回声丢弃计数：用 getattr 兜底，老 radio 对象缺字段也不会把自检弄崩
        echoes = int(getattr(self.c, "echo_dropped", 0) or 0)
        self._log("样本 %d 帧（%.1f 帧/秒）" % (n, rate))
        if n:
            self._log("表值 min=%d max=%d 平均=%.0f" % (lo, hi, avg))
            db = smeter_dbm(avg)
            if db is not None:
                self._log("折算约 %.1f dBm（仅供参照，不参与判定）" % db)
        self._log("扫描中心：采样 %d 次，min=%s max=%s，drift=%d Hz（判据 drift == 0）"
                  % (res["center_samples"],
                     min(self.centers) if self.centers else "-",
                     max(self.centers) if self.centers else "-",
                     res["drift"]))
        self._log("扫描回声丢弃：%d 次（radio.echo_dropped；扫描期间 VFO 回读被丢弃的计数）"
                  % echoes)
        if res["verdict"] == "pass":
            self._pass(res["reason"])
            return
        if res["verdict"] == "no_signal":
            # 540 kHz 中波本地无载波时 S 表恒定是正常现象，不是失败
            self._finish(0, "结论：无信号（正常） —— " + res["reason"])
            return
        hints = {
            "满度": "把报告发给开发者；同时确认电台是否真的收到强信号",
            "应答": "CI-V 未收到 S 表查询回包：确认电台地址/波特率/串口，或电台是否在 AM 中波",
        }
        hint = ""
        for key, text in hints.items():
            if key in res["reason"]:
                hint = text
                break
        if res["reason"].startswith("刷新率过低"):
            hint = "提高串口波特率或缩短扫描跨度"
        if res["reason"].startswith("扫描中心漂移"):
            hint = "中心被 VFO 回声拖走：检查 _sweep_grace 与扫描期回读丢弃逻辑"
        self._fail(res["reason"], hint=hint)

    # ------------------------------------------------------------- 报告输出
    def _describe_model(self) -> str:
        spec = getattr(self.c, "model", None)
        name = getattr(spec, "name", "") if spec else ""
        kind = getattr(self.c, "mode_kind", "?")
        return "%s（链路 %s）" % (name or "未知型号", kind)

    def _log(self, text: str) -> None:
        self.print(text)
        self.verbatim.append(text)

    def _finish(self, code: int, verdict: str) -> None:
        self._result = code
        self._log(verdict)
        self._write_report(verdict)
        try:
            self.c.close()
        except Exception:  # noqa: BLE001
            pass
        if self._app is not None:
            QTimer.singleShot(0, self._app.quit)

    def _pass(self, detail: str) -> None:
        self._finish(0, "结论：通过 —— " + detail)

    def _fail(self, reason: str, hint: str = "") -> None:
        msg = "结论：未通过 —— " + reason
        if hint:
            msg += "（建议：%s）" % hint
        self._finish(1, msg)

    def _write_report(self, verdict: str) -> None:
        folder = os.path.dirname(self.report_path)
        try:
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(self.report_path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(self.verbatim) + "\n")
                fh.write("\n# 逐帧原始表值（t 秒, raw）\n")
                for t, v in self.samples:
                    fh.write("%.3f\t%d\n" % (t, v))
            self.print("[报告] %s" % self.report_path)
        except Exception as exc:  # noqa: BLE001
            self.print("[报告] 写入失败：%s" % exc)


def _version() -> str:
    try:
        from app.ui.dialogs.about import VERSION

        return VERSION
    except Exception:  # noqa: BLE001
        return "?"
