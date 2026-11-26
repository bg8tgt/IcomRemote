@echo off
chcp 65001 >nul
title 构建 IcomRemote（Win7-11 可用）安装包
cd /d "%~dp0.."

rem ===== 需要 Python 3.8（最后一个支持 Windows 7 的版本）=====
rem 本脚本默认使用 E:\pcbuild\Python38\python.exe；请按实际路径修改 PY
set "PY=E:\pcbuild\Python38\python.exe"
if not exist "%PY%" set "PY=python"

echo [1/5] 检查构建环境…
"%PY%" -c "import PyQt5.QtCore, PyInstaller, serial; print('PyQt5', PyQt5.QtCore.PYQT_VERSION_STR)" || (
  echo 缺少依赖，正在安装 PyQt5/pyserial/PyInstaller…
  "%PY%" -m pip install "PyQt5==5.15.2" "pyserial==3.5" "pyinstaller==5.13.2" || exit /b 1
)

echo [2/5] 打包主程序（onedir）…
rmdir /s /q dist_win7\IcomRemote 2>nul
"%PY%" -m PyInstaller --noconfirm --clean --windowed --name IcomRemote ^
  --distpath dist_win7 --workpath build_win7 ^
  --icon installer\icomremote.ico --version-file installer\version_app.txt ^
  --add-data "app\data;app\data" --hidden-import PyQt5.QtMultimedia app\main.py || exit /b 1

echo [3/5] 打包卸载程序…
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name Uninstall ^
  --icon installer\icomremote.ico --distpath dist_win7\_inst --workpath build_win7\_uninst ^
  installer\uninstall.py || exit /b 1

echo [4/5] 生成安装载荷…
"%PY%" installer\build_payload.py || exit /b 1

echo [5/5] 打包安装程序…
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name IcomRemote_Setup_1.0.1 ^
  --icon installer\icomremote.ico --version-file installer\version_setup.txt ^
  --add-data "installer\payload.zip;." ^
  --hidden-import tkinter --hidden-import tkinter.ttk --hidden-import tkinter.filedialog ^
  --distpath dist_win7 --workpath build_win7\_setup installer\setup.py || exit /b 1

"%PY%" tools\make_portable.py

echo.
echo 完成：
echo   安装包  dist_win7\IcomRemote_Setup_1.0.1.exe
echo   便携版  dist_win7\IcomRemote_Portable_1.0.1.zip
rem 双击运行时保留暂停；自动化构建可 set ICOMREMOTE_NO_PAUSE=1 跳过
if not defined ICOMREMOTE_NO_PAUSE pause
