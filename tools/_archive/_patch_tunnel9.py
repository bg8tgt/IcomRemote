import io
P = r"E:\逆向rs\IcomRemote\app\core\radio.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:60])
    s = s.replace(old, new)

if "self.tunnel_proto" not in s:
    rep('''        self.mode_kind = "none"''',
'''        self.mode_kind = "none"
        self.tunnel_proto = "tcp"''')
    rep('''        self.backend = link
        self.mode_kind = "tunnel"''',
'''        self.backend = link
        self.mode_kind = "tunnel"
        self.tunnel_proto = str(proto).lower()''')
    io.open(P, "w", encoding="utf-8").write(s)
print("radio tunnel proto attr")
