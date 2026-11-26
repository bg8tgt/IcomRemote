@echo off
chcp 65001 >nul
title 打包 IcomRemote 为 exe
cd /d "%~dp0.."

set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY for %%P in (python.exe) do if not defined PY set "PY=%%~$PATH:P"
if not defined PY (echo [错误] 未找到 Python & pause & exit /b 1)

echo [1/3] 检查 PyInstaller…
"%PY%" -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
  echo 正在安装 PyInstaller…
  "%PY%" -m pip install pyinstaller
)

echo [2/3] 开始打包（onedir，首次约 1-3 分钟）…
"%PY%" -m PyInstaller --noconfirm --clean --windowed ^
  --name IcomRemote ^
  --add-data "app\data;app\data" ^
  --hidden-import PyQt5.QtMultimedia ^
  app\main.py
if errorlevel 1 (echo [错误] 打包失败 & pause & exit /b 1)

echo [3/3] 完成：dist\IcomRemote\IcomRemote.exe
pause
