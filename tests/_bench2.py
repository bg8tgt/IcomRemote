import os, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app.main as entry  # noqa
from PyQt5.QtWidgets import QApplication
from app.core.models import ModelDatabase
from app.core.radio import RadioController
from app.ui.main_window import MainWindow
from app.ui.theme import apply_theme
app = QApplication(sys.argv); apply_theme(app)
radio = RadioController(ModelDatabase()); radio.set_model("IC-7100")
win = MainWindow(radio); win.resize(1280, 800); win.show()
radio.open_demo()
end = time.time() + 20
while time.time() < end and not radio.connected:
    app.processEvents(); time.sleep(0.03)
win.act_spectrum.setChecked(True); win._on_spectrum_action(True)
t0 = time.time()
while time.time() - t0 < 5:
    app.processEvents(); time.sleep(0.005)
sp = win.spectrum
c0 = sp._paint_count
t0 = time.time()
while time.time() - t0 < 5:
    app.processEvents(); time.sleep(0.005)
print("paints/sec=%.1f avg_ms=%.2f rows=%d" % ((sp._paint_count - c0)/5.0, sp._paint_ms, len(sp._waterfall)))
radio.close()
