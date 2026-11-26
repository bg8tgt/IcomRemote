
import os, sys, math
os.environ["QT_QPA_PLATFORM"]="offscreen"
sys.path.insert(0, os.getcwd())
from PyQt5.QtWidgets import QApplication
app = QApplication([])
import app.core.freq_axis as fa
import app.ui.widgets.spectrum as sp
calls=[]
def wrap(name, fn):
    def w(*a, **k):
        r = fn(*a, **k); calls.append((name,a,r)); return r
    return w
for n in ('tick_values','nice_div','fraction_at_freq','freq_at_fraction','axis_bounds'):
    if hasattr(fa,n): setattr(sp, n, wrap(n, getattr(fa,n)))
sp._fmt_hz = wrap('_fmt_hz', fa.format_freq)
sp._fmt_span = wrap('_fmt_span', fa.format_span)
w = sp.SpectrumWidget(); w.resize(1200,520); w.show(); app.processEvents()
w.set_spectrum_enabled(True)
w.set_center_frequency(540000); w.set_span(250000)
try: w.set_mode_text("AM")
except Exception as e: print("mode err", e)
vals=[-60-20*math.exp(-((i-600)**2)/2000.0) for i in range(1200)]
w.set_data(vals); app.processEvents()
os.makedirs("userdata/_verify", exist_ok=True)
pix=w.grab(); ok=pix.save("userdata/_verify/spectrum_178.png")
print("SAVED_OK:",ok, os.path.abspath("userdata/_verify/spectrum_178.png"))
print("TICKS:",[r for n,a,r in calls if n=='tick_values'][:1])
print("NICE_DIV:",[r for n,a,r in calls if n=='nice_div'][:3])
print("BOUNDS:",sorted(set(str(r) for n,a,r in calls if n=='axis_bounds')))
print("HEADER_TEXT:",[r for n,a,r in calls if n=='_fmt_hz'][:0])
hdr=[]
for n,a,r in calls:
    if n=='_fmt_span': hdr.append(r)
print("SPAN_TEXT:",hdr[:2])
print("_fmt_hz results (tick+header+peak, order):")
for n,a,r in calls:
    if n=='_fmt_hz': print("    args=",a,"->",r)

