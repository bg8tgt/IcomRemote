# -*- coding: utf-8 -*-
"""记忆频道列表：名称 / 频率 / 模式，双击应用，右键新增/编辑/删除。

数据保存在 QSettings（键 memory/channels，JSON 文本），随应用退出保留。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import List, Optional

from PyQt5.QtCore import QSettings, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .mode_panel import MODES

ORG = "IcomRemote"
APP = "IcomRemote"
KEY = "memory/channels"

DEFAULT_CHANNELS = [
    ("40m 频段", 7_074_000, "USB"),
    ("20m 频段", 14_074_000, "USB"),
    ("15m 频段", 21_074_000, "USB"),
    ("80m 频段", 3_573_000, "LSB"),
    ("10m 频段", 28_074_000, "USB"),
    ("6m 频段", 50_313_000, "USB"),
    ("2m 频段", 144_174_000, "USB"),
]


@dataclass
class MemoryChannel:
    name: str
    freq: int
    mode: str
    tone_hz: float = 0.0      # 0 = 关闭亚音
    offset_hz: int = 0        # 0 = 单频；其它为 ± 中继偏移

    def to_dict(self) -> dict:
        return {"name": self.name, "freq": int(self.freq), "mode": self.mode,
                "tone_hz": float(self.tone_hz), "offset_hz": int(self.offset_hz)}

    @staticmethod
    def from_dict(data: dict) -> "MemoryChannel":
        return MemoryChannel(
            name=str(data.get("name", "")),
            freq=int(data.get("freq", 0)),
            mode=str(data.get("mode", "USB")).upper(),
            tone_hz=float(data.get("tone_hz", 0) or 0),
            offset_hz=int(data.get("offset_hz", 0) or 0),
        )


def format_frequency(hz: int) -> str:
    """14.074.000 分组格式（与频率显示一致）。"""
    s = str(max(0, int(hz)))
    if len(s) < 7:
        s = s.rjust(7, "0")
    groups: List[str] = []
    while s:
        groups.insert(0, s[-3:])
        s = s[:-3]
    return ".".join(groups)


class MemoryDialog(QDialog):
    """新增 / 编辑记忆频道。"""

    MODE_NAMES = [name for name, _code in MODES]

    def __init__(self, parent=None, channel: Optional[MemoryChannel] = None,
                 default_freq: int = 14_074_000, default_mode: str = "USB"):
        super().__init__(parent)
        self.setWindowTitle("编辑记忆频道" if channel else "新增记忆频道")
        self.setModal(True)
        self.setMinimumWidth(360)

        ch = channel or MemoryChannel("", default_freq, default_mode)

        self.edit_name = QLineEdit(ch.name)
        self.edit_name.setPlaceholderText("例如：20m 频段")
        self.spin_freq = QDoubleSpinBox()
        self.spin_freq.setDecimals(6)
        self.spin_freq.setRange(0.03, 1300.0)
        self.spin_freq.setSingleStep(0.001)
        self.spin_freq.setSuffix(" MHz")
        self.spin_freq.setValue(max(0.03, ch.freq / 1_000_000.0))
        self.cmb_tone = QComboBox()
        self.cmb_tone.addItem("关闭亚音", 0.0)
        for t in (67.0, 71.9, 77.0, 82.5, 88.5, 100.0, 103.5, 107.2, 110.9, 114.8,
                  123.0, 131.8, 136.5, 141.3, 146.2, 156.7, 165.5, 173.8, 179.9, 186.2,
                  192.8, 203.5, 218.1, 225.7, 233.6, 241.8, 250.3):
            self.cmb_tone.addItem("%.1f Hz" % t, t)
        self.spin_offset = QDoubleSpinBox()
        self.spin_offset.setRange(-49.999, 49.999)
        self.spin_offset.setDecimals(3)
        self.spin_offset.setSuffix(" MHz")
        self.spin_offset.setToolTip("0 = 单频（不打中继）；正/负为中继偏移")
        self.cmb_mode = QComboBox()
        for name in self.MODE_NAMES:
            self.cmb_mode.addItem(name)
        if ch.mode in self.MODE_NAMES:
            self.cmb_mode.setCurrentText(ch.mode)
        idx_t = self.cmb_tone.findData(float(getattr(ch, "tone_hz", 0.0) or 0.0))
        self.cmb_tone.setCurrentIndex(max(0, idx_t))
        self.spin_offset.setValue(int(getattr(ch, "offset_hz", 0) or 0) / 1e6)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("名称", self.edit_name)
        form.addRow("频率", self.spin_freq)
        form.addRow("模式", self.cmb_mode)
        form.addRow("亚音", self.cmb_tone)
        form.addRow("中继偏移", self.spin_offset)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _on_accept(self) -> None:
        if not self.edit_name.text().strip():
            self.edit_name.setText("%.6f MHz" % self.spin_freq.value())
        self.accept()

    def channel(self) -> MemoryChannel:
        hz = int(round(self.spin_freq.value() * 1_000_000))
        return MemoryChannel(
            name=self.edit_name.text().strip() or format_frequency(hz),
            freq=hz,
            mode=self.cmb_mode.currentText(),
            tone_hz=float(self.cmb_tone.currentData() or 0.0),
            offset_hz=int(round(self.spin_offset.value() * 1e6)),
        )


class MemoryList(QWidget):
    """记忆频道面板。"""

    channelActivated = pyqtSignal(int, str)   # 频率 Hz, 模式名

    def __init__(self, parent=None):
        super().__init__(parent)
        self._settings = QSettings(ORG, APP)
        self._channels: List[MemoryChannel] = self._load()
        self._current_freq = 14_074_000
        self._current_mode = "USB"

        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["名称", "频率", "模式"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QTreeWidget.SingleSelection)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.setColumnWidth(0, 116)
        self.tree.setColumnWidth(1, 112)
        self.tree.setColumnWidth(2, 62)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tree.itemDoubleClicked.connect(self._on_double_clicked)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)

        hint = QLabel("双击应用频道 · 右键新增/编辑/删除")
        hint.setObjectName("hint")
        hint.setStyleSheet("color: #4d5a70; font-size: 8pt;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.tree, 1)
        layout.addWidget(hint)

        self._refresh()

    # ------------------------------------------------------------ 对外接口
    def set_current(self, freq: int, mode: str) -> None:
        """记住当前频率/模式，作为新增频道的默认值。"""
        self._current_freq = int(freq)
        self._current_mode = str(mode).upper()

    # ------------------------------------------------------------ 数据
    def _load(self) -> List[MemoryChannel]:
        raw = self._settings.value(KEY, "")
        if raw:
            try:
                data = json.loads(raw)
                items = [MemoryChannel.from_dict(d) for d in data if isinstance(d, dict)]
                if items:
                    return items
            except Exception:  # noqa: BLE001
                pass
        return [MemoryChannel(*item) for item in DEFAULT_CHANNELS]

    def _save(self) -> None:
        try:
            self._settings.setValue(KEY, json.dumps([c.to_dict() for c in self._channels], ensure_ascii=False))
            self._settings.sync()
        except Exception:  # noqa: BLE001
            pass

    def _refresh(self) -> None:
        self.tree.clear()
        for index, ch in enumerate(self._channels):
            item = QTreeWidgetItem([ch.name, format_frequency(ch.freq), ch.mode])
            item.setData(0, Qt.UserRole, index)
            item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            item.setTextAlignment(2, Qt.AlignCenter)
            self.tree.addTopLevelItem(item)
        if self._channels:
            self.tree.setCurrentItem(self.tree.topLevelItem(0))

    # ------------------------------------------------------------ 导入 / 导出
    def import_channels(self) -> None:
        """从 JSON 或 CSV 导入记忆频道（追加到现有列表）。"""
        from PyQt5.QtWidgets import QFileDialog, QMessageBox

        path, _ = QFileDialog.getOpenFileName(
            self, "导入记忆频道", "", "记忆频道 (*.json *.csv);;所有文件 (*)")
        if not path:
            return
        items = []
        try:
            if path.lower().endswith(".csv"):
                import csv
                with open(path, "r", encoding="utf-8-sig", newline="") as f:
                    for row in csv.reader(f):
                        if len(row) >= 3 and not row[0].startswith("#"):
                            try:
                                items.append(MemoryChannel(row[0].strip(), int(float(row[1])), row[2].strip().upper()))
                            except ValueError:
                                continue
            else:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                seq = data.get("channels") if isinstance(data, dict) else data
                for d in seq or []:
                    if isinstance(d, dict):
                        items.append(MemoryChannel.from_dict(d))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "导入失败", "无法解析文件：%s" % e)
            return
        if not items:
            QMessageBox.information(self, "导入记忆频道", "文件里没有可用的频道。")
            return
        self._channels.extend(items)
        self._save()
        self._refresh()
        QMessageBox.information(self, "导入记忆频道", "已导入 %d 个频道。" % len(items))

    def export_channels(self) -> None:
        """导出为 JSON（也可另存为 CSV）。"""
        from PyQt5.QtWidgets import QFileDialog, QMessageBox

        path, _ = QFileDialog.getSaveFileName(
            self, "导出记忆频道", "memory_channels.json",
            "JSON (*.json);;CSV (*.csv)")
        if not path:
            return
        try:
            if path.lower().endswith(".csv"):
                import csv
                with open(path, "w", encoding="utf-8-sig", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(["name", "freq", "mode"])
                    for ch in self._channels:
                        w.writerow([ch.name, ch.freq, ch.mode])
            else:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"version": 1,
                               "channels": [c.to_dict() for c in self._channels]},
                              f, ensure_ascii=False, indent=2)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(e))
            return
        QMessageBox.information(self, "导出记忆频道", "已导出 %d 个频道。" % len(self._channels))

    def _selected_index(self) -> int:
        item = self.tree.currentItem()
        if item is None:
            return -1
        index = item.data(0, Qt.UserRole)
        try:
            return int(index)
        except (TypeError, ValueError):
            return -1

    # ------------------------------------------------------------ 交互
    def _on_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        try:
            index = int(item.data(0, Qt.UserRole))
        except (TypeError, ValueError):
            return
        if 0 <= index < len(self._channels):
            ch = self._channels[index]
            self.channelActivated.emit(int(ch.freq), ch.mode)

    def _on_context_menu(self, pos) -> None:
        from PyQt5.QtWidgets import QMenu

        menu = QMenu(self)
        act_apply = menu.addAction("应用此频道")
        menu.addSeparator()
        act_add = menu.addAction("新增…")
        act_edit = menu.addAction("编辑…")
        act_delete = menu.addAction("删除")
        menu.addSeparator()
        act_reset = menu.addAction("恢复默认频道")

        has_selection = self.tree.currentItem() is not None
        for act in (act_apply, act_edit, act_delete):
            act.setEnabled(has_selection)

        chosen = menu.exec_(self.tree.viewport().mapToGlobal(pos))
        if chosen is act_apply:
            self._apply_current()
        elif chosen is act_add:
            self._add_channel()
        elif chosen is act_edit:
            self._edit_channel()
        elif chosen is act_delete:
            self._delete_channel()
        elif chosen is act_reset:
            self._reset_channels()

    def _apply_current(self) -> None:
        index = self._selected_index()
        if 0 <= index < len(self._channels):
            ch = self._channels[index]
            self.channelActivated.emit(int(ch.freq), ch.mode)

    def find_channel(self, freq: int, mode: str):
        """按频率+模式找记忆频道（用于应用亚音/中继偏移）。"""
        for ch in getattr(self, "_channels", []):
            try:
                if abs(int(ch.freq) - int(freq)) < 1 and str(ch.mode).upper() == str(mode).upper():
                    return ch
            except Exception:  # noqa: BLE001
                continue
        return None

    def _add_channel(self) -> None:
        dlg = MemoryDialog(self, None, self._current_freq, self._current_mode)
        if dlg.exec_() != QDialog.Accepted:
            return
        self._channels.append(dlg.channel())
        self._save()
        self._refresh()
        self.tree.setCurrentItem(self.tree.topLevelItem(len(self._channels) - 1))

    def _edit_channel(self) -> None:
        index = self._selected_index()
        if not (0 <= index < len(self._channels)):
            return
        dlg = MemoryDialog(self, self._channels[index])
        if dlg.exec_() != QDialog.Accepted:
            return
        self._channels[index] = dlg.channel()
        self._save()
        self._refresh()
        self.tree.setCurrentItem(self.tree.topLevelItem(index))

    def _delete_channel(self) -> None:
        index = self._selected_index()
        if not (0 <= index < len(self._channels)):
            return
        ch = self._channels[index]
        ret = QMessageBox.question(
            self,
            "删除记忆频道",
            "确定删除「%s」吗？" % ch.name,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ret != QMessageBox.Yes:
            return
        del self._channels[index]
        self._save()
        self._refresh()

    def _reset_channels(self) -> None:
        ret = QMessageBox.question(
            self,
            "恢复默认频道",
            "确定把记忆频道恢复为默认列表吗？自定义的频道会被替换。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ret != QMessageBox.Yes:
            return
        self._channels = [MemoryChannel(*item) for item in DEFAULT_CHANNELS]
        self._save()
        self._refresh()