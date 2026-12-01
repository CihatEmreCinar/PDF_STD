import re

from PySide6.QtCore import QEvent, QObject, QRunnable, QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QPixmap, QShortcut, QKeySequence
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QToolBar, QToolButton, QVBoxLayout,
                               QWidget, QWidgetAction)

from app.pro_window import ProWindow
from app.icons import icon
from app.theme import theme_changed_signal
from core import textedit
from core.textindex import TextIndex


class _BuildSignals(QObject):
    done = Signal(object, object)


class _BuildJob(QRunnable):
    def __init__(self, index, signals):
        super().__init__()
        self.index, self.signals = index, signals

    def run(self):
        error = None
        try:
            self.index.build()
        except Exception as exc:
            error = exc
        self.signals.done.emit(self.index, error)


class _RectSignals(QObject):
    done = Signal(int, int, object)
    failed = Signal(int, int, str)


class _RectsJob(QRunnable):
    def __init__(self, renderer, generation, page, ranges, signals):
        super().__init__()
        self.renderer = renderer
        self.generation = generation
        self.page = page
        self.ranges = ranges
        self.signals = signals

    def run(self):
        try:
            rects = self.renderer.range_rects(self.page, self.ranges)
        except Exception as exc:
            self.signals.failed.emit(self.generation, self.page, str(exc))
        else:
            self.signals.done.emit(self.generation, self.page, rects)


class _FindEdit(QLineEdit):
    nextKey = Signal()
    prevKey = Signal()
    closeKey = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            signal = self.prevKey if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else self.nextKey
            signal.emit()
            event.accept()
        elif event.key() == Qt.Key.Key_Escape:
            self.closeKey.emit()
            event.accept()
        else:
            super().keyPressEvent(event)


