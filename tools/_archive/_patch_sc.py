import io
P = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:60])
    s = s.replace(old, new)

rep("from .dialogs.connect import ConnectDialog",
    "from .dialogs.connect import ConnectDialog\nfrom .dialogs.shortcuts import ShortcutsDialog, load_settings as load_shortcuts")

# 菜单里增加“快捷键设置…”
rep('''        self.act_cw = QAction("CW 键控器…", self)''',
'''        self.act_shortcuts = QAction("快捷键设置…", self)
        self.act_shortcuts.triggered.connect(self.open_shortcuts_dialog)

        self.act_cw = QAction("CW 键控器…", self)''')

rep('''        menu_view.addAction(self.act_rec_open)''',
'''        menu_view.addAction(self.act_rec_open)
        menu_view.addSeparator()
        menu_view.addAction(self.act_shortcuts)''')

# 应用快捷键
rep('''        self._load_window_state()''',
'''        self._apply_shortcuts()
        self._load_window_state()''')

rep('''    def _load_window_state(self) -> None:''',
'''    def _apply_shortcuts(self) -> None:
        mapping = load_shortcuts(self._settings)
        for attr, seq in mapping.items():
            action = getattr(self, attr, None)
            if action is None:
                continue
            try:
                action.setShortcut(QKeySequence(seq) if seq else QKeySequence())
            except Exception:  # noqa: BLE001
                pass

    def open_shortcuts_dialog(self) -> None:
        dlg = ShortcutsDialog(self._settings, self)
        if dlg.exec_() == QDialog.Accepted:
            self._apply_shortcuts()
            self._status("快捷键已更新")

    def _load_window_state(self) -> None:''')

io.open(P, "w", encoding="utf-8").write(s)
print("shortcuts wired")
