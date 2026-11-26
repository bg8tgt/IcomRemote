#!/usr/bin/env bash
set -e
cd "E:/逆向rs/IcomRemote"
PY='E:/pcbuild/Python38/python.exe'
export PYTHONUTF8=1
export QT_PLUGIN_PATH='E:/ESP32/逆向文件夹/pc_upgrade/.venv/Lib/site-packages/PyQt5/Qt5/plugins'
echo "=== 0 preflight ==="
ls -l dist_win7/_inst/Uninstall.exe 2>/dev/null || echo "MISSING dist_win7/_inst/Uninstall.exe"
ls -l dist_win7/IcomRemote/_inst/Uninstall.exe 2>/dev/null || echo "MISSING dist_win7/IcomRemote/_inst/Uninstall.exe"
echo "=== 1 PyInstaller app ==="
"$PY" -m PyInstaller IcomRemote.spec --noconfirm > /tmp/b1.log 2>&1 || { echo FAIL1; tail -50 /tmp/b1.log; exit 1; }
echo "app built"; ls -l dist/IcomRemote/IcomRemote.exe
echo "=== 2 sync dist_win7/IcomRemote ==="
rm -rf dist_win7/IcomRemote
cp -r dist/IcomRemote dist_win7/IcomRemote
ls -l dist_win7/IcomRemote/IcomRemote.exe
echo "=== 3 version gate ==="
"$PY" installer/build_payload.py --check
echo "=== 4 payload ==="
"$PY" installer/build_payload.py
echo "=== 5 setup exe ==="
"$PY" -m PyInstaller IcomRemote_Setup_1.7.9.spec --noconfirm > /tmp/b5.log 2>&1 || { echo FAIL5; tail -50 /tmp/b5.log; exit 1; }
cp -f "dist/IcomRemote_Setup_1.7.9.exe" "dist_win7/IcomRemote_Setup_1.7.9.exe"
echo "=== 6 portable ==="
"$PY" tools/make_portable.py
echo "=== 7 result ==="
ls -l dist_win7/IcomRemote_Setup_1.7.9.exe dist_win7/IcomRemote_Portable_1.7.9.zip
echo "BUILD_OK"
