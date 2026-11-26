import io
# ============ radio.py：透传连接 ============
P = r"E:\逆向rs\IcomRemote\app\core\radio.py"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:60])
    s = s.replace(old, new)

rep("from .serial_link import SerialLink, list_serial_ports",
    "from .civ_tunnel import CivTunnelLink\nfrom .serial_link import SerialLink, list_serial_ports")

rep('''    def open_serial(self, port: str, baud: int = 19200) -> bool:
        self.close()
        addr = self.model.civ_addr if self.model else 0x94
        link = SerialLink(port, baud, addr, callbacks=self._callbacks)
        self.backend = link
        self.mode_kind = "serial"
        return link.start()''',
'''    def open_serial(self, port: str, baud: int = 19200) -> bool:
        self.close()
        addr = self.model.civ_addr if self.model else 0x94
        link = SerialLink(port, baud, addr, callbacks=self._callbacks, model=self.model)
        self.backend = link
        self.mode_kind = "serial"
        return link.start()

    def open_tunnel(self, host: str, port: int = 4001, proto: str = "tcp") -> bool:
        """连接网络透传服务器（串口服务器 / 易舟 TCP 4532 等），走原始 CI-V。"""
        self.close()
        # 地址先用 0（广播自动识别），连上后由 19 00 回帧修正
        link = CivTunnelLink(host, int(port), proto, radio_addr=0x00,
                             callbacks=self._callbacks, model=self.model)
        self.backend = link
        self.mode_kind = "tunnel"
        return link.start()''')

io.open(P, "w", encoding="utf-8").write(s)
print("radio tunnel")

# ============ lan_client.py：型号 VFO/模式风格 ============
P2 = r"E:\逆向rs\IcomRemote\app\core\lan_client.py"
s2 = io.open(P2, encoding="utf-8").read()

def rep2(old, new, count=1):
    global s2
    assert s2.count(old) == count, (s2.count(old), old[:60])
    s2 = s2.replace(old, new)

rep2('''        self.meter_kind = "S"                 # 当前读取的表头（S/PO/SWR/ALC/COMP）''',
'''        self.meter_kind = "S"                 # 当前读取的表头（S/PO/SWR/ALC/COMP）
        self.vfo_style = "main_sub"           # 型号 VFO 命令风格
        self.mode_single_byte = False
        if model is not None:
            try:
                m = icom_models.get_model(getattr(model, "name", "") or getattr(model, "key", ""))
                if m is not None:
                    self.vfo_style = m.vfo_style
                    self.mode_single_byte = bool(m.mode_single_byte)
            except Exception:  # noqa: BLE001
                pass''')

rep2('''    def select_vfo(self, which: str):
        self.send(self._body(civ.cmd_select_vfo(self.radio_addr, which)))''',
'''    def select_vfo(self, which: str):
        self.send(self._body(civ.cmd_select_vfo(self.radio_addr, which, self.vfo_style)))''')

rep2('''    def set_mode(self, mode: str, filt: int = 1):
        code = civ.CIV_MODE_CODES.get(civ.MODE_ALIASES.get(mode.upper(), mode.upper()), 0x01)
        self.send(self._body(civ.cmd_set_mode(self.radio_addr, code, filt)))''',
'''    def set_mode(self, mode: str, filt: int = 1):
        code = civ.CIV_MODE_CODES.get(civ.MODE_ALIASES.get(mode.upper(), mode.upper()), 0x01)
        self.send(self._body(civ.cmd_set_mode(self.radio_addr, code, filt,
                                              single_byte=self.mode_single_byte)))''')

# 副 VFO 轮询按型号风格
rep2('''                self.send(civ.cmd_select_vfo(self.radio_addr, "B")[4:-1])
                await asyncio.sleep(0.06)
                self._reading_sub = True
                self.send(civ.cmd_read_frequency(self.radio_addr)[4:-1])
                await asyncio.sleep(0.10)
                self._reading_sub = False
                self.send(civ.cmd_select_vfo(self.radio_addr, "A")[4:-1])''',
'''                self.send(civ.cmd_select_vfo(self.radio_addr, "B", self.vfo_style)[4:-1])
                await asyncio.sleep(0.06)
                self._reading_sub = True
                self.send(civ.cmd_read_frequency(self.radio_addr)[4:-1])
                await asyncio.sleep(0.10)
                self._reading_sub = False
                self.send(civ.cmd_select_vfo(self.radio_addr, "A", self.vfo_style)[4:-1])''')

io.open(P2, "w", encoding="utf-8").write(s2)
print("lan client quirks")
