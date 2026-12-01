from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

try:
    from fluent_blue import Command as FluentCommand
    from fluent_blue import CommandPalette as FluentPalette
    from fluent_blue import Kbd
except ImportError:
    FluentCommand = FluentPalette = Kbd = None

from app.icons import icon
from app.theme import theme_changed_signal


class CommandPalette:
    def __init__(self, parent, entries):
        self.parent = parent
        self.entries = []
        self._by_id = {}
        self._timer = None
        if FluentPalette is not None:
            self.widget = FluentPalette(
                parent, commands=[], shortcut="Ctrl+K",
                placeholder="Komut veya araç ara…",
            )
            self.widget.search.textChanged.connect(self._queue_decorate)
            self._timer = QTimer(self.widget)
            self._timer.setSingleShot(True)
            self._timer.setInterval(0)
            self._timer.timeout.connect(self._decorate)
            theme_changed_signal().connect(self._refresh_theme)
        else:
            self.widget = _FallbackPalette(parent)
            self.widget.shortcut.activated.connect(self.open)
        self.set_entries(entries)

    def set_entries(self, entries):
        self.entries = list(entries)
        self._by_id = {entry["id"]: entry for entry in self.entries}
        if FluentPalette is not None:
            commands = [
                FluentCommand(
                    id=entry["id"],
                    title=entry["title"],
                    subtitle=entry.get("subtitle", ""),
                    icon=entry.get("icon", "zap"),
                    keywords=entry.get("keywords", ""),
                    action=entry["action"],
                )
                for entry in self.entries
            ]
            self.widget.set_commands(commands)
            self._queue_decorate()
        else:
            self.widget.set_entries(self.entries)

    def open(self):
        if FluentPalette is not None:
            self.widget.open_palette()
        else:
            self.widget.open()

    def _queue_decorate(self, *_args):
        if self._timer is not None:
            self._timer.start()

    def _decorate(self):
        ids = self.widget.visible_ids()
        for index, command_id in enumerate(ids):
            item = self.widget.list.item(index)
            entry = self._by_id.get(command_id)
            if item is None or entry is None:
                continue
            row = QWidget(self.widget.list)
            row.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            layout = QHBoxLayout(row)
            layout.setContentsMargins(8, 0, 8, 0)
            layout.setSpacing(8)
            glyph = QLabel()
            glyph.setPixmap(icon(entry.get("icon", "zap"), 16).pixmap(16, 16))
            layout.addWidget(glyph)
            label = QLabel(entry["title"])
            layout.addWidget(label, 1)
            shortcut = entry.get("shortcut")
            if shortcut and Kbd is not None:
                layout.addWidget(Kbd(shortcut, parent=row, size="small"))
            item.setSizeHint(row.sizeHint())
            self.widget.list.setItemWidget(item, row)

    def _refresh_theme(self, _name):
        self.widget.refresh_theme()
        self._queue_decorate()


class _FallbackPalette(QWidget):
    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.Popup)
        from PySide6.QtGui import QKeySequence, QShortcut

        self.entries = []
        self.search = QLineEdit(self)
        self.search.setPlaceholderText("Komut veya araç ara…")
        self.list = QListWidget(self)
        layout = QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(self.list)
        self.search.textChanged.connect(self._filter)
        self.list.itemActivated.connect(self._activate)
        self.shortcut = QShortcut(QKeySequence("Ctrl+K"), parent)

    def set_entries(self, entries):
        self.entries = list(entries)
        self._filter(self.search.text())

    def open(self):
        self.search.clear()
        self._filter("")
        self.show()
        self.raise_()
        self.search.setFocus()

    def _filter(self, text):
        self.list.clear()
        query = text.casefold()
        for entry in self.entries:
            haystack = (entry["title"] + " " + entry.get("keywords", "")).casefold()
            if query in haystack:
                item = QListWidgetItem(entry["title"])
                item.setData(Qt.ItemDataRole.UserRole, entry["id"])
                item.setIcon(icon(entry.get("icon", "zap"), 16))
                self.list.addItem(item)

    def _activate(self, item):
        selected = next((entry for entry in self.entries if entry["id"] == item.data(Qt.ItemDataRole.UserRole)), None)
        if selected:
            self.hide()
            selected["action"]()
