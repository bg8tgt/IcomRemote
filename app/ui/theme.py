# -*- coding: utf-8 -*-
"""界面主题（深色 / 浅色）：设计令牌、调色板、全局 QSS、字体与小图标。

模块级常量在 set_mode() 时整体切换，界面各控件在绘制时读取 theme.XXX，
因此切换主题后只需重刷一次即可全局生效。
"""
from __future__ import annotations

import os
import tempfile

from PyQt5.QtCore import QPointF, Qt
from PyQt5.QtGui import QColor, QFont, QImage, QPainter, QPalette, QPen, QPolygonF
from PyQt5.QtWidgets import QApplication

FONT_FAMILY = "Microsoft YaHei UI"
FONT_FALLBACK = "Microsoft YaHei"
BASE_POINT_SIZE = 9

DARK = {
    "BG": "#0e1117",
    "PANEL": "#161b24",
    "PANEL_ALT": "#1d2430",
    "PANEL_HI": "#26303f",
    "BORDER": "#263140",
    "BORDER_HI": "#35455c",
    "TEXT": "#dbe4f2",
    "TEXT_DIM": "#8b98ad",
    "TEXT_FAINT": "#55627a",
    "ACCENT": "#3ee0c4",
    "ACCENT_DARK": "#1f9c8a",
    "ACCENT_DIM": "#1b7f72",
    "TX": "#ff9f45",
    "TX_DARK": "#b9642a",
    "DANGER": "#f2635c",
    "OK": "#46d489",
    "GRID": "#223047",
    "SEG_OFF": "#1b2230",
    "B_ROW": "#a6b8cf",
    "WF_LOW": "#0a1220",
    "WF_MID": "#12556a",
    "WF_HIGH": "#3ee0c4",
    "WF_PEAK": "#ffd166",
    "SLOT": "#11161f",
    "WARN": "#ffc247",
    "RADIUS": 10,
    "PAD": 12,
}

LIGHT = {
    "BG": "#eef2f7",
    "PANEL": "#ffffff",
    "PANEL_ALT": "#f4f7fb",
    "PANEL_HI": "#e4ebf4",
    "BORDER": "#d3dde9",
    "BORDER_HI": "#b2c1d3",
    "TEXT": "#1b2430",
    "TEXT_DIM": "#5b6a7c",
    "TEXT_FAINT": "#94a3b5",
    "ACCENT": "#0f9b8e",
    "ACCENT_DARK": "#0b7a70",
    "ACCENT_DIM": "#5cc9bf",
    "TX": "#df6a1b",
    "TX_DARK": "#a34a12",
    "DANGER": "#cf3a33",
    "OK": "#1f9e5f",
    "GRID": "#dce4ee",
    "SEG_OFF": "#fbfdff",
    "B_ROW": "#46566b",
    "WF_LOW": "#f7fafd",
    "WF_MID": "#a9dcd6",
    "WF_HIGH": "#0f9b8e",
    "WF_PEAK": "#c07a00",
    "SLOT": "#e9eff6",
    "WARN": "#b87400",
    "RADIUS": 10,
    "PAD": 12,
}

_MODE = "dark"


def _apply_tokens(tokens: dict) -> None:
    g = globals()
    for key, value in tokens.items():
        g[key] = value


_apply_tokens(DARK)


def mode() -> str:
    return _MODE


def set_mode(name: str) -> str:
    """切换主题：dark / light（其它值回退 dark）。"""
    global _MODE
    _MODE = "light" if str(name).lower().startswith("l") else "dark"
    _apply_tokens(LIGHT if _MODE == "light" else DARK)
    return _MODE


def _font_family() -> str:
    try:
        from PyQt5.QtGui import QFontDatabase

        families = set(QFontDatabase().families())
        if FONT_FAMILY in families:
            return FONT_FAMILY
        if FONT_FALLBACK in families:
            return FONT_FALLBACK
    except Exception:  # noqa: BLE001
        pass
    return FONT_FAMILY


def make_font(size: int = BASE_POINT_SIZE, bold: bool = False, family: str = "") -> QFont:
    font = QFont(family or _font_family(), size)
    font.setBold(bool(bold))
    font.setHintingPreference(QFont.PreferFullHinting)
    return font


def apply_font(app: QApplication) -> None:
    font = make_font()
    font.setStyleStrategy(QFont.PreferAntialias)
    app.setFont(font)


