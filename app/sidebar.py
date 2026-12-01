from PySide6.QtCore import QItemSelectionModel, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QListView, QListWidget, QListWidgetItem, QTabWidget,
                               QTreeWidget, QTreeWidgetItem)

from app.render_pool import RenderPool
from app import theme
from app.icons import icon
from app.theme import theme_changed_signal

THUMB_W = 120


class Sidebar(QTabWidget):
    pageRequested = Signal(int)
    orderChanged = Signal(list)  # new order as list of old page indices

    def __init__(self):
        super().__init__()
        self._r = None
        self._cur = -1
        self._loading = False
        self._order_pending = False
        self._gen = 0
        self._pool = RenderPool()
        self._rendered = set()
        self._pending = set()
        self.setDocumentMode(True)
        self.setMovable(True)
        self.setMinimumWidth(178)

        self.thumbs = QListWidget()
        self.thumbs.setViewMode(QListView.ViewMode.ListMode)
        self.thumbs.setIconSize(QSize(THUMB_W, 170))
        self.thumbs.setSpacing(8)
        self.thumbs.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.thumbs.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.thumbs.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.thumbs.setObjectName("pageThumbnails")
        self.thumbs.setStyleSheet("QListWidget#pageThumbnails { padding: 8px; }")
        self.thumbs.verticalScrollBar().valueChanged.connect(
            lambda _value: QTimer.singleShot(0, self._render_visible))
        self.thumbs.itemClicked.connect(lambda it: self.pageRequested.emit(self.thumbs.row(it)))
        m = self.thumbs.model()
        for sig in (m.rowsMoved, m.rowsInserted, m.rowsRemoved):
            sig.connect(self._model_changed)

        self.bookmarks = QTreeWidget()
        self.bookmarks.setHeaderHidden(True)
        self.bookmarks.setObjectName("documentBookmarks")
        self.bookmarks.itemClicked.connect(self._bm_clicked)
        self.addTab(self.thumbs, icon("file", 16), "Pages")
        self.addTab(self.bookmarks, icon("bookmark", 16), "Bookmarks")
        theme_changed_signal().connect(self._refresh_theme)

    # ---- drag & drop reorder ----
    def _model_changed(self, *args):
        if self._loading or self._order_pending:
            return
        self._order_pending = True
        QTimer.singleShot(0, self._emit_order)

    def _emit_order(self):
        self._order_pending = False
        if self._loading or not self._r:
            return
        order = [self.thumbs.item(r).data(Qt.ItemDataRole.UserRole) for r in range(self.thumbs.count())]
        if None in order or len(order) != len(self._r):
            return
        if order != sorted(order):
            self.orderChanged.emit(order)

    def selected_pages(self) -> list[int]:
        return sorted(self.thumbs.row(it) for it in self.thumbs.selectedItems())

    # ---- loading ----
    def clear(self):
        self._gen += 1
        self._pool.clear()
        self._loading = True
        self._r = None
        self._cur = -1
        self._rendered.clear()
        self._pending.clear()
        self.thumbs.clear()
        self.bookmarks.clear()
        self._loading = False

    def load(self, renderer):
        self.clear()
        self._loading = True
        self._r = renderer
        for i in range(len(renderer)):
            it = QListWidgetItem(QIcon(), f"{i + 1:02d}")
            it.setData(Qt.ItemDataRole.UserRole, i)
            it.setSizeHint(QSize(THUMB_W + 36, 196))
            self.thumbs.addItem(it)
        self._loading = False

        stack: list[tuple[int, QTreeWidgetItem]] = []
        for level, title, page in renderer.toc():
            node = QTreeWidgetItem([title])
            node.setData(0, Qt.ItemDataRole.UserRole, page)
            while stack and stack[-1][0] >= level:
                stack.pop()
            if stack:
                stack[-1][1].addChild(node)
            else:
                self.bookmarks.addTopLevelItem(node)
            stack.append((level, node))
        self.bookmarks.expandToDepth(0)
        QTimer.singleShot(0, self._render_visible)

    def set_current(self, i: int):
        if not (0 <= i < self.thumbs.count()):
            return
        if 0 <= self._cur < self.thumbs.count():
            self.thumbs.item(self._cur).setBackground(QBrush())
            self.thumbs.item(self._cur).setForeground(QBrush(QColor(theme.TEXT_MUTED)))
        self._cur = i
        it = self.thumbs.item(i)
        it.setBackground(QBrush(QColor(theme.ACCENT_SUBTLE)))
        it.setForeground(QBrush(QColor(theme.TEXT)))
        self.thumbs.setCurrentRow(i, QItemSelectionModel.SelectionFlag.NoUpdate)
        self.thumbs.scrollToItem(it)
        QTimer.singleShot(0, self._render_visible)

    def _bm_clicked(self, item, _col):
        page = item.data(0, Qt.ItemDataRole.UserRole)
        if page is not None:
            self.pageRequested.emit(page)

    def _render_visible(self):
        if self._r is None or not self.thumbs.count():
            return
        top = self.thumbs.indexAt(QPoint(2, 0)).row()
        bottom = self.thumbs.indexAt(QPoint(2, max(0, self.thumbs.viewport().height() - 1))).row()
        if top < 0:
            top = max(0, self._cur)
        if bottom < 0:
            bottom = min(self.thumbs.count() - 1, top + 5)
        lo = max(0, top - 2)
        hi = min(self.thumbs.count(), bottom + 3)
        renderer, generation = self._r, self._gen
        for page in range(lo, hi):
            if page in self._rendered or page in self._pending:
                continue
            width, _height = renderer.page_size(page)
            self._pending.add(page)

            def done(image, page=page, generation=generation):
                self._pending.discard(page)
                if generation != self._gen or image.isNull() or page >= self.thumbs.count():
                    return
                self.thumbs.item(page).setIcon(QIcon(QPixmap.fromImage(image)))
                self._rendered.add(page)

            self._pool.request(renderer, page, THUMB_W / width, done,
                               dpr=max(1.0, float(self.devicePixelRatioF())))

    def _refresh_theme(self, _name):
        self.setTabIcon(0, icon("file", 16))
        self.setTabIcon(1, icon("bookmark", 16))
        if self._cur >= 0:
            self.set_current(self._cur)