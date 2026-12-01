from copy import deepcopy

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

try:
    from fluent_blue import ThemeManager
except ImportError:
    ThemeManager = None

THEMES = {
    "studio-neon-dark": {
        "BG": "#202124",
        "SURFACE": "#292A2D",
        "SURFACE_2": "#323438",
        "BORDER": "#505258",
        "TEXT": "#F3F3F3",
        "TEXT_SECONDARY": "#D2D3D6",
        "TEXT_MUTED": "#B8BBC2",
        "TEXT_DISABLED": "#A8ABB2",
        "NEON_CYAN": "#52B8FF",
        "NEON_SKY": "#65B7FF",
        "NEON_AZURE": "#1473E6",
        "NEON_INDIGO": "#788DFF",
        "ACCENT_TEXT": "#FFFFFF",
        "SUCCESS": "#50D890",
        "WARNING": "#FFC45C",
        "DANGER": "#FF8A8A",
        "ACCENT_SUBTLE": "#263B50",
        "CANVAS": "#1E1F21",
        "SCROLLBAR": "#65686E",
        "SCROLLBAR_HOVER": "#858990",
        "SEARCH_HIGHLIGHT": "#FFE066",
        "SEARCH_ACTIVE": "#FF9D3D",
        "SELECTION": "#1473E6",
    },
    "studio-light": {
        "BG": "#F1F6FF",
        "SURFACE": "#FFFFFF",
        "SURFACE_2": "#E7F0FF",
        "BORDER": "#AFC5E4",
        "TEXT": "#071B36",
        "TEXT_SECONDARY": "#29496E",
        "TEXT_MUTED": "#35577D",
        "TEXT_DISABLED": "#4A607B",
        "NEON_CYAN": "#006B91",
        "NEON_SKY": "#005F9E",
        "NEON_AZURE": "#0A6CFF",
        "NEON_INDIGO": "#4559C7",
        "ACCENT_TEXT": "#FFFFFF",
        "SUCCESS": "#067647",
        "WARNING": "#7A4A00",
        "DANGER": "#B42339",
        "ACCENT_SUBTLE": "#D8E9FF",
        "CANVAS": "#E7F0FF",
        "SCROLLBAR": "#B8CBE5",
        "SCROLLBAR_HOVER": "#8FAACD",
        "SEARCH_HIGHLIGHT": "#FFE066",
        "SEARCH_ACTIVE": "#F28C28",
        "SELECTION": "#0A6CFF",
    },
    "high-contrast": {
        "BG": "#000000",
        "SURFACE": "#000000",
        "SURFACE_2": "#101010",
        "BORDER": "#FFFFFF",
        "TEXT": "#FFFFFF",
        "TEXT_SECONDARY": "#FFFFFF",
        "TEXT_MUTED": "#F0F0F0",
        "TEXT_DISABLED": "#D8D8D8",
        "NEON_CYAN": "#00FFFF",
        "NEON_SKY": "#00B8FF",
        "NEON_AZURE": "#FFD400",
        "NEON_INDIGO": "#B9C9FF",
        "ACCENT_TEXT": "#000000",
        "SUCCESS": "#00FF85",
        "WARNING": "#FFD400",
        "DANGER": "#FF637D",
        "ACCENT_SUBTLE": "#202020",
        "CANVAS": "#101010",
        "SCROLLBAR": "#707070",
        "SCROLLBAR_HOVER": "#A0A0A0",
        "SEARCH_HIGHLIGHT": "#FFE066",
        "SEARCH_ACTIVE": "#FF9D3D",
        "SELECTION": "#00B8FF",
    },
}

_FLUENT_THEMES = {
    "studio-neon-dark": "dark",
    "studio-light": "light",
    "high-contrast": "high-contrast",
}
_FLUENT_ROLES = {
    "primary": "NEON_AZURE",
    "background": "BG",
    "surface": "SURFACE",
    "surface-secondary": "SURFACE_2",
    "surface-tertiary": "SURFACE_2",
    "surface-elevated": "SURFACE_2",
    "text-primary": "TEXT",
    "text-secondary": "TEXT_SECONDARY",
    "text-tertiary": "TEXT_MUTED",
    "text-disabled": "TEXT_DISABLED",
    "border": "BORDER",
    "border-subtle": "BORDER",
    "border-strong": "BORDER",
    "border-focus": "NEON_CYAN",
    "primary-text": "ACCENT_TEXT",
    "primary-subtle": "ACCENT_SUBTLE",
    "primary-subtle-hover": "ACCENT_SUBTLE",
    "selection": "ACCENT_SUBTLE",
    "selection-text": "TEXT",
    "scrollbar": "SCROLLBAR",
    "scrollbar-hover": "SCROLLBAR_HOVER",
    "success": "SUCCESS",
    "success-text": "SUCCESS",
    "warning": "WARNING",
    "warning-text": "WARNING",
    "error": "DANGER",
    "error-text": "DANGER",
    "info": "NEON_SKY",
    "info-text": "NEON_SKY",
}


