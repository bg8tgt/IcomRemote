@echo off
chcp 65001 >nul
title 艾可慕远程台 IcomRemote 中文版
setlocal enabledelayedexpansion
cd /d "%~dp0"

rem ---- 1. 找 Python ----
set "PY="
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if not defined PY (
  for %%P in (python.exe) do if not defined PY set "PY=%%~$PATH:P"
)
if not defined PY (
  echo [错误] 未找到 Python，请安装 Python 3.8 以上版本并勾选 "Add to PATH"。
  pause & exit /b 1
)

rem ---- 2. 检查依赖 ----
"%PY%" -c "import PyQt5" 2>nul
if errorlevel 1 (
  echo 首次运行，正在安装依赖（PyQt5 / pyserial / numpy）…
  "%PY%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络或手动执行：pip install -r requirements.txt
    pause & exit /b 1
  )
)

rem ---- 3. 修正 Qt 插件路径（安装路径含中文时 Qt 会自动探测失败）----
"%PY%" -c "import PyQt5,os,sys; p=os.path.join(os.path.dirname(PyQt5.__file__),'Qt5','plugins'); open(os.environ.get('TEMP','.')+'\\icomremote_qtpath.txt','w').write(p)" 2>nul
if exist "%TEMP%\icomremote_qtpath.txt" (
  set /p QT_PLUGIN_PATH=<"%TEMP%\icomremote_qtpath.txt"
  del "%TEMP%\icomremote_qtpath.txt" >nul 2>nul
)

rem ---- 4. 启动 ----
"%PY%" app\main.py %*
if errorlevel 1 pause
endlocal
