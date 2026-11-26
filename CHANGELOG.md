# 更新日志 · IcomRemote（艾可慕远程台 中文版）

本文件记录每个版本的**改动与验证方式**。凡是标注「真机」的条目，都在 IC-7100（COM2 / 19200 / CI-V 0x88）
上实际跑过；标注「单测」的条目只有自动化测试支撑。

---

## 1.7.11（2026-11-01）

> **只是打包变更，应用程序代码与 1.7.10 完全相同**（`app/` 未改，单测仍是 110 项全过）。

### 打包完整性
- `IcomRemote.spec` 显式声明运行时依赖：`serial` / `serial.tools` /
  `serial.tools.list_ports` / `serial.tools.list_ports_windows` / `asyncio` / `PyQt5.QtMultimedia`。
  此前依赖 PyInstaller 自动分析，`serial.tools.list_ports_windows` 有被漏掉的风险，
  现场表现为「串口列表为空、只能手输 COM 口」。
- 文档随包安装：`README.md`、`CHANGELOG.md`、`docs/测试约定.md`、`docs/审核报告-1.7.10.md`
  现在会装进安装目录，装完可直接查阅（此前只在源码仓库里）。
- 复核运行时自带的 Qt 插件与系统库（见下），确认无需用户额外安装任何东西。

### 随包内容复核
| 类别 | 内容 | 状态 |
|---|---|---|
| Qt 平台插件 | `platforms/qwindows.dll`、`qoffscreen`、`qminimal`、`qwebgl` | 已在包内 |
| Qt 图片格式 | `qsvg`、`qjpeg`、`qgif`、`qwebp`、`qico`、`qtiff` 等 9 个 | 已在包内 |
| Qt 音频后端 | `qtaudio_wasapi.dll`、`qtaudio_windows.dll` | 已在包内 |
| Qt 运行库 | `Qt5Core/Gui/Widgets/Network/Multimedia`、`opengl32sw`、`libEGL/libGLESv2` | 已在包内 |
| VC++ 运行库 | `VCRUNTIME140.dll`、`VCRUNTIME140_1.dll`、`ucrtbase.dll`、`api-ms-win-*` | 已在包内（免装 vc_redist） |
| Python 依赖 | `pyserial`（串口）、标准库 `asyncio`；**不使用 numpy** | 已在包内 |

---

## 1.7.10（2026-11-01）

### 修复
- **界面严重卡死 / 瀑布图看不见**：S 表扫描的「中间帧」会被 `SpectrumWidget.set_preview` 按
  瀑布刷新率（默认 20 行/秒）推进瀑布。快速模式下每帧有 36 个中间帧，等于每秒往瀑布塞 20 行
  **未扫完的数据**，同时每秒触发约 20 次全画布重绘（1200×520）。结果是瀑布变成滚动糊噪声、
  UI 线程被绘制压死。
  - `spectrum.py`：`set_preview` 不再碰瀑布，只更新曲线；瀑布只由完整帧推进。
  - `sweep.py`：中间帧节流由「每个频点」改为「每帧最多 4 个」。
- **扫描每帧都下发频率复位**：`_on_sweep_state(False)` 是**每帧**回调，旧代码在里面做
  `set_frequency(540000)` + `set_step(1000)`，等于每帧一次电台指令 + 回读 + 设置写入 + 重绘。
  改为只有「这次结束后不再自动重扫」时才复位。
- **扫描中心逐帧漂移（1.7.9 引入）**：`_on_frequency` 在扫描期间把 VFO 回读写进了
  `controller.user_freq`，而扫描中心取自该字段 → 第一帧中心 540 kHz，扫完后中心变成最后一个
  扫频点，逐帧向外跑。删除该写入，并新增 `app/core/sweep_center.py`（会话级中心锁存）。

### 测试
- 新增 `tests/test_sweep_center.py`（7 项）与 `tools/_probe_wf.py`（离屏瀑布探针）。
- 全量 **110 项通过**（原 103 项 + 7 项）。
- 探针实测：20 次中间帧 → 瀑布 +0 行；5 次整帧 → +5 行；整帧渲染 0.54 ms。

---

## 1.7.9（2026-11-01）

### 修复
- **「内部频谱」选项此前是死的**：`_set_spectrum_source` 白名单只有 `sweep`/`sdr`，
  任何其它值（含 `internal`）被**静默改写为 `audio`**；菜单里也没有 `internal` 项；
  `_on_spectrum_mode` 把 `internal` 映射成空串，所以界面不显示源名。
  现已补齐白名单、菜单项「频谱来源：内部频谱（27 00）」、`request_scope()` 通路、
  不支持时的回退提示与标题显示。
- **扫描期间界面频率乱跳**：`_on_frequency` 改为在**界面写入层**屏蔽扫描期的 VFO 回读
  （不是在收包层丢包，`radio.py` 未改动）。

### 测试
- 全量 **110 项通过**；型号门禁 `1.7.9 = 1.7.9.0`；静默安装复验通过。

---

## 1.7.8（2026-11-01）

### 新增
- `app/core/freq_axis.py`：频率轴纯逻辑（刻度/文本/归一化），频谱网格与峰标改用它。
- `app/core/selftest.py` 判据重写：`judge_frames()` 纯逻辑，判据 = `drift == 0 且 fps >= 8 且 frames > 0`；
  `lo == hi`（整帧表值恒定）判「无信号（正常）」，不计失败。
- `tests/test_selftest_criteria.py`（12 项）、`tests/test_freq_axis.py`（5 项）。
- `radio.py` 新增 `echo_dropped` 计数，报告里显示「扫描回声丢弃：N 次」。

### 修复
- `FreqDisplay.set_step` 的持久化从不生效（`if self.step() != hz` 恒为假导致 `setValue` 从不执行），
  改为无条件写入；`tests/test_step_stability.py`（8 项）。

---

## 1.7.7（2026-10-31）

### 修复
- 扫描回声被当成用户频率：频谱中心不再从实时 VFO 派生，锁在用户设定的中心频率。
- **真机验证**：IC-7100 / COM2 / 540 kHz AM，自检 158 帧 10.5 fps，`drift = 0`。

---

## 版本对照

| 版本 | 主题 | 单测 |
|---|---|---|
| 1.7.11 | 打包完整性：依赖显式声明 + 文档随包 | 110 |
| 1.7.10 | 修界面卡死 / 瀑布灌爆 / 中心漂移 | 110 |
| 1.7.9 | 频谱源选择真正生效；界面层屏蔽 VFO 回读 | 110 |
| 1.7.8 | 频率轴模块化；自检判据可测 | 103 |
| 1.7.7 | 扫描中心锁存（真机 drift=0） | 78 |