class FindPanel(QWidget):
    changed = Signal()
    nextRequested = Signal()
    prevRequested = Signal()
    closeRequested = Signal()
    replaceRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("findpanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(430)
        root = QVBoxLayout(self)
        root.setContentsMargins(5, 4, 5, 4)
        root.setSpacing(3)

        row = QHBoxLayout()
        row.setSpacing(2)
        self.replace_toggle = QToolButton()
        self.replace_toggle.setIcon(icon("chevron-right", 14))
        self.replace_toggle.setToolTip("Show replace")
        self.replace_toggle.setFixedWidth(20)
        self.replace_toggle.clicked.connect(self._toggle_replace)
        row.addWidget(self.replace_toggle)

        self.edit = _FindEdit()
        self.edit.setPlaceholderText("Find")
        self.edit.setClearButtonEnabled(True)
        row.addWidget(self.edit, 1)

        self.case = self._option("Aa", "Match case (Alt+C)")
        self.word = self._option("ab", "Match whole word (Alt+W)")
        self.regex = self._option(".*", "Use regular expression (Alt+R)")
        for button in (self.case, self.word, self.regex):
            row.addWidget(button)

        self.count = QLabel("")
        self.count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.count.setMinimumWidth(48)
        row.addWidget(self.count)

        self.prev = self._button("", "Previous match (Shift+Enter)")
        self.prev.setIcon(icon("arrow-up", 16))
        self.next = self._button("", "Next match (Enter)")
        self.next.setIcon(icon("arrow-down", 16))
        self.close_btn = self._button("", "Close (Esc)")
        self.close_btn.setIcon(icon("close", 14))
        row.addWidget(self.prev)
        row.addWidget(self.next)
        row.addWidget(self.close_btn)
        root.addLayout(row)

        self.replace_row = QWidget()
        replace_layout = QHBoxLayout(self.replace_row)
        replace_layout.setContentsMargins(22, 0, 0, 0)
        replace_layout.setSpacing(4)
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("Replace")
        self.replace_button = QToolButton()
        self.replace_button.setText("Replace All")
        self.replace_button.setIcon(icon("refresh", 14))
        self.replace_button.setToolTip("Replace all literal text matches")
        replace_layout.addWidget(self.replace_edit, 1)
        replace_layout.addWidget(self.replace_button)
        self.replace_row.hide()
        root.addWidget(self.replace_row)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.changed.emit)
        self.edit.textChanged.connect(lambda _text: self._timer.start())
        self.case.toggled.connect(self._option_changed)
        self.word.toggled.connect(self._option_changed)
        self.regex.toggled.connect(self._option_changed)
        self.edit.nextKey.connect(self.nextRequested)
        self.edit.prevKey.connect(self.prevRequested)
        self.edit.closeKey.connect(self.closeRequested)
        self.next.clicked.connect(self.nextRequested)
        self.prev.clicked.connect(self.prevRequested)
        self.close_btn.clicked.connect(self.closeRequested)
        self.replace_button.clicked.connect(self.replaceRequested)
        self._set_count("", False)
        self.adjustSize()
        theme_changed_signal().connect(self._refresh_theme)

    @staticmethod
    def _button(text, tip):
        button = QToolButton()
        button.setText(text)
        button.setToolTip(tip)
        return button

    def _option(self, text, tip):
        button = self._button(text, tip)
        button.setCheckable(True)
        return button

    def _option_changed(self, _checked):
        self._timer.start()

    def _toggle_replace(self):
        visible = not self.replace_row.isVisible()
        self.replace_row.setVisible(visible)
        self.replace_toggle.setIcon(icon("chevron-down" if visible else "chevron-right", 14))
        self.replace_toggle.setToolTip("Hide replace" if visible else "Show replace")
        self.adjustSize()

    def set_invalid(self, invalid):
        self.edit.setProperty("invalid", invalid)
        self.edit.style().unpolish(self.edit)
        self.edit.style().polish(self.edit)

    def set_count(self, text, invalid=False):
        self._set_count(text, invalid)

    def _set_count(self, text, invalid):
        self.count.setText(text)
        self.count.setObjectName("findCount")
        self.count.setProperty("invalid", invalid)
        self.count.style().unpolish(self.count)
        self.count.style().polish(self.count)

    def _refresh_theme(self, _name):
        self.replace_toggle.setIcon(icon(
            "chevron-down" if self.replace_row.isVisible() else "chevron-right", 14))
        self.prev.setIcon(icon("arrow-up", 16))
        self.next.setIcon(icon("arrow-down", 16))
        self.close_btn.setIcon(icon("close", 14))
        self.replace_button.setIcon(icon("refresh", 14))


