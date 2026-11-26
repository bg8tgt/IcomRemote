import io
P = r"E:\逆向rs\IcomRemote\app\ui\dialogs\settings.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:60])
    s = s.replace(old, new)

rep('''        for db in (0, -20, -40, -60):
            self.cmb_ref_db.addItem("%d dBm" % db, db)''',
'''        for db in (0, -10, -20, -40, -60):
            self.cmb_ref_db.addItem("%d dBm" % db, db)''')

rep('''        "ref_db": _as_int(s.value("display/ref_db", 0), 0),''',
'''        "ref_db": _as_int(s.value("display/ref_db", -20), -20),''')

rep('''        self.cmb_ref_db.findData(int(display.get("ref_db", 0)))''',
'''        self.cmb_ref_db.findData(int(display.get("ref_db", -20)))''')

rep('''        s.setValue("display/ref_db", int(self.cmb_ref_db.currentData() or 0))''',
'''        s.setValue("display/ref_db", int(self.cmb_ref_db.currentData() or -20))''')

rep('''            "ref_db": int(self.cmb_ref_db.currentData() or 0),''',
'''            "ref_db": int(self.cmb_ref_db.currentData() or -20),''')

rep('''        "min_db": _as_int(s.value("display/min_db", -100), -100),
        "max_db": _as_int(s.value("display/max_db", 0), 0),''',
'''        "min_db": _as_int(s.value("display/min_db", -100), -100),
        "max_db": _as_int(s.value("display/max_db", -20), -20),''')

rep('''        self.cmb_max_db.setCurrentIndex(max(0, self.cmb_max_db.findData(int(display.get("max_db", 0)))))''',
'''        self.cmb_max_db.setCurrentIndex(max(0, self.cmb_max_db.findData(int(display.get("max_db", -20)))))''')

rep('''        s.setValue("display/max_db", int(self.cmb_max_db.currentData() or 0))''',
'''        s.setValue("display/max_db", int(self.cmb_max_db.currentData() or -20))''')

rep('''            "max_db": int(self.cmb_max_db.currentData() or 0),''',
'''            "max_db": int(self.cmb_max_db.currentData() or -20),''')
io.open(P, "w", encoding="utf-8").write(s)
print("defaults tuned")

P2 = r"E:\逆向rs\IcomRemote\app\ui\main_window.py"
s2 = io.open(P2, encoding="utf-8").read()
old = '''        self.spectrum.set_range(float(conf.get("min_db", -100)), float(conf.get("max_db", 0)))'''
if s2.count(old) == 1:
    s2 = s2.replace(old, '''        self.spectrum.set_range(float(conf.get("min_db", -100)), float(conf.get("max_db", -20)))''', 1)
old2 = '''        self.spectrum.set_ref_level(int(conf.get("ref_db", 0) or 0))'''
if s2.count(old2) == 1:
    s2 = s2.replace(old2, '''        self.spectrum.set_ref_level(int(conf.get("ref_db", -20) or -20))''', 1)
io.open(P2, "w", encoding="utf-8").write(s2)
print("main defaults")
