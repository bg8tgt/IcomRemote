# -*- coding: utf-8 -*-
"""连接对话框：网络连接 / 串口直连 / 演示模式。

记住上次使用的方式与参数（QSettings）；密码默认不保存，可勾选“记住密码”。
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from PyQt5.QtCore import QSettings, Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import theme

ORG = "IcomRemote"
APP = "IcomRemote"
BAUD_RATES = [4800, 9600, 19200, 38400, 57600, 115200]
AUTO_MODEL_TEXT = "自动识别（连接时探测）"
AUTO_BAUD_TEXT = "自动（建议）"


class ConnectDialog(QDialog):
    """三选一：网络 / 串口 / 演示。"""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.model_db = controller.model_db
        self._settings = QSettings(ORG, APP)

        self.connection_mode = "lan"        # lan / serial / demo
        self.host = "127.0.0.1"
        self.port = 50001
        self.user = ""
        self.password = ""
        self.serial_port = ""
        self.tunnel_proto = "tcp"
        self.tunnel_host = "127.0.0.1"
        self.tunnel_port = 4001
        self.baud = 0                       # 0 = 连接时自动探测波特率
        self.model_key = ""                 # "" = 连接时自动识别型号

        self.setWindowTitle("连接电台")
        self.setModal(True)
        self.resize(540, 470)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_network_tab(), "网络连接")
        self.tabs.addTab(self._build_serial_tab(), "串口直连")
        self.tabs.addTab(self._build_tunnel_tab(), "网络透传")
        self.tabs.addTab(self._build_demo_tab(), "演示模式")

        # 型号选择（三种方式共用）
        self.cmb_model = QComboBox()
        self.cmb_model.addItem(AUTO_MODEL_TEXT, "")
        for spec in self.model_db.all():
            self.cmb_model.addItem("%s（CI-V 0x%02X）" % (spec.name, spec.civ_addr), spec.key)
        self.lbl_model_info = QLabel("")
        self.lbl_model_info.setObjectName("hint")
        self.lbl_model_info.setWordWrap(True)

        model_box = QGroupBox("电台型号")
        form = QFormLayout(model_box)
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("型号", self.cmb_model)
        form.addRow("", self.lbl_model_info)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        ok_btn = buttons.button(QDialogButtonBox.Ok)
        ok_btn.setText("连接")
        ok_btn.setObjectName("primary")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(model_box)
        layout.addWidget(buttons)

        self.cmb_model.currentIndexChanged.connect(self._update_model_info)
        self._restore()
        self._update_model_info()
        self.tabs.currentChanged.connect(self._on_tab_changed)

    # ------------------------------------------------------------ 页码构建
    def _build_network_tab(self) -> QWidget:
        page = QWidget()
        self.edit_host = QLineEdit()
        self.edit_host.setPlaceholderText("例如 192.168.1.100 或 127.0.0.1")
        self.spin_port = QSpinBox()
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(50001)
        self.edit_user = QLineEdit()
        self.edit_user.setPlaceholderText("电台端设置的用户名（可留空）")
        self.edit_password = QLineEdit()
        self.edit_password.setEchoMode(QLineEdit.Password)
        self.edit_password.setPlaceholderText("电台端设置的密码（可留空）")
        self.chk_remember = QCheckBox("记住密码")

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("电台 IP", self.edit_host)
        form.addRow("控制端口", self.spin_port)
        form.addRow("用户名", self.edit_user)
        form.addRow("密码", self.edit_password)
        form.addRow("", self.chk_remember)

        hint = QLabel(
            "说明：ICOM 网络电台协议 使用 UDP 50001 作为控制端口，"
            "CI-V 与音频端口由电台在登录时下发（通常为 50002 / 50003）。\n"
            "型号选“自动识别”时，登录后会广播 CI-V 19 00 读取机型与地址；"
            "电台不支持时自动退回所选型号。"
        )
        hint.setWordWrap(True)
        hint.setObjectName("hint")
        hint.setStyleSheet("color: %s; font-size: 8pt;" % theme.TEXT_FAINT)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 14, 12, 12)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addStretch(1)
        return page

    def _build_serial_tab(self) -> QWidget:
        page = QWidget()
        self.cmb_serial = QComboBox()
        self.cmb_serial.setMinimumWidth(260)
        self.cmb_baud = QComboBox()
        self.cmb_baud.addItem(AUTO_BAUD_TEXT, 0)
        for baud in BAUD_RATES:
            self.cmb_baud.addItem("%d" % baud, baud)
        self.btn_refresh = QPushButton("刷新")
        self.btn_refresh.clicked.connect(self._refresh_ports)

        serial_row = QHBoxLayout()
        serial_row.setSpacing(6)
        serial_row.addWidget(self.cmb_serial, 1)
        serial_row.addWidget(self.btn_refresh)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("串口", serial_row)
        form.addRow("波特率", self.cmb_baud)

        hint = QLabel(
            "说明：串口直连需要 USB 线或 CI-V 转换器，请先在设备管理器确认端口号。\n"
            "波特率选“自动（建议）”时，会依次尝试 115200 / 19200 / 38400 / 9600 / 57600 / 4800，"
            "并用广播 19 00 自动识别型号与 CI-V 地址；全部失败时按 19200 尝试。"
        )
        hint.setWordWrap(True)
        hint.setObjectName("hint")
        hint.setStyleSheet("color: %s; font-size: 8pt;" % theme.TEXT_FAINT)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 14, 12, 12)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addStretch(1)
        return page

    def _build_tunnel_tab(self) -> QWidget:
        page = QWidget()
        self.edit_tun_host = QLineEdit()
        self.edit_tun_host.setPlaceholderText("串口服务器的 IP，例如 192.168.1.50")
        self.spin_tun_port = QSpinBox()
        self.spin_tun_port.setRange(1, 65535)
        self.spin_tun_port.setValue(4001)
        self.cmb_tun_proto = QComboBox()
        self.cmb_tun_proto.addItem("TCP（常见串口服务器）", "tcp")
        self.cmb_tun_proto.addItem("UDP（部分透传设备）", "udp")

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("服务器地址", self.edit_tun_host)
        form.addRow("端口", self.spin_tun_port)
        form.addRow("协议", self.cmb_tun_proto)

        hint = QLabel(
            "说明：网络透传 = 把 CI-V 帧原样发到“串口转网络”设备，不经过 Icom 的 LAN 协议。\n"
            "  · 常见设备：ser2net / ESP-Link / USR-TCP232 等 TCP Server（端口自定，默认 4001）；\n"
            "  · 易舟 DTrac / ESP32-S3 固件：TCP 4532 原始 CI-V 透传；\n"
            "  · 连上后会广播 19 00 自动识别型号与 CI-V 地址；断线会自动重连。\n"
            "与「网络连接」的区别：后者是 Icom 自己的 UDP 协议（含登录/音频），本页只走裸 CI-V。"
        )
        hint.setWordWrap(True)
        hint.setObjectName("hint")
        hint.setStyleSheet("color: %s; font-size: 8pt;" % theme.TEXT_FAINT)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 14, 12, 12)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addStretch(1)
        return page

    def _build_demo_tab(self) -> QWidget:
        page = QWidget()
        title = QLabel("离线演示模式")
        title.setObjectName("sectionTitle")
        title.setStyleSheet("color: %s; font-size: 12pt; font-weight: bold;" % theme.ACCENT)

        desc = QLabel(
            "在本机启动一台模拟电台（UDP 55001），不占用串口、不访问网络。\n\n"
            "演示模式下可以完整体验：频率调谐、模式切换、S 表摆动、"
            "频谱与瀑布、PTT 收发状态、记忆频道与各类设置。\n\n"
            "适合在没有电台或没有网络环境时熟悉界面。"
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("color: %s;" % theme.TEXT_DIM)

        self.lbl_demo_model = QLabel("")
        self.lbl_demo_model.setObjectName("hint")
        self.lbl_demo_model.setWordWrap(True)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 18, 16, 12)
        layout.addWidget(title)
        layout.addSpacing(6)
        layout.addWidget(desc)
        layout.addSpacing(10)
        layout.addWidget(self.lbl_demo_model)
        layout.addStretch(1)
        return page

    # ------------------------------------------------------------ 数据
    def _refresh_ports(self) -> None:
        current = self.cmb_serial.currentData()
        self.cmb_serial.clear()
        ports: List[Tuple[str, str]] = []
        try:
            ports = list(self.controller.available_ports() or [])
        except Exception:  # noqa: BLE001
            ports = []
        if not ports:
            self.cmb_serial.addItem("（未检测到可用串口）", "")
        else:
            for device, desc in ports:
                text = device if not desc else "%s  —  %s" % (device, desc)
                self.cmb_serial.addItem(text, device)
        if current:
            index = self.cmb_serial.findData(current)
            if index >= 0:
                self.cmb_serial.setCurrentIndex(index)

    def _restore(self) -> None:
        s = self._settings
        self.edit_host.setText(str(s.value("connect/host", "127.0.0.1")))
        self.edit_tun_host.setText(self.tunnel_host)
        self.spin_tun_port.setValue(self.tunnel_port)
        idx_proto = self.cmb_tun_proto.findData(self.tunnel_proto)
        self.cmb_tun_proto.setCurrentIndex(max(0, idx_proto))
        try:
            self.spin_port.setValue(int(s.value("connect/port", 50001)))
        except (TypeError, ValueError):
            self.spin_port.setValue(50001)
        self.edit_user.setText(str(s.value("connect/user", "")))
        remember = str(s.value("connect/remember", "0")) in ("1", "true", "True")
        self.chk_remember.setChecked(remember)
        if remember:
            self.edit_password.setText(str(s.value("connect/password", "")))

        # 波特率：默认“自动”，记住用户上次选择
        try:
            baud = int(s.value("connect/baud", 0))
        except (TypeError, ValueError):
            baud = 0
        index = self.cmb_baud.findData(baud)
        self.cmb_baud.setCurrentIndex(index if index >= 0 else 0)

        # 串口
        self._refresh_ports()
        saved_port = str(s.value("connect/serial_port", ""))
        if saved_port:
            idx = self.cmb_serial.findData(saved_port)
            if idx >= 0:
                self.cmb_serial.setCurrentIndex(idx)

        # 型号：首次默认“自动识别（连接时探测）”，记住用户上次选择
        saved_model = s.value("connect/model", None)
        model_key = "" if saved_model is None else str(saved_model)
        if model_key == "__auto__":
            model_key = ""
        idx = self.cmb_model.findData(model_key)
        self.cmb_model.setCurrentIndex(idx if idx >= 0 else 0)

        # 上次使用的页
        try:
            self.tunnel_host = str(s.value("connect/tunnel_host", "127.0.0.1"))
            self.tunnel_port = int(s.value("connect/tunnel_port", 4001) or 4001)
            self.tunnel_proto = str(s.value("connect/tunnel_proto", "tcp"))
            tab = int(s.value("connect/tab", 0))
        except (TypeError, ValueError):
            tab = 0
        self.tabs.setCurrentIndex(max(0, min(2, tab)))

    def _update_model_info(self) -> None:
        spec = self.model_db.get(self.cmb_model.currentData() or "")
        if spec is None:
            # “自动识别（连接时探测）”：连接后再确定型号与 CI-V 地址
            self.lbl_model_info.setText(
                "连接时向电台广播 CI-V 19 00，自动识别型号与 CI-V 地址；"
                "串口模式还会依次尝试各常见波特率。"
            )
            self.lbl_demo_model.setText(
                "演示模式将使用当前型号（默认 IC-7300）；"
                "需要指定型号时请在上方下拉框选择具体型号。"
            )
            return
        modes = "、".join(spec.supported_modes())
        self.lbl_model_info.setText(
            "CI-V 地址 0x%02X · 默认 %d baud · 支持模式：%s"
            % (spec.civ_addr, spec.default_baud(), modes)
        )
        self.lbl_demo_model.setText(
            "演示将模拟 %s（CI-V 0x%02X），可用模式：%s" % (spec.name, spec.civ_addr, modes)
        )

    def _on_tab_changed(self, index: int) -> None:
        # 演示页不需要型号下拉之外的操作，其余保持一致
        if index == 2:
            self._update_model_info()

    # ------------------------------------------------------------ 结果
    @property
    def model(self) -> Optional[str]:
        return self.cmb_model.currentData()

    def _on_accept(self) -> None:
        index = self.tabs.currentIndex()
        self.model_key = self.cmb_model.currentData() or ""
        if index == 0:
            host = self.edit_host.text().strip()
            if not host:
                QMessageBox.warning(self, "参数不完整", "请填写电台的 IP 地址。")
                self.edit_host.setFocus()
                return
            self.connection_mode = "lan"
            self.host = host
            self.port = int(self.spin_port.value())
            self.user = self.edit_user.text().strip()
            self.password = self.edit_password.text()
        elif index == 1:
            port = self.cmb_serial.currentData()
            if not port:
                QMessageBox.warning(self, "参数不完整", "未检测到可用串口，请确认设备已连接后点击“刷新”。")
                return
            self.connection_mode = "serial"
            self.serial_port = str(port)
            # 0 = 保存“自动”；打开串口时由 RadioController 依次探测
            self.baud = int(self.cmb_baud.currentData() or 0)
        elif index == 2:
            host = self.edit_tun_host.text().strip()
            if not host:
                QMessageBox.warning(self, "参数不完整", "请填写透传服务器地址。")
                self.edit_tun_host.setFocus()
                return
            self.connection_mode = "tunnel"
            self.tunnel_host = host
            self.tunnel_port = int(self.spin_tun_port.value())
            self.tunnel_proto = self.cmb_tun_proto.currentData() or "tcp"
        else:
            self.connection_mode = "demo"

        self._save()
        self.accept()

    def _save(self) -> None:
        s = self._settings
        s.setValue("connect/tab", int(self.tabs.currentIndex()))
        s.setValue("connect/host", self.host)
        s.setValue("connect/port", int(self.port))
        s.setValue("connect/user", self.user)
        s.setValue("connect/remember", "1" if self.chk_remember.isChecked() else "0")
        s.setValue("connect/password", self.password if self.chk_remember.isChecked() else "")
        s.setValue("connect/serial_port", self.serial_port)
        s.setValue("connect/tunnel_host", self.tunnel_host)
        s.setValue("connect/tunnel_port", int(self.tunnel_port))
        s.setValue("connect/tunnel_proto", self.tunnel_proto)
        s.setValue("connect/baud", int(self.baud))
        s.setValue("connect/model", self.model_key)
        s.sync()