class _ThemeSignals(QObject):
    changed = Signal(str)


_signals = _ThemeSignals()
_current_name = "studio-neon-dark"
_settings = QSettings("PDFStudio", "PDFStudio")
_fluent_registered = False


def _publish_tokens(name):
    global BG, SURFACE, SURFACE_2, SURFACE_RAISED, SIDEBAR, BORDER
    global TEXT, TEXT_SECONDARY, TEXT_MUTED, TEXT_DISABLED
    global NEON_CYAN, NEON_SKY, NEON_AZURE, NEON_INDIGO
    global ACCENT_TEXT
    global ACCENT, ACCENT_HOVER, ACCENT_SUBTLE, TEAL, CYAN
    global SUCCESS, WARNING, DANGER, PAGE, CANVAS, SCROLLBAR, SCROLLBAR_HOVER
    global SEARCH_HIGHLIGHT, SEARCH_ACTIVE, SELECTION, ACCENT_RGB, DANGER_RGB
    global HIGHLIGHT_RGB, PAGE_SHADOW, PAGE_TEXT, SCRIM, STYLESHEET, _current_name
    colors = THEMES[name]
    BG = colors["BG"]
    SURFACE = colors["SURFACE"]
    SURFACE_2 = colors["SURFACE_2"]
    SURFACE_RAISED = SURFACE_2
    SIDEBAR = SURFACE
    BORDER = colors["BORDER"]
    TEXT = colors["TEXT"]
    TEXT_SECONDARY = colors["TEXT_SECONDARY"]
    TEXT_MUTED = colors["TEXT_MUTED"]
    TEXT_DISABLED = colors["TEXT_DISABLED"]
    NEON_CYAN = colors["NEON_CYAN"]
    NEON_SKY = colors["NEON_SKY"]
    NEON_AZURE = colors["NEON_AZURE"]
    NEON_INDIGO = colors["NEON_INDIGO"]
    ACCENT_TEXT = colors["ACCENT_TEXT"]
    ACCENT = NEON_AZURE
    ACCENT_HOVER = NEON_CYAN
    ACCENT_SUBTLE = colors["ACCENT_SUBTLE"]
    TEAL = NEON_CYAN
    CYAN = NEON_SKY
    SUCCESS = colors["SUCCESS"]
    WARNING = colors["WARNING"]
    DANGER = colors["DANGER"]
    PAGE = "#FFFFFF"
    PAGE_TEXT = "#0A1426"
    PAGE_SHADOW = "#000000"
    SCRIM = "#000000"
    CANVAS = colors["CANVAS"]
    SCROLLBAR = colors["SCROLLBAR"]
    SCROLLBAR_HOVER = colors["SCROLLBAR_HOVER"]
    SEARCH_HIGHLIGHT = colors["SEARCH_HIGHLIGHT"]
    SEARCH_ACTIVE = colors["SEARCH_ACTIVE"]
    SELECTION = colors["SELECTION"]
    ACCENT_RGB = QColor(ACCENT).getRgbF()[:3]
    DANGER_RGB = QColor(DANGER).getRgbF()[:3]
    HIGHLIGHT_RGB = QColor(SEARCH_HIGHLIGHT).getRgbF()[:3]
    _current_name = name
    STYLESHEET = _build_stylesheet()


def _fluent_definition(name):
    colors = THEMES[name]
    return {
        "base": _FLUENT_THEMES[name],
        "label": name.replace("-", " ").title(),
        "colors": {role: colors[token] for role, token in _FLUENT_ROLES.items()},
        "tokens": {
            "radius": {"xs": 3, "sm": 5, "md": 6, "lg": 8, "xl": 10},
            "motion": {"duration-fast": 120, "duration-normal": 160, "duration-slow": 180},
        },
    }


