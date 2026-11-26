# -*- coding: utf-8 -*-
"""艾可慕远程台 IcomRemote 中文版 —— 程序入口。

用法：
  python app/main.py                 正常启动
  python app/main.py --demo          直接进入离线演示模式
  python app/main.py --screenshot out.png
                                     离屏截图（自动进入演示模式，3 秒后抓图）
  python app/main.py --screenshot-dialogs [目录]
                                     生成 main.png / connect.png / settings.png
  python app/main.py --selftest 540am  自动连接电台做 540 kHz AM 实时自检（15 s 采样）
  python app/main.py --selftest 540am --demo
                                     离线演示链路自检（不接硬件）
"""

from __future__ import annotations

import argparse
import os
import sys
import time

# 允许从工程根目录以 “python app/main.py” 方式启动
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _prepare_qt_env() -> None:
    """安装路径含中文时 Qt 自动探测插件目录会失败，这里显式指定。"""
    if os.environ.get("QT_PLUGIN_PATH"):
        return
    try:
        import importlib.util

        spec = importlib.util.find_spec("PyQt5")
        if not spec or not spec.submodule_search_locations:
            return
        base = list(spec.submodule_search_locations)[0]
        plugin_dir = os.path.join(base, "Qt5", "plugins")
        if os.path.isdir(plugin_dir):
            os.environ["QT_PLUGIN_PATH"] = plugin_dir
    except Exception:  # noqa: BLE001
        pass


_prepare_qt_env()

from PyQt5.QtCore import QCoreApplication, Qt, QTimer  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from app.core.models import ModelDatabase  # noqa: E402
from app.core.radio import RadioController  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.theme import apply_theme  # noqa: E402

APP_NAME = "艾可慕远程台 IcomRemote 中文版"


def _grab(widget, path: str) -> bool:
    """把控件保存成 PNG，返回是否成功。"""
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    ok = bool(widget.grab().save(path))
    print("[截图] %s -> %s" % ("成功" if ok else "失败", path), flush=True)
    return ok


def _start_demo_if_needed(window: MainWindow) -> None:
    if getattr(window.controller, "mode_kind", "none") == "none":
        window.start_demo_mode()


def _wait_connected(app: QApplication, window: MainWindow, callback, timeout_ms: int = 10000) -> None:
    """等待演示模式真正连上（核心握手有随机延迟），成功或超时后回调。"""
    started = time.monotonic()

    def poll() -> None:
        if window.controller.connected:
            print("[状态] 演示模式已连接", flush=True)
            callback(True)
            return
        if (time.monotonic() - started) * 1000 >= timeout_ms:
            print("[状态] 演示模式连接超时，按当前界面截图", flush=True)
            callback(False)
            return
        QTimer.singleShot(200, poll)

    QTimer.singleShot(300, poll)


def run_single_screenshot(app: QApplication, window: MainWindow, path: str) -> int:
    window.resize(1280, 800)
    window.show()
    _start_demo_if_needed(window)

    def finish(_ok: bool = True) -> None:
        app.processEvents()
        _grab(window, path)
        window.close()
        app.quit()

    def settled(_ok: bool = True) -> None:
        # 多等一会儿，让 S 表指针、频谱与瀑布都有数据
        QTimer.singleShot(1500, finish)

    _wait_connected(app, window, lambda ok: QTimer.singleShot(1400, lambda: settled(ok)))
    return app.exec_()


def run_screenshot_dialogs(app: QApplication, window: MainWindow, outdir: str) -> int:
    from app.ui.dialogs.connect import ConnectDialog
    from app.ui.dialogs.settings import SettingsDialog

    outdir = os.path.abspath(outdir)
    os.makedirs(outdir, exist_ok=True)
    window.resize(1280, 800)
    window.show()
    _start_demo_if_needed(window)

    def step_settings() -> None:
        dlg = SettingsDialog(window.controller, window, start_tab=0)
        dlg.show()
        dlg.resize(560, 500)
        app.processEvents()

        def finish_settings() -> None:
            app.processEvents()
            _grab(dlg, os.path.join(outdir, "settings.png"))
            dlg.close()
            window.close()
            app.quit()

        QTimer.singleShot(600, finish_settings)

    def step_connect() -> None:
        dlg = ConnectDialog(window.controller, window)
        dlg.show()
        dlg.resize(560, 490)
        app.processEvents()

        def finish_connect() -> None:
            app.processEvents()
            _grab(dlg, os.path.join(outdir, "connect.png"))
            dlg.close()
            QTimer.singleShot(300, step_settings)

        QTimer.singleShot(600, finish_connect)

    def step_main(_ok: bool) -> None:
        app.processEvents()
        _grab(window, os.path.join(outdir, "main.png"))
        QTimer.singleShot(400, step_connect)

    _wait_connected(app, window, lambda ok: QTimer.singleShot(1400, lambda: step_main(ok)))
    return app.exec_()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--demo", action="store_true", help="启动后直接进入离线演示模式")
    parser.add_argument("--screenshot", metavar="PNG", help="离屏截图到指定文件后退出")
    parser.add_argument(
        "--screenshot-dialogs",
        nargs="?",
        const=os.path.join(ROOT, "docs", "screens"),
        metavar="DIR",
        help="生成 main.png / connect.png / settings.png 到指定目录",
    )
    parser.add_argument("--selftest", nargs="?", const="540am", metavar="CASE",
                        help="自动连接电台后按 540 kHz AM 工况采样自检，打印并落盘报告")
    parser.add_argument("--port", help="自检用串口，如 COM3（缺省自动探测）")
    parser.add_argument("--baud", type=int, default=0, help="自检用波特率")
    parser.add_argument("--model", help="自检用型号 key，如 ic7100")
    parser.add_argument("--host", help="自检用 LAN 电台地址")
    parser.add_argument("--lan-port", type=int, default=50001, help="LAN 控制端口")
    parser.add_argument("--lan-user", default="", help="LAN 用户名")
    parser.add_argument("--lan-pass", default="", help="LAN 口令")
    parser.add_argument("--seconds", type=float, default=15.0, help="自检采样时长")
    parser.add_argument("--report", help="自检报告路径")
    args = parser.parse_args(argv)

    QCoreApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QCoreApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("IcomRemote")
    app.setApplicationDisplayName(APP_NAME)
    apply_theme(app)

    model_db = ModelDatabase()
    controller = RadioController(model_db)
    window = MainWindow(controller)
    window.setWindowTitle(APP_NAME)

    if args.selftest:
        from app.core.selftest import Selftest540

        test = Selftest540(
            controller,
            seconds=args.seconds,
            serial_port=args.port,
            baud=args.baud,
            model_key=args.model,
            host=args.host,
            lan_port=args.lan_port,
            user=args.lan_user,
            password=args.lan_pass,
            use_demo=args.demo,
            report_path=args.report,
        )
        code = test.run(app)
        window.close()
        return code

    if args.demo:
        window.start_demo_mode()

    if args.screenshot:
        return run_single_screenshot(app, window, args.screenshot)
    if args.screenshot_dialogs:
        return run_screenshot_dialogs(app, window, args.screenshot_dialogs)

    window.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())