import io
P = r"E:\逆向rs\IcomRemote\app\ui\widgets\spectrum.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:70])
    s = s.replace(old, new)

rep('''        self._paint_ms = 0.0
        self._paint_count = 0''',
'''        self._paint_ms = 0.0
        self._paint_count = 0
        # 重绘节流：最多 20 fps（SDR 观感够用，避免和音频/CI-V 抢 GIL）
        self._last_repaint = 0.0
        self._repaint_interval = 0.05
        self._pending_update = False''')

rep('''        self._smooth_timer.setInterval(33)''',
'''        self._smooth_timer.setInterval(40)''')

# 节流重绘
rep('''    # ------------------------------------------------------------ 数据''',
'''    def _request_repaint(self) -> None:
        now = _time.monotonic()
        if now - self._last_repaint >= self._repaint_interval:
            self._last_repaint = now
            self._pending_update = False
            self.update()
        elif not self._pending_update:
            self._pending_update = True
            QTimer.singleShot(int(self._repaint_interval * 1000), self._flush_repaint)

    def _flush_repaint(self) -> None:
        if not self._pending_update:
            return
        self._pending_update = False
        now = _time.monotonic()
        if now - self._last_repaint >= self._repaint_interval * 0.8:
            self._last_repaint = now
            self.update()

    # ------------------------------------------------------------ 数据''')

# 热点路径改用节流重绘
for old in ("        if self._sweep_mode and self._cur_full and len(self._cur_full) == len(row):",
            ):
    pass
s = s.replace('''        if self._sweep_mode and self._cur_full and len(self._cur_full) == len(row):
            last = row[-1] if row else 0''',
'''        if self._sweep_mode and self._cur_full and len(self._cur_full) == len(row):
            last = row[-1] if row else 0''')
s = s.replace('''            self._waterfall.appendleft(merged)
            self._wf_dirty = True
        self.update()''',
'''            self._waterfall.appendleft(merged)
            self._wf_dirty = True
        self._request_repaint()''')
s = s.replace('''        self._waterfall.appendleft(list(row))
        self._wf_dirty = True
        self.update()''',
'''        self._waterfall.appendleft(list(row))
        self._wf_dirty = True
        self._request_repaint()''')
s = s.replace('''        if self._blend_tick % 2 == 0:
            self._waterfall.appendleft(row)
            self._wf_dirty = True
        self.update()''',
'''        if self._blend_tick % 2 == 0:
            self._waterfall.appendleft(row)
            self._wf_dirty = True
        self._request_repaint()''')

# 瀑布重建节流 100 ms
s = s.replace("if need and (now - self._wf_built_at) >= 0.06:",
              "if need and (now - self._wf_built_at) >= 0.1:")
io.open(P, "w", encoding="utf-8").write(s)
print("throttle applied")