def _register_fluent_themes():
    global _fluent_registered
    if ThemeManager is None:
        return
    if _fluent_registered:
        return
    for name in THEMES:
        ThemeManager.register_theme(name, _fluent_definition(name))
    _fluent_registered = True


def current_theme():
    return _current_name


def theme_tokens(name=None):
    return deepcopy(THEMES[name or _current_name])


def theme_changed_signal():
    return _signals.changed


def color(role):
    aliases = {
        "bg": "BG",
        "surface": "SURFACE",
        "surface_2": "SURFACE_2",
        "background": "BG",
        "text": "TEXT",
        "text_secondary": "TEXT_SECONDARY",
        "text-secondary": "TEXT_SECONDARY",
        "text-primary": "TEXT",
        "text-tertiary": "TEXT_MUTED",
        "text_muted": "TEXT_MUTED",
        "text-disabled": "TEXT_DISABLED",
        "accent": "NEON_AZURE",
        "cyan": "NEON_CYAN",
        "danger": "DANGER",
        "primary": "NEON_AZURE",
        "primary-text": "NEON_CYAN",
        "success": "SUCCESS",
        "warning": "WARNING",
        "error": "DANGER",
        "info": "NEON_SKY",
    }
    key = aliases.get(role, role)
    if key in THEMES[_current_name]:
        return THEMES[_current_name][key]
    return globals()[key]


def contrast_text_for(background):
    bg = QColor(background)
    black, white = QColor("#000000"), QColor("#FFFFFF")

    def luminance(c):
        vals = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
                for v in (c.redF(), c.greenF(), c.blueF())]
        return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]

    lb, lw = luminance(black), luminance(white)
    lbg = luminance(bg)
    return "#000000" if (lbg + 0.05) / (lb + 0.05) >= (lw + 0.05) / (lbg + 0.05) else "#FFFFFF"


def set_theme(name, app=None):
    if name not in THEMES:
        raise ValueError(f"Unknown theme: {name}")
    _register_fluent_themes()
    _publish_tokens(name)
    if ThemeManager is not None:
        ThemeManager.set_theme(name)
    _settings.setValue("appearance/theme", name)
    app = app or QApplication.instance()
    if app is not None:
        app.setPalette(build_palette())
        manager_styles = ThemeManager.stylesheet() if ThemeManager is not None else ""
        app.setStyleSheet(manager_styles + STYLESHEET)
    _signals.changed.emit(name)


def configure_theme(app):
    _register_fluent_themes()
    requested = _settings.value("appearance/theme", "studio-neon-dark")
    if requested not in THEMES:
        requested = "studio-neon-dark"
    set_theme(requested, app)
    from app.icons import install_dialog_icons
    install_dialog_icons(app)


def studio_icon(name, color="text-secondary", size=16):
    from app.icons import icon
    return icon(name, size=size, color=color)


def build_palette():
    palette = QPalette()
    values = {
        QPalette.ColorRole.Window: BG,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: SURFACE,
        QPalette.ColorRole.AlternateBase: SURFACE_2,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: SURFACE_2,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.BrightText: DANGER,
        QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: ACCENT_TEXT,
        QPalette.ColorRole.PlaceholderText: TEXT_MUTED,
        QPalette.ColorRole.ToolTipBase: SURFACE_2,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.Link: NEON_SKY,
    }
    for role, value in values.items():
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
            palette.setColor(group, role, QColor(value))
        disabled = TEXT_DISABLED if role in (
            QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
            QPalette.ColorRole.ButtonText, QPalette.ColorRole.PlaceholderText,
        ) else SURFACE_2
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(disabled))
    return palette


