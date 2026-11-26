# -*- coding: utf-8 -*-
"""打包安装载荷：app 运行目录 + Uninstall.exe -> installer/payload.zip

注意（血的教训）：IcomRemote.spec 没有覆盖 distpath，onedir 产物落在 dist/IcomRemote；
本脚本与 tools/make_portable.py 读的却是 dist_win7/IcomRemote。两者不同步时，
安装包里会静静装进"上一版的旧程序"——版本号看着对，实际跑的是旧代码。
因此这里加了版本门禁：app 可执行文件的 FileVersion 必须与 installer/setup.py 的
APP_VER 一致，否则拒绝打包（返回码 2）。
"""
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_DIR = os.path.join(ROOT, "dist_win7", "IcomRemote")
APP_EXE = os.path.join(APP_DIR, "IcomRemote.exe")
UNINST = os.path.join(ROOT, "dist_win7", "_inst", "Uninstall.exe")
OUT = os.path.join(ROOT, "installer", "payload.zip")

_VER_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+")


def exe_file_version(path):
    """读 PE 版本资源里的 FileVersion，返回 'a.b.c.d'；读不到返回 None。

    不走 ctypes/version.dll（本机实测取回的数值不可信），直接在文件里找
    版本资源中 "FileVersion" 这个 UTF-16 键，再取紧随其后的值字符串。
    """
    try:
        with open(path, "rb") as f:
            data = f.read()
    except Exception:  # noqa: BLE001
        return None
    key = "FileVersion".encode("utf-16-le")
    start = 0
    while True:
        i = data.find(key, start)
        if i < 0:
            return None
        start = i + 1
        p = i + len(key)
        for off in (0, 2, 4, 6):
            try:
                text = data[p + off:p + off + 160].decode("utf-16-le", "ignore")
            except Exception:  # noqa: BLE001
                continue
            text = text.lstrip("\x00\x01\x02\x03 ")
            m = _VER_RE.match(text)
            if m:
                return m.group(0)
    return None


def app_ver():
    """从 installer/setup.py 取 APP_VER（唯一真源）。"""
    path = os.path.join(ROOT, "installer", "setup.py")
    try:
        with open(path, "r", encoding="utf-8") as f:
            m = re.search(r"APP_VER\s*=\s*[\"']([0-9.]+)[\"']", f.read())
        return m.group(1) if m else None
    except Exception:  # noqa: BLE001
        return None


def check_version():
    """返回 (ok, 说明)。"""
    want = app_ver()
    got = exe_file_version(APP_EXE)
    if got is None:
        return True, "无法读取版本资源，跳过版本门禁（%s）" % APP_EXE
    if not want:
        return True, "无法读取 APP_VER，跳过版本门禁"
    if not got.startswith(want + "."):
        return False, (
            "版本不一致：安装器声明 %s，但 %s 实际是 %s。\n"
            "  先把新构建同步过去再打包：\n"
            "    rm -rf dist_win7/IcomRemote && cp -r dist/IcomRemote dist_win7/IcomRemote"
            % (want, APP_EXE, got))
    return True, "版本门禁通过：安装器 %s = 应用 %s" % (want, got)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    check_only = "--check" in argv
    if not os.path.isdir(APP_DIR):
        print("找不到应用目录：" + APP_DIR)
        return 1
    if not os.path.isfile(APP_EXE):
        print("找不到主程序：" + APP_EXE)
        return 1
    ok, msg = check_version()
    print(msg)
    if not ok:
        return 2
    if check_only:
        return 0
    if not os.path.isfile(UNINST):
        print("找不到卸载程序：" + UNINST)
        return 1
    if os.path.isfile(OUT):
        os.remove(OUT)
    count = 0
    total = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for root, _dirs, files in os.walk(APP_DIR):
            for fn in files:
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, APP_DIR)
                z.write(full, rel)
                count += 1
                total += os.path.getsize(full)
        z.write(UNINST, "Uninstall.exe")
        count += 1
    size = os.path.getsize(OUT)
    print("payload.zip: %d 个文件，原始 %.1f MB，压缩后 %.1f MB"
          % (count, total / 1048576.0, size / 1048576.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
