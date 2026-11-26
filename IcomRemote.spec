# -*- mode: python ; coding: utf-8 -*-
"""IcomRemote 1.7.11 打包规格。

与 1.7.10 的区别只在「打包完整性」：
  * hiddenimports 显式声明 pyserial 及其子模块 —— PyInstaller 的自动分析有时漏掉
    serial.tools.list_ports_windows，表现为打包后「串口列表为空」；
  * datas 把 README / CHANGELOG / 审核报告 / 测试约定 一并装进安装目录，
    装完能在安装目录 docs\ 下直接查文档。
"""

block_cipher = None

a = Analysis(
    ['app\\main.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('app/data', 'app/data'),
        ('README.md', '.'),
        ('CHANGELOG.md', '.'),
        ('docs/测试约定.md', 'docs'),
        ('docs/审核报告-1.7.10.md', 'docs'),
    ],
    hiddenimports=[
        'PyQt5.QtMultimedia',
        'serial',
        'serial.tools',
        'serial.tools.list_ports',
        'serial.tools.list_ports_windows',
        'asyncio',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='IcomRemote',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version='installer\\version_app.txt',
    icon=['installer\\icomremote.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='IcomRemote',
)
