#!/usr/bin/env bash
set -e
cd "E:/逆向rs/IcomRemote"
PY='E:/pcbuild/Python38/python.exe'
export PYTHONUTF8=1
export QT_PLUGIN_PATH='E:/ESP32/逆向文件夹/pc_upgrade/.venv/Lib/site-packages/PyQt5/Qt5/plugins'
echo "=== 1 app ==="
"$PY" -m PyInstaller IcomRemote.spec --noconfirm > /tmp/c1.log 2>&1 || { echo FAIL1; tail -50 /tmp/c1.log; exit 1; }
echo "=== 2 sync ==="
rm -rf dist_win7/IcomRemote && cp -r dist/IcomRemote dist_win7/IcomRemote
ls -l dist_win7/IcomRemote/IcomRemote.exe
echo "=== 3 gate ==="
"$PY" installer/build_payload.py --check
echo "=== 4 payload ==="
"$PY" installer/build_payload.py
echo "=== 5 setup ==="
"$PY" -m PyInstaller IcomRemote_Setup_1.7.10.spec --noconfirm > /tmp/c5.log 2>&1 || { echo FAIL5; tail -50 /tmp/c5.log; exit 1; }
cp -f "dist/IcomRemote_Setup_1.7.10.exe" "dist_win7/IcomRemote_Setup_1.7.10.exe"
echo "=== 6 portable ==="
"$PY" tools/make_portable.py
echo "=== 7 result ==="
ls -l dist_win7/IcomRemote_Setup_1.7.10.exe dist_win7/IcomRemote_Portable_1.7.10.zip
echo BUILD_OK
