# -*- coding: utf-8 -*-
"""扫描中心锁存的行为测试（不依赖 Qt、不依赖电台硬件）。

对应用户缺陷：「扫描 540 kHz 时中心钉不住」。
根因是扫描中心取自实时 VFO，而 S 表扫描靠逐点改 VFO，回读把中心带跑。
本测试把「中心在扫描会话内恒定」钉成可失败的断言。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.sweep_center import SweepCenterLatch


class TestSweepCenterLatch(unittest.TestCase):
    def setUp(self):
        self.latch = SweepCenterLatch()

    def test_begin_uses_fallback_when_empty(self):
        self.assertEqual(self.latch.begin(540000), 540000)
        self.assertEqual(self.latch.center(), 540000)

    def test_begin_prefers_noted_setting(self):
        self.latch.note_setting(540000)
        self.assertEqual(self.latch.begin(123456), 540000)

    def test_center_survives_vfo_readback_during_scan(self):
        """核心断言：扫描会话中收到的 VFO 回读不得改变中心。"""
        self.latch.note_setting(540000)
        center = self.latch.begin(0)
        self.assertEqual(center, 540000)
        # 模拟扫描过程中电台 VFO 被逐点搬到不同频点
        for vfo in (600000, 480000, 665000, 415000, 540000):
            self.latch.note_setting(vfo)      # 即使被误调用
            self.assertEqual(self.latch.begin(vfo), 540000)
            self.assertEqual(self.latch.center(), 540000)

    def test_repeated_begin_is_stable(self):
        self.latch.note_setting(540000)
        first = self.latch.begin(0)
        for _ in range(5):
            self.assertEqual(self.latch.begin(999000), first)

    def test_end_allows_new_center(self):
        self.latch.note_setting(540000)
        self.latch.begin(0)
        self.latch.end()
        self.latch.note_setting(7100000)      # 用户换台
        self.assertEqual(self.latch.begin(0), 7100000)

    def test_reset_clears_everything(self):
        self.latch.note_setting(540000)
        self.latch.begin(0)
        self.latch.reset()
        self.assertEqual(self.latch.center(), 0)
        self.assertEqual(self.latch.begin(14400000), 14400000)

    def test_invalid_values_ignored(self):
        self.latch.note_setting(0)
        self.latch.note_setting(-5)
        self.assertEqual(self.latch.latest, 0)
        self.latch.note_setting(540000)
        self.latch.note_setting(0)
        self.assertEqual(self.latch.latest, 540000)


if __name__ == "__main__":
    unittest.main()
