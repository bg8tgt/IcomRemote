# -*- coding: utf-8 -*-
"""核心协议回环自检：模拟电台 + 服务器 + 客户端。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.simulator import SimRadio
from app.core.lan_server import LanServer
from app.core.lan_client import LanClient
from app.core import civ

events = []


def cb(name, *args):
    events.append((name, args))
    print("[%s] %s" % (name, args))


radio = SimRadio()
server = LanServer(radio, port=55011, radio_name="IC-7300", on_event=lambda m: print("[server]", m))
server.start()
time.sleep(0.4)

client = LanClient("127.0.0.1", 55011, "user", "pass",
                   callbacks={k: (lambda *a, k=k: cb(k, *a)) for k in
                              ("on_status", "on_connected", "on_frequency", "on_mode",
                               "on_meter", "on_ptt", "on_model", "on_spectrum")})
client.start()
deadline = time.time() + 25
while time.time() < deadline:
    if any(e[0] == "on_frequency" for e in events) and any(e[0] == "on_mode" for e in events):
        break
    time.sleep(0.2)

print("---- 设置频率/模式 ----")
client.set_frequency(14_074_000)
client.set_mode("USB", 2)
time.sleep(1.5)
client.set_ptt(True)
time.sleep(1.0)
client.set_ptt(False)
time.sleep(1.0)
client.scope_enable(50_000)
time.sleep(1.5)

freqs = [e[1][0] for e in events if e[0] == "on_frequency"]
modes = [e[1] for e in events if e[0] == "on_mode"]
meters = [e[1][0] for e in events if e[0] == "on_meter"]
models = [e[1] for e in events if e[0] == "on_model"]
print("频率事件:", freqs[:5], "...", freqs[-3:])
print("模式事件:", modes[:5], "...", modes[-3:])
print("S表采样数:", len(meters), "末值:", meters[-3:])
print("机型事件:", models[:3])
print("服务器端在线客户端:", server.client_count())
client.stop()
time.sleep(0.3)
server.stop()
ok = (14_074_000 in freqs) and any(m[0] == "USB" for m in modes) and len(meters) > 3
print("RESULT:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