def _build_stylesheet():
    return f"""
QWidget {{
    color: {TEXT};
    font-family: "Segoe UI";
    font-size: 13px;
}}
QMainWindow, QMainWindow::separator {{ background: {BG}; }}
QMenuBar, QToolBar {{ background: {SURFACE}; color: {TEXT}; border: none; }}
QMenuBar {{ border-bottom: 1px solid {BORDER}; }}
QMenuBar::item {{ background: transparent; color: {TEXT_SECONDARY}; padding: 6px 10px; }}
QMenuBar::item:selected {{ background: {SURFACE_2}; color: {TEXT}; }}
QToolBar {{ spacing: 5px; padding: 5px 8px; border-bottom: 1px solid {BORDER}; }}
QToolBar QToolButton {{
    background: transparent; color: {TEXT_SECONDARY}; border: 1px solid transparent;
    border-radius: 6px; padding: 5px 8px; min-height: 28px;
}}
QToolBar QToolButton:hover {{ background: {SURFACE_2}; color: {TEXT}; border-color: {NEON_AZURE}; }}
QToolBar QToolButton:pressed {{ background: {ACCENT_SUBTLE}; color: {TEXT}; }}
QToolBar QToolButton:disabled {{ color: {TEXT_DISABLED}; }}
QToolBar::separator {{ background: {BORDER}; width: 1px; margin: 4px 5px; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: 6px; padding: 5px 7px; selection-background-color: {SELECTION};
    selection-color: {ACCENT_TEXT};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus,
QPlainTextEdit:focus, QTextEdit:focus {{ border: 1px solid {NEON_CYAN}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{
    background: {SURFACE}; color: {TEXT_DISABLED}; border-color: {BORDER};
}}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER};
    selection-background-color: {ACCENT_SUBTLE}; selection-color: {TEXT};
}}
QPushButton, QToolButton {{
    background: {SURFACE_2}; color: {TEXT_SECONDARY}; border: 1px solid {BORDER};
    border-radius: 6px; padding: 5px 9px; min-height: 26px;
}}
QPushButton:hover, QToolButton:hover {{
    background: {ACCENT_SUBTLE}; color: {TEXT}; border-color: {NEON_AZURE};
}}
QPushButton:pressed, QToolButton:pressed {{
    background: {NEON_AZURE}; color: {ACCENT_TEXT}; border-color: {NEON_CYAN};
}}
QPushButton:disabled, QToolButton:disabled {{
    background: {SURFACE}; color: {TEXT_DISABLED}; border-color: {BORDER};
}}
QPushButton:focus, QToolButton:focus {{ border: 1px solid {NEON_CYAN}; }}
QPushButton#primaryAction {{
    background: {NEON_AZURE}; color: {ACCENT_TEXT}; border-color: {NEON_CYAN}; font-weight: 600;
}}
QPushButton#primaryAction:hover {{ background: {NEON_CYAN}; }}
QCheckBox, QRadioButton {{ color: {TEXT_SECONDARY}; spacing: 7px; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 14px; height: 14px; background: {SURFACE_2}; border: 1px solid {BORDER};
}}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background: {NEON_AZURE}; border-color: {NEON_CYAN};
}}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {NEON_AZURE}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {TEXT}; border: 2px solid {NEON_CYAN}; width: 12px; height: 12px;
    margin: -5px 0; border-radius: 7px;
}}
QMenu {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ background: transparent; color: {TEXT_SECONDARY}; padding: 6px 24px; border-radius: 4px; }}
QMenu::item:selected {{ background: {ACCENT_SUBTLE}; color: {TEXT}; }}
QMenu::item:disabled {{ color: {TEXT_DISABLED}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
QTabBar {{ background: {BG}; color: {TEXT}; qproperty-drawBase: 0; }}
QTabBar#documentTabs {{
    background: {BG}; border-bottom: 1px solid {BORDER};
}}
QTabBar#documentTabs::tab {{
    background: {SURFACE}; color: {TEXT_SECONDARY}; border: 1px solid {BORDER};
    border-bottom: none; border-top-left-radius: 5px; border-top-right-radius: 5px;
    margin: 3px 2px 0; padding: 6px 12px; min-width: 90px;
}}
QTabBar#documentTabs::tab:selected {{
    background: {SURFACE_2}; color: {TEXT}; border-top: 2px solid {NEON_AZURE};
}}
QTabBar::tab {{
    background: transparent; color: {TEXT_SECONDARY}; border: none;
    border-bottom: 2px solid transparent; padding: 8px 14px; min-width: 90px;
}}
QTabBar::tab:hover {{ background: {SURFACE}; color: {TEXT}; }}
QTabBar::tab:selected {{ background: {SURFACE}; color: {TEXT}; border-bottom: 2px solid {NEON_CYAN}; }}
QTabWidget::pane {{ background: {SURFACE}; border: 1px solid {BORDER}; }}
QDockWidget {{ background: {SURFACE}; color: {TEXT}; }}
QDockWidget::title {{
    background: {SURFACE}; color: {TEXT_SECONDARY}; padding: 9px 10px;
    border-bottom: 1px solid {BORDER}; font-weight: 600;
}}
QDockWidget::close-button, QDockWidget::float-button {{ border: none; background: transparent; }}
QListWidget, QTreeWidget, QTableWidget {{
    background: {SURFACE}; color: {TEXT_SECONDARY}; border: none; outline: none;
}}
QListWidget::item, QTreeWidget::item {{ padding: 7px; border-radius: 4px; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
QListWidget::item:selected, QTreeWidget::item:selected {{
    background: {ACCENT_SUBTLE}; color: {TEXT}; border-left: 2px solid {NEON_CYAN};
}}
QScrollArea {{ background: {CANVAS}; border: none; }}
QScrollBar:vertical, QScrollBar:horizontal {{ background: {SURFACE}; border: none; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background: {SCROLLBAR}; border-radius: 4px; min-width: 10px; min-height: 10px;
}}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
    background: {SCROLLBAR_HOVER};
}}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QStatusBar {{
    background: {SURFACE}; color: {TEXT_SECONDARY}; border-top: 1px solid {BORDER};
}}
QStatusBar::item {{ border: none; }}
QToolTip {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER};
    padding: 5px 7px; border-radius: 5px;
}}
QSplitter::handle {{ background: {BORDER}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QWidget#viewerCanvas {{ background: {CANVAS}; }}
QWidget#toolLibraryDock {{
    background: {SURFACE}; border-left: 1px solid {BORDER};
}}
QWidget#toolLibraryDock QWidget#toolSection {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 7px;
}}
QLabel#appBrandTitle {{ color: {TEXT}; font-size: 12px; font-weight: 700; letter-spacing: 1px; }}
QWidget#pdfPage {{
    background: {PAGE}; color: {PAGE_TEXT}; border: 1px solid #D0D0D0;
}}
QWidget#pdfPage QLabel {{ background: transparent; color: {PAGE_TEXT}; }}
QWidget#pageHud {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: 9px;
}}
QWidget#pageHud QToolButton {{ min-width: 28px; min-height: 28px; padding: 2px; }}
QToolButton#toolSectionHeader {{
    background: {SURFACE}; color: {TEXT}; border: none; border-bottom: 1px solid {BORDER};
    border-radius: 4px; text-align: left; padding: 5px 7px; font-weight: 600;
}}
QWidget#toolSection {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; }}
QToolButton#toolAction {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 5px;
    text-align: left; padding-left: 8px;
}}
QToolButton#toolAction:hover {{ background: {ACCENT_SUBTLE}; border-color: {NEON_AZURE}; }}
QToolButton#toolAction:checked {{
    background: {ACCENT_SUBTLE}; color: {TEXT}; border: 1px solid {NEON_AZURE};
}}
QListWidget#pageThumbnails::item {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 5px;
    margin: 3px; padding: 5px;
}}
QListWidget#pageThumbnails::item:selected {{
    background: {ACCENT_SUBTLE}; border: 2px solid {NEON_AZURE}; color: {TEXT};
}}
QTreeWidget#documentBookmarks::item {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 4px;
    margin: 2px; padding: 5px;
}}
QTreeWidget#documentBookmarks::item:selected {{
    background: {ACCENT_SUBTLE}; border: 1px solid {NEON_AZURE}; color: {TEXT};
}}
QWidget#findpanel {{ background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER}; }}
QWidget#findpanel QLabel {{ background: transparent; color: {TEXT_SECONDARY}; }}
QWidget#findpanel QLineEdit {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER};
    padding: 4px 6px; border-radius: 4px;
}}
QWidget#findpanel QLineEdit:focus {{ border-color: {NEON_CYAN}; }}
QWidget#findpanel QLineEdit[invalid="true"] {{ border-color: {DANGER}; }}
QWidget#findpanel QToolButton:checked {{
    background: {ACCENT_SUBTLE}; color: {NEON_CYAN}; border-color: {NEON_CYAN};
}}
QWidget#findpanel QLabel#findCount {{ color: {TEXT_SECONDARY}; }}
QWidget#findpanel QLabel#findCount[invalid="true"] {{ color: {DANGER}; }}
"""


_publish_tokens(_current_name)