class FindWindow(ProWindow):
    def __init__(self):
        super().__init__()
        self._index = None
        self._fmatches = []
        self._by_page = {}
        self._mrects = {}
        self._rect_done = set()
        self._rect_queue = []
        self._rect_inflight = False
        self._fmi = -1
        self._fgen = 0

        self._build_pool = QThreadPool(self)
        self._build_pool.setMaxThreadCount(1)
        self._build_signals = _BuildSignals()
        self._build_signals.done.connect(self._on_index_ready)
        self._rect_signals = _RectSignals()
        self._rect_signals.done.connect(self._on_rects_ready)
        self._rect_signals.failed.connect(self._on_rects_failed)

        self.findpanel = FindPanel(self.viewer.viewport())
        self.findpanel.hide()
        self.viewer.installEventFilter(self)
        self.viewer.viewport().installEventFilter(self)
        self._place_panel()
        self.findpanel.changed.connect(self._run_search)
        self.findpanel.nextRequested.connect(lambda: self._find(1))
        self.findpanel.prevRequested.connect(lambda: self._find(-1))
        self.findpanel.closeRequested.connect(self.hide_find)
        self.findpanel.replaceRequested.connect(self._replace_all)
        self.a_find.triggered.disconnect()
        self.a_find.triggered.connect(self.show_find)
        toolbar = self.findChild(QToolBar)
        if toolbar:
            for action in toolbar.actions():
                if isinstance(action, QWidgetAction) and action.defaultWidget() is self.search_box:
                    action.setVisible(False)

        QShortcut(QKeySequence("Alt+C"), self).activated.connect(
            lambda: self.findpanel.case.toggle())
        QShortcut(QKeySequence("Alt+W"), self).activated.connect(
            lambda: self.findpanel.word.toggle())
        QShortcut(QKeySequence("Alt+R"), self).activated.connect(
            lambda: self.findpanel.regex.toggle())

    def eventFilter(self, watched, event):
        if watched in (self.viewer, self.viewer.viewport()) and event.type() in (
                QEvent.Type.Resize, QEvent.Type.Show):
            QTimer.singleShot(0, self._place_panel)
        return super().eventFilter(watched, event)

    def _place_panel(self):
        if not hasattr(self, "findpanel"):
            return
        viewport = self.viewer.viewport()
        x = max(0, viewport.width() - self.findpanel.width() - 8)
        self.findpanel.move(x, 8)
        self.findpanel.raise_()

    def show_find(self):
        if not self.renderer:
            return
        self._place_panel()
        self.findpanel.show()
        selected = self._sel_text.strip()
        if selected and "\n" not in selected and len(selected) <= 60:
            self.findpanel.edit.setText(selected)
        self.findpanel.edit.setFocus()
        self.findpanel.edit.selectAll()
        if self.findpanel.edit.text() and not self._fmatches:
            self._run_search()

    def hide_find(self):
        self.findpanel.hide()
        self._reset_matches()
        self.viewer.setFocus()

    def stop_tool(self):
        if hasattr(self, "findpanel") and self.findpanel.isVisible():
            self.hide_find()
            return
        super().stop_tool()

    def find_next(self):
        self._find(1)

    def find_prev(self):
        self._find(-1)

    def _show(self, file, page=0, name=None):
        if hasattr(self, "findpanel"):
            self._reset_matches()
        super()._show(file, page, name)
        self._index = TextIndex(self.renderer)
        self._build_pool.start(_BuildJob(self._index, self._build_signals))
        if self.findpanel.isVisible() and self.findpanel.edit.text():
            QTimer.singleShot(0, self._run_search)

    def _on_index_ready(self, index, error):
        if index is not self._index:
            return
        if error is not None:
            self.findpanel.set_invalid(True)
            self.findpanel.set_count("Index error", True)
            self.statusBar().showMessage(str(error), 8000)
            return
        if index.ready and self.findpanel.isVisible() and self.findpanel.edit.text():
            self._run_search()

    def _clear_search(self):
        super()._clear_search()
        if hasattr(self, "findpanel"):
            self._reset_matches()

    def _reset_matches(self):
        self._fgen += 1
        self._fmatches, self._by_page, self._mrects = [], {}, {}
        self._rect_done, self._rect_queue = set(), []
        self._fmi = -1
        if self.renderer:
            self.viewer.set_search({})
        if hasattr(self, "findpanel"):
            self.findpanel.set_invalid(False)
            self.findpanel.set_count("")

    def _run_search(self):
        self._reset_matches()
        term = self.findpanel.edit.text()
        if not term or not self.renderer or self._index is None:
            return
        if not self._index.ready:
            self.findpanel.set_count("Indexing…")
            return
        try:
            self._fmatches = self._index.find(
                term,
                self.findpanel.case.isChecked(),
                self.findpanel.word.isChecked(),
                self.findpanel.regex.isChecked(),
            )
        except re.error as exc:
            self.findpanel.set_invalid(True)
            self.findpanel.set_count("Bad regex", True)
            self.statusBar().showMessage(f"Invalid regular expression: {exc}", 5000)
            return
        self.findpanel.set_invalid(False)
        if not self._fmatches:
            self.findpanel.set_count("No results", True)
            return
        for match_index, (page, _start, _count) in enumerate(self._fmatches):
            self._by_page.setdefault(page, []).append(match_index)
        self._fmi = next((k for k, (page, _, _) in enumerate(self._fmatches)
                          if page >= self._cur_page), 0)
        current_page = self._fmatches[self._fmi][0]
        self._queue_rects(current_page, first=True)
        self._rect_queue.extend(page for page in sorted(self._by_page) if page != current_page)
        self._show_current()
        QTimer.singleShot(0, lambda generation=self._fgen: self._start_next_rect(generation))

    def _find(self, step):
        if not self.renderer:
            return
        if not self.findpanel.isVisible():
            self.show_find()
            return
        if not self._fmatches:
            self._run_search()
            return
        self._fmi = (self._fmi + step) % len(self._fmatches)
        page = self._fmatches[self._fmi][0]
        self._queue_rects(page, first=True)
        self._show_current()
        QTimer.singleShot(0, lambda generation=self._fgen: self._start_next_rect(generation))

    def _queue_rects(self, page, first=False):
        if page in self._rect_done or page not in self._by_page or page in self._rect_queue:
            return
        if first:
            self._rect_queue.insert(0, page)
        else:
            self._rect_queue.append(page)

    def _start_next_rect(self, generation):
        if generation != self._fgen or self._rect_inflight or not self._rect_queue or not self.renderer:
            return
        page = self._rect_queue.pop(0)
        if page in self._rect_done:
            QTimer.singleShot(0, lambda: self._start_next_rect(generation))
            return
        matches = self._by_page[page]
        ranges = [(self._fmatches[k][1], self._fmatches[k][2]) for k in matches]
        self._rect_inflight = True
        self._build_pool.start(_RectsJob(self.renderer, generation, page, ranges, self._rect_signals))

    def _on_rects_ready(self, generation, page, rects):
        self._rect_inflight = False
        if generation == self._fgen and self.renderer:
            for match_index, match_rects in zip(self._by_page[page], rects):
                self._mrects[match_index] = match_rects
            self._rect_done.add(page)
            self._refresh_marks()
            if self._fmatches and self._fmatches[self._fmi][0] == page:
                self._show_current()
        QTimer.singleShot(0, lambda: self._start_next_rect(self._fgen))

    def _on_rects_failed(self, generation, page, error):
        self._rect_inflight = False
        if generation == self._fgen:
            self._rect_done.add(page)
            self.statusBar().showMessage(f"Could not calculate search highlights: {error}", 7000)
        QTimer.singleShot(0, lambda: self._start_next_rect(self._fgen))

    def _refresh_marks(self):
        if not self.renderer:
            return
        marks = {}
        for page in self._rect_done:
            if page not in self._by_page:
                continue
            geometry = self.renderer.geom(page)
            for match_index in self._by_page[page]:
                for rect in self._mrects.get(match_index, ()):
                    marks.setdefault(page, []).append(
                        self._rect_frac(geometry, rect) + (match_index == self._fmi,))
        self.viewer.set_search(marks)

    def _show_current(self):
        if not self._fmatches or self._fmi < 0:
            return
        page = self._fmatches[self._fmi][0]
        self.findpanel.set_count(f"{self._fmi + 1} of {len(self._fmatches)}")
        if self._fmi in self._mrects and self._mrects[self._fmi]:
            rect = self._mrects[self._fmi][0]
            fraction = self._rect_frac(self.renderer.geom(page), rect)
            self.viewer.go_to_point(page, fraction[1])
        else:
            self.viewer.go_to(page)
            self._queue_rects(page, first=True)
        self._refresh_marks()
        self.statusBar().showMessage(
            f"Match {self._fmi + 1} of {len(self._fmatches)}  (page {page + 1})", 4000)

    def _replace_all(self):
        find = self.findpanel.edit.text()
        if not self.renderer or not find:
            return
        replacement = self.findpanel.replace_edit.text()
        self._apply(textedit.find_replace, find, replacement, self.findpanel.case.isChecked(),
                    label="Replace done")
