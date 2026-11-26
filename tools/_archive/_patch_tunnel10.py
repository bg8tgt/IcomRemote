import io
P = r"E:\逆向rs\IcomRemote\app\core\radio.py"
s = io.open(P, encoding="utf-8").read()
if "self.tunnel_proto" not in s:
    old = '''        self.mode_kind = "none"
        self.connected = False'''
    assert s.count(old) == 1, s.count(old)
    s = s.replace(old, '''        self.mode_kind = "none"
        self.tunnel_proto = "tcp"
        self.connected = False''', 1)
    old2 = '''        self.backend = link
        self.mode_kind = "tunnel"'''
    assert s.count(old2) == 1, s.count(old2)
    s = s.replace(old2, '''        self.backend = link
        self.mode_kind = "tunnel"
        self.tunnel_proto = str(proto).lower()''', 1)
    io.open(P, "w", encoding="utf-8").write(s)
    print("added")
else:
    print("exists")
