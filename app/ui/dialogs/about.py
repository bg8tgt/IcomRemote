# -*- coding: utf-8 -*-
"""关于对话框。"""

from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QLabel,
    QVBoxLayout,
)

from .. import theme

APP_TITLE = "艾可慕远程台 IcomRemote 中文版"
VERSION = "1.7.11"


class AboutDialog(QDialog):
    """软件信息。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("关于")
        self.setModal(True)
        self.setMinimumWidth(460)

        title = QLabel(APP_TITLE)
        title.setStyleSheet(
            "color: %s; font-size: 15pt; font-weight: bold;" % theme.ACCENT
        )
        title.setAlignment(Qt.AlignCenter)

        version = QLabel("版本 %s" % VERSION)
        version.setAlignment(Qt.AlignCenter)
        version.setStyleSheet("color: %s;" % theme.TEXT_DIM)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: %s;" % theme.BORDER)

        body = QLabel(
            "独立实现的中文业余电台远程控制台，协议按公开 CI-V 规范与网络电台"
            "报文格式自行编写，不包含任何第三方程序代码或资源文件。\n\n"
            "· 全中文界面，覆盖网络连接、串口直连、网络透传与离线演示\n"
            "· 型号库由本项目自行维护（CI-V 地址 / 波特率 / 频率范围 / 频谱跨度）\n"
            "· 支持频率 / 模式 / 滤波 / 前置放大 / 衰减 / AGC / NB / NR / 陷波\n"
            "· 支持频谱与瀑布（内置频谱、音频频谱、外部 SDR、S 表扫描四种来源）\n"
            "· 支持 S 表 / 功率 / 驻波 / ALC / 压缩表头，记忆频道（含亚音与中继偏移）\n"
            "· 支持语音记忆、CW 键控、录音回放、频率扫描\n"
            "· 可作为服务器，把本机电台通过 ICOM 网络电台协议发布到局域网\n"
            "· 不含任何注册、序列号或授权校验\n\n"
            "所有界面与协议栈代码为本项目编写；型号参数表经授权参考原始软件资料。"
        )
        body.setWordWrap(True)
        body.setStyleSheet("color: %s; line-height: 150%%;" % theme.TEXT)

        footer = QLabel("仅供个人学习与自用，请遵守所在地区的无线电管理法规。")
        footer.setWordWrap(True)
        footer.setAlignment(Qt.AlignCenter)
        footer.setStyleSheet("color: %s; font-size: 8pt;" % theme.TEXT_FAINT)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok, self)
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.accepted.connect(self.accept)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(version)
        layout.addWidget(line)
        layout.addWidget(body)
        layout.addSpacing(6)
        layout.addWidget(footer)
        layout.addWidget(buttons)
