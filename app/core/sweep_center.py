# -*- coding: utf-8 -*-
"""扫描中心锁存。

背景：S 表扫描靠逐点改电台 VFO 再读 `15 02` 表值，电台回读的 VFO 会在
±span/2 范围内来回跳。只要扫描中心取自「当前 VFO」，中心就会跟着跳，
频谱每帧向左或向右漂移——用户看到的就是「中心钉不住」。

规则：
  * 扫描外收到的设定频率才更新 latest（note_setting）；
  * 扫描期间收到的 VFO 回读一律不进本对象（调用方不调用 note_setting）；
  * 扫描启动时 begin() 锁存一次，整个扫描会话内 center() 恒定；
  * 扫描会话结束 end() 解锁，下次 begin() 才会取到新的设定值。
"""

from __future__ import annotations


class SweepCenterLatch:
    """把扫描中心从「实时 VFO」解耦成「会话级锁存值」。"""

    def __init__(self) -> None:
        self._locked = 0
        self._latest = 0

    @property
    def locked(self) -> int:
        return self._locked

    @property
    def latest(self) -> int:
        return self._latest

    def note_setting(self, hz: int) -> None:
        """记录一次「扫描外」的设定频率；扫描期间调用会污染中心，禁止。"""
        hz = int(hz or 0)
        if hz > 0:
            self._latest = hz

    def begin(self, fallback: int = 0) -> int:
        """进入一次扫描会话并返回中心；已在会话中则返回原锁存值。"""
        if self._locked <= 0:
            self._locked = self._latest or int(fallback or 0)
        return self._locked

    def center(self) -> int:
        return self._locked or self._latest

    def end(self) -> None:
        """退出扫描会话，允许下次 begin() 重新取中心。"""
        self._locked = 0

    def reset(self) -> None:
        self._locked = 0
        self._latest = 0