# ---------------------------------------------------------------- 图形资源
def _write_arrow_png(path: str, direction: str, color: str, width: int = 10, height: int = 7) -> bool:
    try:
        img = QImage(width, height, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        if direction == "down":
            poly = QPolygonF([QPointF(0, 1), QPointF(width, 1), QPointF(width / 2.0, height - 1)])
        else:
            poly = QPolygonF([QPointF(0, height - 1), QPointF(width, height - 1), QPointF(width / 2.0, 1)])
        p.drawPolygon(poly)
        p.end()
        return bool(img.save(path, "PNG"))
    except Exception:  # noqa: BLE001
        return False


def _write_check_png(path: str, color: str, size: int = 12) -> bool:
    try:
        img = QImage(size, size, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(QColor(color), 2.0)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.drawPolyline(QPolygonF([
            QPointF(size * 0.14, size * 0.52),
            QPointF(size * 0.40, size * 0.78),
            QPointF(size * 0.86, size * 0.24),
        ]))
        p.end()
        return bool(img.save(path, "PNG"))
    except Exception:  # noqa: BLE001
        return False


def _ensure_asset_dir() -> str:
    folder = os.path.join(tempfile.gettempdir(), "IcomRemote_ui")
    try:
        os.makedirs(folder, exist_ok=True)
        _write_arrow_png(os.path.join(folder, "arrow_down.png"), "down", TEXT_DIM)
        _write_arrow_png(os.path.join(folder, "arrow_down_hi.png"), "down", ACCENT)
        _write_arrow_png(os.path.join(folder, "arrow_up.png"), "up", TEXT_DIM)
        _write_check_png(os.path.join(folder, "check.png"), "#061014" if _MODE == "dark" else "#ffffff")
    except Exception:  # noqa: BLE001
        return ""
    return folder


# ---------------------------------------------------------------- QSS
def _qss() -> str:
    r = RADIUS
    return f"""
/* ================= 基础 ================= */
QWidget {{
    color: {TEXT};
    font-family: "{_font_family()}";
    font-size: 9pt;
}}
QMainWindow, QDialog {{
    background-color: {BG};
}}
QToolTip {{
    background-color: {PANEL_ALT};
    color: {TEXT};
    border: 1px solid {BORDER_HI};
    border-radius: 6px;
    padding: 6px 8px;
}}

/* ================= 工具栏 / 菜单 ================= */
QToolBar {{
    background: transparent;
    border: none;
    spacing: 6px;
    padding: 6px 4px;
}}
QToolButton {{
    background-color: {PANEL_ALT};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 12px;
}}
QToolButton:hover {{ background-color: {PANEL_HI}; border-color: {BORDER_HI}; }}
QToolButton:pressed {{ background-color: {ACCENT_DARK}; color: #06201c; }}
QToolButton:checked {{
    background-color: {ACCENT};
    color: #06201c;
    border-color: {ACCENT_DARK};
    font-weight: bold;
}}
QToolButton:disabled {{ color: {TEXT_FAINT}; border-color: {BORDER}; }}

QMenuBar {{ background: transparent; color: {TEXT_DIM}; padding: 2px; }}
QMenuBar::item {{ padding: 4px 10px; border-radius: 6px; }}
QMenuBar::item:selected {{ background: {PANEL_HI}; color: {TEXT}; }}
QMenu {{
    background-color: {PANEL};
    border: 1px solid {BORDER_HI};
    border-radius: 8px;
    padding: 6px;
}}
QMenu::item {{ padding: 6px 22px 6px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT_DARK}; color: #06201c; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 8px; }}

/* ================= 分组卡片 ================= */
QGroupBox {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: {r}px;
    margin-top: 24px;
    padding: 14px 12px 12px 12px;
    font-weight: bold;
    color: {TEXT_DIM};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 14px;
    padding: 2px 8px;
    color: {ACCENT};
    background: transparent;
}}

/* ================= 按钮 ================= */
QPushButton {{
    background-color: {PANEL_ALT};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 12px;
    min-height: 22px;
}}
QPushButton:hover {{ background-color: {PANEL_HI}; border-color: {BORDER_HI}; }}
QPushButton:pressed {{ background-color: {ACCENT_DARK}; color: #06201c; }}
QPushButton:checked {{
    background-color: {ACCENT};
    color: #06201c;
    border-color: {ACCENT_DARK};
    font-weight: bold;
}}
QPushButton:disabled {{ color: {TEXT_FAINT}; background-color: {PANEL}; }}
QPushButton[class="primary"], QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {ACCENT_DIM}, stop:1 {ACCENT});
    color: #06201c;
    border: none;
    font-weight: bold;
    padding: 8px 18px;
}}
QPushButton[class="primary"]:hover, QPushButton#primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {ACCENT}, stop:1 {ACCENT_DIM});
}}
QPushButton[class="accent"] {{
    background-color: {ACCENT_DARK};
    color: #eafffb;
    border: 1px solid {ACCENT};
}}
QPushButton[class="small"] {{ padding: 3px 8px; min-height: 18px; font-size: 8pt; }}

/* ================= 输入控件 ================= */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: {PANEL_ALT};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 5px 8px;
    selection-background-color: {ACCENT_DARK};
    selection-color: #06201c;
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid {ACCENT};
}}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {TEXT_FAINT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background-color: {PANEL};
    border: 1px solid {BORDER_HI};
    border-radius: 8px;
    selection-background-color: {ACCENT_DARK};
    selection-color: #06201c;
    outline: none;
}}

/* ================= 滑块 ================= */
QSlider::groove:horizontal {{
    height: 6px;
    background: {SLOT};
    border: 1px solid {BORDER};
    border-radius: 3px;
}}
QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT_DIM}, stop:1 {ACCENT});
    border-radius: 3px;
}}
QSlider::handle:horizontal {{
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
    background: {TEXT};
    border: 2px solid {ACCENT};
}}
QSlider::handle:horizontal:hover {{ background: {ACCENT}; }}

/* ================= 标签页 ================= */
QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: {r}px;
    background: {PANEL};
    top: -1px;
}}
QTabBar::tab {{
    background: transparent;
    color: {TEXT_DIM};
    padding: 8px 18px;
    border: none;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{ color: {ACCENT}; border-bottom: 2px solid {ACCENT}; font-weight: bold; }}
QTabBar::tab:hover {{ color: {TEXT}; }}

/* ================= 表格 / 列表 ================= */
QTableWidget, QTableView, QListWidget, QTreeWidget {{
    background-color: {PANEL};
    alternate-background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    gridline-color: {GRID};
    selection-background-color: {ACCENT_DARK};
    selection-color: #eafffb;
    outline: none;
}}
QHeaderView::section {{
    background-color: {PANEL_ALT};
    color: {TEXT_DIM};
    border: none;
    border-right: 1px solid {BORDER};
    padding: 6px 8px;
    font-weight: bold;
}}
QTableCornerButton::section {{ background: {PANEL_ALT}; border: none; }}

/* ================= 滚动条 ================= */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: {BORDER_HI}; border-radius: 5px; min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{ background: {ACCENT_DARK}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_HI}; border-radius: 5px; min-width: 28px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

/* ================= 状态栏 ================= */
QStatusBar {{
    background: {PANEL};
    border-top: 1px solid {BORDER};
    color: {TEXT_DIM};
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ padding: 2px 8px; }}

/* ================= 其它 ================= */
QCheckBox, QRadioButton {{ spacing: 8px; color: {TEXT}; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid {BORDER_HI}; background: {PANEL_ALT};
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QRadioButton::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QProgressBar {{
    background: {PANEL_ALT}; border: 1px solid {BORDER};
    border-radius: 6px; text-align: center; color: {TEXT};
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT_DIM}, stop:1 {ACCENT});
    border-radius: 5px;
}}
QSplitter::handle {{ background: {BORDER}; }}
QSplitter::handle:hover {{ background: {ACCENT_DARK}; }}
QMessageBox {{ background-color: {PANEL}; }}
QMessageBox QLabel {{ color: {TEXT}; }}
QLabel#hint {{ color: {TEXT_DIM}; }}
QLabel#sectionTitle {{ color: {ACCENT}; font-weight: bold; font-size: 11pt; }}
QLabel#title {{ color: {TEXT}; font-weight: bold; }}
QLabel#accent {{ color: {ACCENT}; }}
QLabel#danger {{ color: {DANGER}; }}
QLabel#chip {{
    background: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 3px 10px;
    color: {TEXT_DIM};
}}
"""


def build_qss(asset_dir: str = "") -> str:
    qss = _qss()
    if not asset_dir:
        return qss
    base = asset_dir.replace("\\", "/")
    return qss + f"""
QComboBox::down-arrow {{ image: url("{base}/arrow_down.png"); width: 10px; height: 7px; border: none; margin-right: 8px; }}
QComboBox::down-arrow:on {{ image: url("{base}/arrow_down_hi.png"); }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border; subcontrol-position: top right; width: 18px;
    border: none; border-left: 1px solid {BORDER}; border-top-right-radius: 6px;
    background: {PANEL_HI};
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right; width: 18px;
    border: none; border-left: 1px solid {BORDER}; border-bottom-right-radius: 6px;
    background: {PANEL_HI};
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{base}/arrow_up.png"); width: 9px; height: 6px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{base}/arrow_down.png"); width: 9px; height: 6px; }}
QCheckBox::indicator:checked {{ image: url("{base}/check.png"); }}
"""


def _palette() -> QPalette:
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(BG))
    pal.setColor(QPalette.WindowText, QColor(TEXT))
    pal.setColor(QPalette.Base, QColor(PANEL_ALT))
    pal.setColor(QPalette.AlternateBase, QColor(PANEL))
    pal.setColor(QPalette.ToolTipBase, QColor(PANEL_ALT))
    pal.setColor(QPalette.ToolTipText, QColor(TEXT))
    pal.setColor(QPalette.Text, QColor(TEXT))
    pal.setColor(QPalette.Button, QColor(PANEL_ALT))
    pal.setColor(QPalette.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.BrightText, QColor(TX))
    pal.setColor(QPalette.Highlight, QColor(ACCENT_DARK))
    pal.setColor(QPalette.HighlightedText, QColor("#eafffb" if _MODE == "dark" else "#ffffff"))
    pal.setColor(QPalette.Link, QColor(ACCENT))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(TEXT_FAINT))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(TEXT_FAINT))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(TEXT_FAINT))
    return pal


def apply_theme(app: QApplication) -> None:
    """按当前模式安装调色板、QSS 与字体（可在运行中重复调用以切换主题）。"""
    app.setStyle("Fusion")
    app.setPalette(_palette())
    apply_font(app)
    app.setStyleSheet(build_qss(_ensure_asset_dir()))
