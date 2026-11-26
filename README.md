# IcomRemote 发布产物

本分支只存放**安装包**，源码在 `main` 分支。这样 `main` 不会被上百 MB 的二进制污染。

## 1.7.11（当前）

| 文件 | 大小 | 说明 |
|---|---|---|
| `1.7.11/IcomRemote_Setup_1.7.11.exe` | 54.3 MB | 安装版，Windows 7 SP1–11 (64 位) |
| `1.7.11/IcomRemote_Portable_1.7.11.zip` | 39.4 MB | 便携版，解压即用 |

安装：双击 setup，可选安装路径；静默安装
`IcomRemote_Setup_1.7.11.exe /S /DIR="D:\Apps\IcomRemote" /NODESKTOP /NOSTARTMENU`

运行时依赖已全部打包（Qt 插件、VC++ 运行库、pyserial），**目标机器无需另装任何运行库**。

## 版本说明

- 1.7.11：打包完整性 + 文档随包安装（应用代码同 1.7.10）
- 1.7.10：修界面卡死与瀑布不显示；扫描中心改会话级锁存
- 1.7.9：频谱源选择真正生效
- 1.7.7：扫描中心锁存首次真机验证（IC-7100 / 540 kHz AM / drift=0）

逐版本明细见 `main` 分支的 `CHANGELOG.md`。
