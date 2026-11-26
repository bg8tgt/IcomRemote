#!/usr/bin/env bash
set -e
cd "E:/逆向rs/IcomRemote"
PY='E:/pcbuild/Python38/python.exe'
export PYTHONUTF8=1
export QT_PLUGIN_PATH='E:/ESP32/逆向文件夹/pc_upgrade/.venv/Lib/site-packages/PyQt5/Qt5/plugins'
echo "=== 1 app ==="
"$PY" -m PyInstaller IcomRemote.spec --noconfirm > /tmp/d1.log 2>&1 || { echo FAIL1; tail -60 /tmp/d1.log; exit 1; }
grep -i "ERROR\|missing module named serial" /tmp/d1.log | head -10 || true
echo "=== 2 sync ==="
rm -rf dist_win7/IcomRemote && cp -r dist/IcomRemote dist_win7/IcomRemote
ls -l dist_win7/IcomRemote/IcomRemote.exe
ls -l "dist_win7/IcomRemote/docs" 2>/dev/null || echo "NO docs dir"
echo "=== 3 gate ==="
"$PY" installer/build_payload.py --check
echo "=== 4 payload ==="
"$PY" installer/build_payload.py
echo "=== 5 setup ==="
"$PY" -m PyInstaller IcomRemote_Setup_1.7.11.spec --noconfirm > /tmp/d5.log 2>&1 || { echo FAIL5; tail -60 /tmp/d5.log; exit 1; }
cp -f "dist/IcomRemote_Setup_1.7.11.exe" "dist_win7/IcomRemote_Setup_1.7.11.exe"
echo "=== 6 portable ==="
"$PY" tools/make_portable.py
echo "=== 7 result ==="
ls -l dist_win7/IcomRemote_Setup_1.7.11.exe dist_win7/IcomRemote_Portable_1.7.11.zip
echo BUILD_OK
