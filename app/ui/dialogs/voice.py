# -*- coding: utf-8 -*-
"""语音记忆对话框：4 个槽位，录制 / 发射 / 删除。"""
from __future__ import annotations

import os
import wave

from PyQt5.QtCore import QTimer, Qt
from PyQt5.QtWidgets import (
    QDialog,
    QGridLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from .. import theme
from ...core.recorder import WavRecorder
from ...core.voice import RATE, SLOTS, VoiceMemory


class VoiceMemoryDialog(QDialog):
    def __init__(self, parent, controller, base_dir: str):
        super().__init__(parent)
        self.parent_window = parent
        self.controller = controller
        self.memory = VoiceMemory(base_dir)
        self.memory.ensure_dir()
        self.setWindowTitle("语音记忆")
        self.setMinimumWidth(460)

        self._rec = WavRecorder()
        self._rec_slot = -1
        self._play_pcm = b""
        self._play_pos = 0
        self._play_slot = -1
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._pump)
        self._rec_left = 0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(8)
        tip = QLabel("录制麦克风到槽位；发射时把录音直接送进电台 mic 通道（PTT 自动开关，最长 20 秒）。")
        tip.setWordWrap(True)
        tip.setObjectName("hint")
        lay.addWidget(tip)

        grid = QGridLayout()
        grid.setSpacing(6)
        self._labels = []
        self._buttons = []
        for i in range(SLOTS):
            name = QLabel("槽位 %d" % (i + 1))
            name.setFixedWidth(60)
            status = QLabel("")
            status.setStyleSheet("color: %s;" % theme.TEXT_DIM)
            btn_rec = QPushButton("录制")
            btn_tx = QPushButton("发射")
            btn_del = QPushButton("删除")
            for b in (btn_rec, btn_tx, btn_del):
                b.setFixedWidth(64)
            btn_rec.clicked.connect(lambda _=False, i=i: self._start_record(i))
            btn_tx.clicked.connect(lambda _=False, i=i: self._transmit(i))
            btn_del.clicked.connect(lambda _=False, i=i: self._delete(i))
            row = i
            grid.addWidget(name, row, 0)
            grid.addWidget(status, row, 1)
            grid.addWidget(btn_rec, row, 2)
            grid.addWidget(btn_tx, row, 3)
            grid.addWidget(btn_del, row, 4)
            self._labels.append(status)
            self._buttons.append((btn_rec, btn_tx, btn_del))
        lay.addLayout(grid)

        self.lbl_state = QLabel("就绪")
        self.lbl_state.setWordWrap(True)
        lay.addWidget(self.lbl_state)
        self._refresh()

    # ---- 状态 ----
    def _refresh(self) -> None:
        for i in range(SLOTS):
            d = self.memory.duration(i)
            self._labels[i].setText("已录制 %.1f 秒" % d if d > 0 else "空")
            self._buttons[i][1].setEnabled(d > 0)

    def _start_record(self, slot: int) -> None:
        if self._rec.recording:
            self.lbl_state.setText("正在录音，请先停止")
            return
        if not self.parent_window._ensure_audio():
            self.lbl_state.setText("没有可用的音频设备")
            return
        try:
            self.parent_window._audio.stop_tx()
        except Exception:  # noqa: BLE001
            pass
        self.memory.ensure_dir()
        path = self.memory.path(slot)
        try:
            self._rec.start(path)
        except Exception as exc:  # noqa: BLE001
            self.lbl_state.setText("无法创建录音：%s" % exc)
            return
        ok = self.parent_window._audio.start_tx(
            device_name="", callback=self._rec.write)
        if not ok:
            self._rec.stop()
            self.lbl_state.setText("麦克风启动失败")
            return
        self._rec_slot = slot
        self._play_pcm = b""
        self._rec_left = 20000
        self._timer.start()
        self.lbl_state.setText("录制槽位 %d…（最多 20 秒）" % (slot + 1))

    def _transmit(self, slot: int) -> None:
        pcm = self.memory.read_pcm(slot)
        if not pcm:
            self.lbl_state.setText("该槽位没有录音")
            return
        try:
            self.parent_window._audio.stop_tx()
        except Exception:  # noqa: BLE001
            pass
        self._play_pcm = pcm
        self._play_pos = 0
        self._play_slot = slot
        self.controller.set_ptt(True)
        self._timer.start()
        self.lbl_state.setText("正在发射槽位 %d…" % (slot + 1))

    def _delete(self, slot: int) -> None:
        self.memory.delete(slot)
        self._refresh()
        self.lbl_state.setText("已删除槽位 %d" % (slot + 1))

    def _pump(self) -> None:
        if self._rec.recording:
            self._rec_left -= 50
            if self._rec_left <= 0:
                self._finish_record()
            return
        if self._play_pcm:
            chunk = self._play_pcm[self._play_pos:self._play_pos + 4800]
            self._play_pos += len(chunk)
            if chunk:
                self.controller.send_mic_pcm(chunk)
            if self._play_pos >= len(self._play_pcm):
                self._finish_play()

    def _finish_record(self) -> None:
        self._timer.stop()
        try:
            self.parent_window._audio.stop_tx()
        except Exception:  # noqa: BLE001
            pass
        path, seconds = self._rec.stop()
        self._refresh()
        self.lbl_state.setText("槽位 %d 录制完成（%.1f 秒）" % (self._rec_slot + 1, seconds))

    def _finish_play(self) -> None:
        self._timer.stop()
        self.controller.set_ptt(False)
        self._play_pcm = b""
        self.lbl_state.setText("发射结束")

    def closeEvent(self, event):  # noqa: N802
        self._timer.stop()
        if self._rec.recording:
            self._finish_record()
        if self._play_pcm:
            try:
                self.controller.set_ptt(False)
            except Exception:  # noqa: BLE001
                pass
        super().closeEvent(event)
