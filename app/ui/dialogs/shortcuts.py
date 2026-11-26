# -*- coding: utf-8 -*-
"""快捷键设置（对应兼容实现 Shortcut 对话框）。"""
from __future__ import annotations

from typing import Dict, List, Tuple

from PyQt5.QtCore import QSettings, Qt
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

# (动作属性名, 中文名, 默认快捷键)
ITEMS: List[Tuple[str, str, str]] = [
    ("act_connect", "连接电台", "Ctrl+K"),
    ("act_disconnect", "断开连接", "Ctrl+D"),
    ("act_demo", "演示模式", "Ctrl+E"),
    ("act_settings", "设置", "Ctrl+,"),
    ("act_spectrum", "频谱开关", "Ctrl+Shift+S"),
    ("act_fullscreen", "全屏", "F11"),
    ("act_cw", "CW 键控器", "Ctrl+W"),
    ("act_rec_start", "开始录音", "Ctrl+R"),
    ("act_rec_stop", "停止录音", ""),
    ("act_rec_play", "回放最近录音", ""),
    ("act_memory", "记忆频道", "Ctrl+M"),
    ("act_help", "帮助", "F1"),
    ("act_about", "关于", ""),
]

PREFIX = "shortcuts/"


def defaults() -> Dict[str, str]:
    return {attr: seq for attr, _label, seq in ITEMS}


def load_settings(settings: QSettings) -> Dict[str, str]:
    out = defaults()
    for attr in out:
        value = settings.value(PREFIX + attr, None)
        if value is not None:
            out[attr] = str(value)
    return out


def save_settings(settings: QSettings, mapping: Dict[str, str]) -> None:
    for attr, seq in mapping.items():
        settings.setValue(PREFIX + attr, seq)
    settings.sync()


class ShortcutsDialog(QDialog):
    """逐项设置快捷键，冲突时提示。"""

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self.setWindowTitle("快捷键设置")
        self.resize(520, 520)
        self._edits: Dict[str, QKeySequenceEdit] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(8)
        tip = QLabel("点一下要改的快捷键，直接按下新的组合键即可；清空表示不绑定。")
        tip.setWordWrap(True)
        tip.setObjectName("hint")
        lay.addWidget(tip)

        table = QTableWidget(len(ITEMS), 2)
        table.setHorizontalHeaderLabels(["功能", "快捷键"])
        table.verticalHeader().setVisible(False)
        table.setColumnWidth(0, 220)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionMode(QTableWidget.NoSelection)
        current = load_settings(settings)
        for row, (attr, label, _default) in enumerate(ITEMS):
            item = QTableWidgetItem(label)
            item.setFlags(Qt.ItemIsEnabled)
            table.setItem(row, 0, item)
            edit = QKeySequenceEdit(QKeySequence(current.get(attr, "")))
            edit.keySequenceChanged.connect(lambda: None)
            table.setCellWidget(row, 1, edit)
            self._edits[attr] = edit
        lay.addWidget(table, 1)

        row = QHBoxLayout()
        btn_reset = QPushButton("恢复默认")
        btn_reset.clicked.connect(self._reset)
        row.addWidget(btn_reset)
        row.addStretch(1)
        lay.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _reset(self) -> None:
        if QMessageBox.question(self, "恢复默认", "快捷键将恢复默认，确定？",
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        for attr, seq in defaults().items():
            self._edits[attr].setKeySequence(QKeySequence(seq))

    def _collect(self) -> Dict[str, str]:
        return {attr: edit.keySequence().toString(QKeySequence.PortableText)
                for attr, edit in self._edits.items()}

    def _on_ok(self) -> None:
        mapping = self._collect()
        seen: Dict[str, str] = {}
        for attr, seq in mapping.items():
            if not seq:
                continue
            if seq in seen:
                name = dict((a, l) for a, l, _d in ITEMS)[attr]
                other = dict((a, l) for a, l, _d in ITEMS)[seen[seq]]
                QMessageBox.warning(self, "快捷键冲突",
                                    "%s 与 %s 都用了 %s，请改一个。" % (other, name, seq))
                return
            seen[seq] = attr
        save_settings(self._settings, mapping)
        self.accept()
