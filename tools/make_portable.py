# -*- coding: utf-8 -*-
"""生成便携版 zip（解压即用，不写注册表）。"""
import os
import sys
import zipfile

def _app_ver():
    """从 installer/setup.py 读取 APP_VER，避免版本号两处维护导致错名。"""
    import io
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "installer", "setup.py")
    with io.open(path, "r", encoding="utf-8") as fh:
        m = re.search(r'APP_VER\s*=\s*"([^"]+)"', fh.read())
    return m.group(1) if m else "1.7.10"


VERSION = _app_ver()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "dist_win7", "IcomRemote")
OUT = os.path.join(ROOT, "dist_win7", "IcomRemote_Portable_%s.zip" % VERSION)


def main():
    if not os.path.isdir(SRC):
        print("找不到：" + SRC)
        return 1
    if os.path.exists(OUT):
        os.remove(OUT)
    n = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for root, _dirs, files in os.walk(SRC):
            for fn in files:
                full = os.path.join(root, fn)
                z.write(full, os.path.relpath(full, SRC))
                n += 1
    print("便携版：%s（%d 个文件，%.1f MB）" % (OUT, n, os.path.getsize(OUT) / 1048576.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
