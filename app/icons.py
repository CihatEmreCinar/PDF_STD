from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QPushButton, QToolButton

try:
    import fluent_blue
except ImportError:
    fluent_blue = None

from app import theme

_VALID = set(fluent_blue.icon_names()) if fluent_blue is not None else set()
_CACHE = {}
_ALIASES = {
    "maximize": "maximize",
    "columns": "columns",
    "search": "search",
    "close": "close",
    "arrow-up": "arrow-up",
    "arrow-down": "arrow-down",
    "chevron-right": "chevron-right",
    "chevron-down": "chevron-down",
    "file": "file",
    "file-open": "folder-open",
    "folder-open": "folder-open",
    "save": "save",
    "undo": "undo",
    "redo": "redo",
    "zoom-in": "zoom-in",
    "zoom-out": "zoom-out",
    "edit": "edit",
    "image": "image",
    "tag": "tag",
    "cursor": "cursor",
    "rotate": "rotate",
    "copy": "copy",
    "download": "download",
    "box": "box",
    "form": "form",
    "lock": "lock",
    "wand": "wand",
    "archive": "archive",
    "bookmark": "bookmark",
    "file-text": "file-text",
    "settings": "settings",
    "trash": "trash",
    "file-code": "file-code",
}

_ACTION_ICONS = {
    "open": ("folder-open", False), "save": ("save", False), "save as": ("save", False),
    "print": ("file", True), "undo": ("undo", False), "redo": ("redo", False),
    "zoom in": ("zoom-in", False), "zoom out": ("zoom-out", False),
    "fit page": ("maximize", True), "fit width": ("columns", True),
    "search": ("search", False), "find": ("search", False),
    "sidebar": ("sidebar", False), "tool library": ("grid", False), "tools": ("grid", False),
    "full screen": ("maximize", True), "properties": ("file", True), "exit": ("log-out", False),
    "select text": ("cursor", False), "pen": ("edit", True), "edit text": ("type", False),
    "delete text": ("eraser", False), "type text": ("type", False), "highlight": ("edit", True),
    "underline": ("underline", False), "strikethrough": ("strikethrough", False),
    "move object": ("cursor", False), "delete object": ("trash", False),
    "scale object": ("sliders", False), "replace image": ("image", False),
    "redact": ("eraser", True), "crop": ("box", False), "flatten": ("layers", True),
    "rotate": ("rotate", False), "delete pages": ("trash", False),
    "duplicate": ("copy", False), "extract": ("scissors", False), "insert": ("upload", False),
    "merge": ("columns", True), "split": ("scissors", True), "add text": ("type", False),
    "add image": ("image", False), "stamp": ("tag", True), "page numbers": ("list-ordered", False),
    "watermark": ("droplet", True), "header": ("align-center", True),
    "rectangle": ("box", False), "ellipse": ("chart-pie", True), "line": ("ruler", True),
    "arrow": ("arrow-right", True), "sticky note": ("message", True),
    "annotation": ("edit", True), "color": ("palette", False), "fill form": ("form", False),
    "link": ("link", False), "bookmark": ("bookmark", False),
    "export images": ("image", False), "extract text": ("file-text", False),
    "pdf → word": ("file-text", True), "pdf to word": ("file-text", True),
    "pdf->word": ("file-text", True), "pdf -> word": ("file-text", True),
    "images → pdf": ("file", True), "text file → pdf": ("file-text", True),
    "images->pdf": ("file", True), "images -> pdf": ("file", True),
    "text->pdf": ("file-text", True), "text -> pdf": ("file-text", True),
    "compress": ("archive", False), "ocr": ("wand", False), "protect": ("lock", False),
    "password": ("unlock", True), "certificate": ("shield", True), "sign": ("edit", True),
    "verify": ("check-circle", False), "compare": ("columns", False),
    "blank page": ("plus", False), "reverse": ("refresh", True),
    "bookmarks": ("bookmark", False), "help": ("help", False),
    "shortcuts": ("keyboard", False), "about": ("info-circle", False),
    "converter hub": ("zap", False), "pages": ("file", False),
    "cancel": ("close", False), "close": ("close", False), "ok": ("check", False),
    "apply": ("check", False), "remove": ("trash", False), "add": ("plus", False),
    "stop": ("stop", False), "delete text": ("eraser", False),
}


def _resolve_color(value, state):
    if state == "disabled":
        return theme.TEXT_DISABLED
    if state in ("hover", "checked", "active"):
        return theme.NEON_CYAN
    if value is None:
        return theme.TEXT_SECONDARY
    if value.startswith("#"):
        return value
    try:
        return theme.color(value)
    except KeyError:
        return theme.TEXT_SECONDARY


def _tint(source, color, size):
    pixmap = source.pixmap(size, size)
    if pixmap.isNull():
        return QIcon()
    painter = QPainter(pixmap)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), QColor(color))
    painter.end()
    return QIcon(pixmap)


