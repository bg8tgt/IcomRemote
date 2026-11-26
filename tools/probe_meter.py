# -*- coding: utf-8 -*-
"""一次性取证脚本：IC-7100 在 540 kHz AM 下 S 表是否真的恒定。非产品代码。"""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PyQt5.QtWidgets import QApplication
from app.core.radio import RadioController

app = QApplication.instance() or QApplication(sys.argv)
ctl = RadioController()
vals = []
ctl.meterValue.connect(lambda kind, v: vals.append(int(v)))

def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)

def read(n=6, gap=0.12):
    vals.clear()
    for _ in range(n):
        pump(gap)
    return list(vals)

print('listening ports first')
try:
    from serial.tools import list_ports
    for p in list_ports.comports():
        print('  ', p.device, '|', p.description)
except Exception as e:
    print('  ports err', e)

print('open COM2 115200 ...')
try:
    ctl.open_serial('COM2', 115200)
except Exception as e:
    print('open_serial raised:', repr(e))
pump(1.5)
print('connected =', ctl.connected, 'model =', getattr(ctl, 'model', '?'))
try:
    ctl.set_mode('AM', 1)
    ctl.set_frequency(540000)
except Exception as e:
    print('set err', repr(e))
pump(1.2)
print('--- A: fixed 540 kHz, u(18 x 120ms) ---')
a = read(18, 0.12)
print('n=%d distinct=%s min=%s max=%s' % (len(a), sorted(set(a))[:12], min(a) if a else None, max(a) if a else None))
print('--- B: per-frequency reading (settle 0.8s) ---')
for f in [500000, 520000, 540000, 560000, 580000, 600000, 620000, 700000, 900000]:
    ctl.set_frequency(f)
    pump(0.8)
    b = read(5, 0.12)
    print('  ', f, '->', b)
print('--- C: back to 540 kHz, sweep span 120k, 6s ---')
ctl.set_frequency(540000)
pump(0.5)
vals.clear()
try:
    ctl.start_sweep(span=120000)
except Exception as e:
    print('start_sweep err', repr(e))
pump(6.0)
try:
    ctl.stop_sweep(silent=True)
except Exception as e:
    print('stop_sweep err', repr(e))
print('sweep samples=%d distinct=%d min=%s max=%s' % (len(vals), len(set(vals)), min(vals) if vals else None, max(vals) if vals else None))
print('freq now =', getattr(ctl, 'frequency', '?'))
try:
    ctl.close()
except Exception:
    pass
print('done')