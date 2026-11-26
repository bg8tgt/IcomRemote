# -*- coding: utf-8 -*-
"""艾可慕远程台 IcomRemote 卸载程序（Windows 7 SP1 ~ 11，x64）。

用法：
  Uninstall.exe            显示确认框后卸载
  Uninstall.exe /S         静默卸载
  Uninstall.exe /S --target <安装目录>    指定目录（由安装目录里的副本转入临时目录时使用）
"""
import json
import os
import shutil
import subprocess
import sys
import time

APP_NAME = "艾可慕远程台 IcomRemote"
APP_ID = "IcomRemote"
UNINST_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\IcomRemote"


def msg(text, title="卸载 " + APP_NAME, flags=0x00000040):
    try:
        import ctypes
        return ctypes.windll.user32.MessageBoxW(None, text, title, flags)
    except Exception:
        print(text)
        return 6


def appdata_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_ID)


def rm(path):
    def onerror(func, p, exc_info):
        try:
            os.chmod(p, 0o700)
            func(p)
        except Exception:
            pass
    try:
        if os.path.isfile(path):
            os.remove(path)
        elif os.path.isdir(path):
            shutil.rmtree(path, onerror=onerror)
    except Exception:
        pass


def arg_value(args, key):
    for i, a in enumerate(args):
        if a.lower() == key and i + 1 < len(args):
            return args[i + 1]
        if a.lower().startswith(key + "="):
            return a.split("=", 1)[1].strip('"')
    return None


def self_path():
    return sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)


def install_dir_from(args):
    t = arg_value(args, "--target")
    if t:
        return os.path.normpath(t)
    here = os.path.dirname(self_path())
    mf = os.path.join(here, "install_manifest.json")
    if os.path.isfile(mf):
        try:
            with open(mf, encoding="utf-8") as f:
                d = json.load(f)
            if d.get("install_dir"):
                return os.path.normpath(d["install_dir"])
        except Exception:
            pass
    return here


def clean_shortcuts():
    desk_dirs = [os.path.join(os.path.expanduser("~"), "Desktop"),
                 os.path.join(os.environ.get("USERPROFILE", ""), "Desktop"),
                 os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop")]
    for d in desk_dirs:
        for name in (APP_NAME + ".lnk", APP_NAME + ".cmd"):
            rm(os.path.join(d, name))
    sm = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                      "Microsoft", "Windows", "Start Menu", "Programs", APP_NAME)
    rm(sm)


def clean_registry():
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINST_KEY)
    except Exception:
        pass


def schedule_self_delete():
    me = self_path()
    try:
        subprocess.Popen('cmd /c ping -n 3 127.0.0.1 >nul & del /q "%s"' % me,
                         shell=True, creationflags=0x08000000)
    except Exception:
        pass


def main():
    args = sys.argv[1:]
    silent = any(a.lower() in ("/s", "--silent", "-s") for a in args)
    target = install_dir_from(args)

    if not silent:
        r = msg("确定要卸载“%s”吗？\n\n安装位置：%s\n用户设置：%s\n\n卸载后这些内容都会被删除。"
                % (APP_NAME, target, appdata_dir()), flags=0x00000004 | 0x00000020 | 0x00000100)
        if r != 6:
            return 0

    # Windows 无法删除"当前工作目录"所在的文件夹（资源管理器启动时 cwd 就是安装目录），
    # 先把自身工作目录切到临时目录，保证安装目录能被完整删除。
    temp_root = os.path.abspath(os.environ.get("TEMP", os.path.expanduser("~")))
    try:
        os.chdir(temp_root)
    except Exception:
        pass

    clean_shortcuts()
    clean_registry()
    rm(appdata_dir())

    me = self_path()
    my_dir = os.path.dirname(me)
    temp_cmp = os.path.normcase(temp_root)
    running_from_target = (getattr(sys, "frozen", False)
                           and os.path.normcase(os.path.abspath(my_dir)) == os.path.normcase(target))
    if running_from_target and not os.path.normcase(os.path.abspath(my_dir)).startswith(temp_cmp):
        # 自己在安装目录里（进程占用了 exe 与部分 DLL）：复制到临时目录，
        # 由临时副本在本人退出后删除整个安装目录。静默模式同样这么走。
        tmp = os.path.join(temp_root, "icomremote_uninst.exe")
        try:
            shutil.copy2(me, tmp)
            subprocess.Popen([tmp, "/S", "--target", target], cwd=temp_root, close_fds=True)
            return 0
        except Exception:
            pass
    # 重试删除：刚退出的进程可能还有文件句柄未释放
    for _ in range(6):
        rm(target)
        if not os.path.isdir(target):
            break
        time.sleep(0.5)

    if not silent:
        msg("“%s”已卸载完成。" % APP_NAME, flags=0x00000040)
    schedule_self_delete()
    return 0


if __name__ == "__main__":
    sys.exit(main())