def icon(name, size=20, color=None, state=None):
    if fluent_blue is None:
        return QIcon()
    actual = _ALIASES.get(name, name)
    if actual not in _VALID:
        actual = "help"
    state = state or "normal"
    tint = _resolve_color(color, state)
    key = (actual, int(size), tint, state, theme.current_theme())
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    source = fluent_blue.icon(actual, size=int(size), color=tint)
    result = _tint(source, tint, int(size)) if state != "normal" else source
    _CACHE[key] = result
    return result


def action_icon_name(text):
    label = " ".join(text.replace("&", "").replace("…", "").lower().split())
    for phrase, mapping in sorted(_ACTION_ICONS.items(), key=lambda item: len(item[0]), reverse=True):
        if phrase in label:
            return mapping
    return "settings", True


def _set_icon(widget, name, size=16, color=None, state=None):
    widget.setIcon(icon(name, size=size, color=color, state=state))
    widget.setProperty("fluentIconName", name)
    widget.setProperty("fluentIconSize", size)
    widget.setProperty("fluentIconColor", color or "text-secondary")


def refresh_icons():
    _CACHE.clear()
    app = QApplication.instance()
    if app is None:
        return
    for window in app.topLevelWidgets():
        for action in window.findChildren(QObject):
            name = action.property("fluentIconName")
            if name:
                action.setIcon(icon(name, action.property("fluentIconSize") or 16,
                                    action.property("fluentIconColor")))
        for widget_type in (QPushButton, QToolButton):
            for widget in window.findChildren(widget_type):
                name = widget.property("fluentIconName")
                if name:
                    state = "disabled" if not widget.isEnabled() else (
                        "checked" if widget.isCheckable() and widget.isChecked() else "normal")
                    _set_icon(widget, name, widget.property("fluentIconSize") or 16,
                              "primary-text" if state == "checked" else widget.property("fluentIconColor"),
                              state=state)


class _DialogIconFilter(QObject):
    def eventFilter(self, watched, event):
        if isinstance(watched, (QPushButton, QToolButton)) and watched.property("fluentIconName"):
            name = watched.property("fluentIconName")
            size = watched.property("fluentIconSize") or 16
            color = watched.property("fluentIconColor")
            if event.type() == QEvent.Type.Enter and watched.isEnabled():
                _set_icon(watched, name, size, color, state="hover")
            elif event.type() == QEvent.Type.Leave:
                state = "disabled" if not watched.isEnabled() else (
                    "checked" if watched.isCheckable() and watched.isChecked() else "normal")
                if state == "checked":
                    color = "primary-text"
                _set_icon(watched, name, size, color, state=state)
            elif event.type() == QEvent.Type.EnabledChange:
                state = "disabled" if not watched.isEnabled() else (
                    "checked" if watched.isCheckable() and watched.isChecked() else "normal")
                if state == "checked":
                    color = "primary-text"
                _set_icon(watched, name, size, color, state=state)
        if event.type() == QEvent.Type.Show and isinstance(watched, QMenu):
            for action in watched.actions():
                if action.isSeparator() or not action.icon().isNull():
                    continue
                label = action.text().replace("&", "").strip()
                if not label:
                    continue
                name, _approx = action_icon_name(label)
                action.setIcon(icon(name, 16))
                action.setProperty("fluentIconName", name)
                action.setProperty("fluentIconSize", 16)
                action.setProperty("fluentIconColor", "text-secondary")
            if not watched.property("fluentHoverHooked"):
                watched.hovered.connect(lambda action, menu=watched: self._hover_action(menu, action))
                watched.aboutToHide.connect(lambda menu=watched: self._reset_menu(menu))
                watched.setProperty("fluentHoverHooked", True)
        if event.type() == QEvent.Type.Show and isinstance(watched, QDialog):
            for button in watched.findChildren(QPushButton):
                if button.icon().isNull() and button.text().strip():
                    name, _approx = action_icon_name(button.text())
                    _set_icon(button, name)
            for button in watched.findChildren(QToolButton):
                if button.icon().isNull() and button.text().strip():
                    name, _approx = action_icon_name(button.text())
                    _set_icon(button, name)
        return False

    @staticmethod
    def _hover_action(menu, action):
        for item in menu.actions():
            name = item.property("fluentIconName")
            if name:
                item.setIcon(icon(name, item.property("fluentIconSize") or 16,
                                  item.property("fluentIconColor")))
        name = action.property("fluentIconName")
        if name:
            action.setIcon(icon(name, action.property("fluentIconSize") or 16,
                                action.property("fluentIconColor"), state="hover"))

    @staticmethod
    def _reset_menu(menu):
        for action in menu.actions():
            name = action.property("fluentIconName")
            if name:
                action.setIcon(icon(name, action.property("fluentIconSize") or 16,
                                    action.property("fluentIconColor")))


_dialog_filter = None


def install_dialog_icons(app):
    global _dialog_filter
    if _dialog_filter is None:
        _dialog_filter = _DialogIconFilter(app)
        app.installEventFilter(_dialog_filter)
    theme.theme_changed_signal().connect(lambda _name: refresh_icons())
