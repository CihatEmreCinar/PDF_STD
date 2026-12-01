from bisect import bisect_right

from PySide6.QtCore import (QEvent, QPoint, QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QPainter, QPalette, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (QComboBox, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QHBoxLayout,
                               QLabel, QScrollArea, QSpinBox, QToolButton, QWidget)

from app import theme
from app.icons import icon
from app.render_pool import RenderPool
from app.theme import theme_changed_signal

PX_PER_PT = 96 / 72
PAGE_GAP = 16
PAGE_MARGIN = 20
LINE_TOOLS = ("line", "arrow")
VIEW_MODES = ("Continuous", "Single page", "Two pages", "Book")


class PageLabel(QLabel):
    """A rendered, interactive page widget; only visible pages are instantiated."""

    def __init__(self, viewer, index):
        super().__init__(viewer._host)
        self._v = viewer
        self.index = index
        self._p0 = None
        self._p1 = None
        self._pts = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setObjectName("pdfPage")
        self.setAutoFillBackground(True)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(theme.PAGE))
        palette.setColor(QPalette.ColorRole.Base, QColor(theme.PAGE))
        self.setScaledContents(True)
        self.setPalette(palette)
        self.setCursor(Qt.CursorShape.CrossCursor if viewer.tool else Qt.CursorShape.ArrowCursor)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 3)
        shade = QColor(theme.PAGE_SHADOW)
        shade.setAlpha(90)
        shadow.setColor(shade)
        self.setGraphicsEffect(shadow)

    def _clamp(self, point):
        point.setX(max(0, min(self.width() - 1, point.x())))
        point.setY(max(0, min(self.height() - 1, point.y())))
        return point

    def mousePressEvent(self, event):
        self._v._show_hud()
        if self._v.tool and event.button() == Qt.MouseButton.LeftButton:
            point = self._clamp(event.position().toPoint())
            self._p0 = self._p1 = point
            self._pts = [point] if self._v.tool == "pen" else None
            self.update()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        self._v._show_hud()
        if self._p0 is not None:
            self._p1 = self._clamp(event.position().toPoint())
            if self._pts is not None:
                self._pts.append(self._p1)
            self.update()
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._p0 is None:
            super().mouseReleaseEvent(event)
            return
        p0, p1, points = self._p0, self._clamp(event.position().toPoint()), self._pts
        self._p0 = None
        self._pts = None
        self.update()
        width, height = max(1, self.width()), max(1, self.height())
        if points is not None:
            if len(points) > 1:
                fractions = [self._v._display_to_page(self.index, p.x() / width, p.y() / height)
                             for p in points]
                self._v.pathDrawn.emit(self.index, fractions)
            return
        corners = [
            self._v._display_to_page(self.index, p0.x() / width, p0.y() / height),
            self._v._display_to_page(self.index, p1.x() / width, p1.y() / height),
        ]
        x0, y0 = corners[0]
        x1, y1 = corners[1]
        self._v.areaDrawn.emit(self.index, x0, y0, x1, y1)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        width, height = self.width(), self.height()
        for x0, y0, x1, y1, active in self._v._search.get(self.index, ()):
            color = QColor(theme.SEARCH_ACTIVE if active else theme.SEARCH_HIGHLIGHT)
            color.setAlpha(165 if active else 96)
            painter.fillRect(QRectF(x0 * width, y0 * height, (x1 - x0) * width, (y1 - y0) * height), color)
        selection = QColor(theme.NEON_AZURE)
        selection.setAlpha(90)
        for x0, y0, x1, y1 in self._v._sel.get(self.index, ()):
            painter.fillRect(QRectF(x0 * width, y0 * height, (x1 - x0) * width, (y1 - y0) * height), selection)
        if self.index == self._v._cur:
            painter.setPen(QPen(QColor(theme.NEON_AZURE), 2))
            painter.drawRect(self.rect().adjusted(1, 1, -2, -2))
        if self._p0 is None:
            return
        if self._pts is not None:
            painter.setPen(QPen(QColor(theme.NEON_AZURE), 2))
            painter.drawPolyline(self._pts)
            return
        painter.setPen(QPen(QColor(theme.NEON_CYAN), 1.5, Qt.PenStyle.DashLine))
        if self._v.tool in LINE_TOOLS:
            painter.drawLine(self._p0, self._p1)
        else:
            painter.drawRect(QRect(self._p0, self._p1).normalized())


class Viewer(QScrollArea):
    pageChanged = Signal(int)
    zoomChanged = Signal(float)
    viewModeChanged = Signal(str)
    areaDrawn = Signal(int, float, float, float, float)
    pathDrawn = Signal(int, list)

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setObjectName("pdfViewer")
        self._host = QWidget()
        self._host.setObjectName("viewerCanvas")
        self._host.setAutoFillBackground(True)
        self._host.setMouseTracking(True)
        palette = self._host.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(theme.CANVAS))
        self._host.setPalette(palette)
        self.setWidget(self._host)
        self._labels: dict[int, PageLabel] = {}
        self._renderer = None
        self._base_sizes = []
        self._page_rects = []
        self._page_rows = []
        self._row_starts = []
        self._zoom = 1.0
        self._cur = 0
        self._view_mode = "Continuous"
        self._rotations = {}
        self.tool = None
        self._rendered = {}
        self._pending = {}
        self._gen = 0
        self._pool = RenderPool()
        self._search: dict = {}
        self._sel: dict = {}
        self._hud_idle = False
        self._hud_visible = True
        self._zoom_anchor = None
        self._zoom_animation = QVariantAnimation(self)
        self._zoom_animation.setDuration(120)
        self._zoom_animation.valueChanged.connect(self._on_zoom_animation)
        self._hud = self._build_hud()
        for child in (self._hud, *self._hud.findChildren(QWidget)):
            child.setMouseTracking(True)
            child.installEventFilter(self)
        self._hud_timer = QTimer(self)
        self._hud_timer.setSingleShot(True)
        self._hud_timer.setInterval(2000)
        self._hud_timer.timeout.connect(self._dim_hud)
        self._position_hud()
        self._show_hud()
        self.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self.viewport().setMouseTracking(True)
        self.viewport().installEventFilter(self)
        theme_changed_signal().connect(self._refresh_theme)

    def _build_hud(self):
        hud = QWidget(self.viewport())
        hud.setObjectName("pageHud")
        hud.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(hud)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(5)
        self.hud_page = QSpinBox(hud)
        self.hud_page.setRange(1, 1)
        self.hud_page.setFixedWidth(72)
        self.hud_page.valueChanged.connect(lambda value: self.go_to(value - 1))
        layout.addWidget(self.hud_page)
        self.hud_total = QLabel("/ 0", hud)
        layout.addWidget(self.hud_total)
        self.hud_zoom_out = QToolButton(hud)
        self.hud_zoom_out.setIcon(icon("zoom-out", 16))
        self.hud_zoom_out.setToolTip("Zoom out")
        self.hud_zoom_out.clicked.connect(self.zoom_out)
        layout.addWidget(self.hud_zoom_out)
        self.hud_zoom = QLabel("100%", hud)
        self.hud_zoom.setMinimumWidth(44)
        self.hud_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.hud_zoom)
        self.hud_zoom_in = QToolButton(hud)
        self.hud_zoom_in.setIcon(icon("zoom-in", 16))
        self.hud_zoom_in.setToolTip("Zoom in")
        self.hud_zoom_in.clicked.connect(self.zoom_in)
        layout.addWidget(self.hud_zoom_in)
        self.hud_mode = QComboBox(hud)
        self.hud_mode.addItems(VIEW_MODES)
        self.hud_mode.currentTextChanged.connect(self.set_view_mode)
        layout.addWidget(self.hud_mode)
        hud.setGraphicsEffect(QGraphicsOpacityEffect(hud))
        hud.graphicsEffect().setOpacity(1.0)
        hud.adjustSize()
        return hud

    def eventFilter(self, watched, event):
        hud = getattr(self, "_hud", None)
        is_hud_child = hud is not None and (
            watched is hud or (isinstance(watched, QWidget) and hud.isAncestorOf(watched))
        )
        if watched is self.viewport() or is_hud_child:
            if watched is self.viewport() and event.type() == QEvent.Type.Resize:
                self._position_hud()
                if getattr(self, "_renderer", None):
                    self._rebuild_layout()
            elif event.type() in (QEvent.Type.MouseMove, QEvent.Type.Wheel):
                self._show_hud()
        return super().eventFilter(watched, event)

    def _position_hud(self):
        if not hasattr(self, "_hud"):
            return
        self._hud.adjustSize()
        x = max(8, (self.viewport().width() - self._hud.width()) // 2)
        y = max(8, self.viewport().height() - self._hud.height() - 14)
        self._hud.move(x, y)
        self._hud.raise_()

    def _show_hud(self):
        if not self._hud_visible or not hasattr(self, "_hud"):
            return
        effect = self._hud.graphicsEffect()
        effect.setOpacity(1.0)
        self._hud.show()
        self._hud.raise_()
        self._hud_timer.start()

    def _dim_hud(self):
        if self._hud_visible:
            self._hud.graphicsEffect().setOpacity(0.52)

    def set_hud_visible(self, visible):
        self._hud_visible = bool(visible)
        self._hud.setVisible(self._hud_visible)

    def _screen_dpr(self):
        handle = self.window().windowHandle()
        if handle is not None and handle.screen() is not None:
            return max(1.0, float(handle.screen().devicePixelRatio()))
        return max(1.0, float(self.devicePixelRatioF()))

    def set_tool(self, tool):
        self.tool = tool
        cursor = Qt.CursorShape.CrossCursor if tool else Qt.CursorShape.ArrowCursor
        for label in self._labels.values():
            label.setCursor(cursor)

    def set_search(self, rects):
        self._search = rects
        self._repaint()

    def set_selection(self, rects):
        self._sel = rects
        self._repaint()

    def _repaint(self):
        for label in self._labels.values():
            label.update()

    def clear(self):
        self._gen += 1
        self._pool.clear()
        self._pending.clear()
        self._rendered.clear()
        self._renderer = None
        self._base_sizes.clear()
        self._page_rects.clear()
        self._page_rows.clear()
        self._row_starts.clear()
        self._search, self._sel = {}, {}
        for label in self._labels.values():
            label.deleteLater()
        self._labels.clear()
        self._cur = 0
        self._host.resize(max(1, self.viewport().width()), max(1, self.viewport().height()))
        self._sync_hud()

    def load(self, renderer):
        self.clear()
        self._renderer = renderer
        self._base_sizes = [renderer.page_size(index) for index in range(len(renderer))]
        self._cur = 0
        from PySide6.QtCore import QSettings
        preferred_mode = QSettings("PDFStudio", "PDFStudio").value("viewer/view_mode", "Continuous")
        self._view_mode = preferred_mode if preferred_mode in VIEW_MODES else "Continuous"
        self._rotations = {}
        self.hud_mode.blockSignals(True)
        self.hud_mode.setCurrentText(self._view_mode)
        self.hud_mode.blockSignals(False)
        self._rebuild_layout()
        self.pageChanged.emit(0)
        self.zoomChanged.emit(self._zoom)
        self._sync_hud()
        self.viewModeChanged.emit(self._view_mode)

    @property
    def zoom(self):
        return self._zoom

    def set_zoom(self, zoom):
        self._zoom_animation.stop()
        anchor_y = max(0, self.viewport().height() // 2)
        anchor = self._page_at_viewport_y(anchor_y)
        self._apply_zoom(zoom, anchor_y, anchor)

    def _animate_zoom(self, zoom, anchor_y=None):
        if not self._renderer:
            return
        self._zoom_animation.stop()
        if anchor_y is None:
            anchor_y = self.viewport().height() // 2
        self._zoom_anchor = (anchor_y, self._page_at_viewport_y(anchor_y))
        self._zoom_animation.setStartValue(self._zoom)
        self._zoom_animation.setEndValue(max(0.1, min(6.0, zoom)))
        self._zoom_animation.start()

    def _on_zoom_animation(self, zoom):
        if self._zoom_anchor is not None:
            self._apply_zoom(zoom, *self._zoom_anchor)

    def _apply_zoom(self, zoom, anchor_y, page_anchor):
        if not self._renderer:
            return
        zoom = max(0.1, min(6.0, float(zoom)))
        if abs(zoom - self._zoom) < 0.0005:
            return
        old = self._zoom
        self._zoom = zoom
        self._gen += 1
        self._pool.clear()
        self._pending.clear()
        self._rendered.clear()
        self._rebuild_layout()
        page, fraction = page_anchor
        if page < len(self._page_rects) and self._page_rects[page] is not None:
            rect = self._page_rects[page]
            self.verticalScrollBar().setValue(max(0, int(rect[1] + fraction * rect[3] - anchor_y)))
        elif old != zoom:
            self.verticalScrollBar().setValue(
                round(self.verticalScrollBar().value() * zoom / old))
        self.zoomChanged.emit(self._zoom)
        self._sync_hud()

    def zoom_in(self):
        self._animate_zoom(self._zoom * 1.2)

    def zoom_out(self):
        self._animate_zoom(self._zoom / 1.2)

    def fit_width(self):
        if not self._renderer:
            return
        rows = self._rows()
        if not rows:
            return
        max_width = max(sum(self._oriented_size(page)[0] for page in row)
                        for row in rows)
        widest_row = max(len(row) for row in rows)
        available = self.viewport().width() - PAGE_MARGIN * 2 - PAGE_GAP * max(0, widest_row - 1)
        self.set_zoom(available / max(1, max_width * PX_PER_PT))

    def fit_page(self):
        if not self._renderer:
            return
        current_row = self._page_rows[self._cur] if self._cur < len(self._page_rows) else 0
        row_pages = self._rows()[current_row]
        row_width = sum(self._oriented_size(page)[0] for page in row_pages) + PAGE_GAP * (len(row_pages) - 1)
        row_height = max(self._oriented_size(page)[1] for page in row_pages)
        zoom_w = (self.viewport().width() - PAGE_MARGIN * 2) / max(1, row_width * PX_PER_PT)
        zoom_h = (self.viewport().height() - PAGE_MARGIN * 2) / max(1, row_height * PX_PER_PT)
        self.set_zoom(min(zoom_w, zoom_h))

    def set_view_mode(self, mode):
        if mode not in VIEW_MODES or mode == self._view_mode:
            return
        self._view_mode = mode
        self._rebuild_layout()
        self._sync_hud()
        self._save_view_settings()
        self.go_to(self._cur)
        self.viewModeChanged.emit(mode)

    def view_mode(self):
        return self._view_mode

    def rotate_view(self, page=None, clockwise=True):
        if not self._renderer:
            return
        index = self._cur if page is None else max(0, min(page, len(self._base_sizes) - 1))
        self._rotations[index] = (self._rotations.get(index, 0) + (90 if clockwise else -90)) % 360
        self._gen += 1
        self._pool.clear()
        self._pending.clear()
        self._rendered.clear()
        self._rebuild_layout()
        self._render_visible()

    def _rows(self):
        count = len(self._base_sizes)
        if self._view_mode == "Single page":
            return [(self._cur,)] if count else []
        if self._view_mode == "Two pages":
            return [tuple(range(i, min(i + 2, count))) for i in range(0, count, 2)]
        if self._view_mode == "Book":
            return ([(0,)] if count else []) + [
                tuple(range(i, min(i + 2, count))) for i in range(1, count, 2)
            ]
        return [(index,) for index in range(count)]

    def _oriented_size(self, page):
        width, height = self._base_sizes[page]
        if self._rotations.get(page, 0) % 180:
            return height, width
        return width, height

    def _rebuild_layout(self):
        if not self._renderer:
            return
        old_scroll = self.verticalScrollBar().value()
        rows = self._rows()
        page_count = len(self._base_sizes)
        self._page_rects = [None] * page_count
        self._page_rows = [0] * page_count
        self._row_starts = []
        layout_rows = []
        y = PAGE_MARGIN
        content_width = max(1, self.viewport().width())
        scale = self._zoom * PX_PER_PT
        for row_index, pages in enumerate(rows):
            dimensions = [(page, self._oriented_size(page)) for page in pages]
            widths = [max(1, round(size[0] * scale)) for _page, size in dimensions]
            heights = [max(1, round(size[1] * scale)) for _page, size in dimensions]
            row_width = sum(widths) + PAGE_GAP * max(0, len(widths) - 1)
            row_height = max(heights, default=1)
            left = max(PAGE_MARGIN, (content_width - row_width) // 2)
            self._row_starts.append(y)
            row_data = []
            x = left
            for idx, (page, _size) in enumerate(dimensions):
                height = heights[idx]
                rect = (x, y + (row_height - height) // 2, widths[idx], height)
                self._page_rects[page] = rect
                self._page_rows[page] = row_index
                row_data.append(page)
                x += widths[idx] + PAGE_GAP
            layout_rows.append(row_data)
            content_width = max(content_width, row_width + PAGE_MARGIN * 2)
            y += row_height + PAGE_GAP
        self._page_rows_data = layout_rows
        content_height = max(self.viewport().height(), y - PAGE_GAP + PAGE_MARGIN)
        self._host.resize(content_width, content_height)
        for page, label in tuple(self._labels.items()):
            rect = self._page_rects[page]
            if rect is None:
                label.deleteLater()
                del self._labels[page]
                self._rendered.pop(page, None)
                self._pending.pop(page, None)
                continue
            label.setGeometry(*rect)
            label.show()
        self.verticalScrollBar().setValue(min(old_scroll, self.verticalScrollBar().maximum()))
        self._render_visible()
        self._position_hud()

    def _page_at_viewport_y(self, y):
        if not self._renderer or not self._page_rects:
            return self._cur, 0.0
        document_y = self.verticalScrollBar().value() + y
        row = max(0, min(len(self._row_starts) - 1, bisect_right(self._row_starts, document_y) - 1))
        pages = self._page_rows_data[row]
        page = next((p for p in pages if self._page_rects[p][1] <= document_y
                     <= self._page_rects[p][1] + self._page_rects[p][3]), pages[0])
        rect = self._page_rects[page]
        return page, max(0.0, min(1.0, (document_y - rect[1]) / max(1, rect[3])))

    def go_to(self, index: int):
        if not self._base_sizes:
            return
        index = max(0, min(index, len(self._base_sizes) - 1))
        changed = index != self._cur
        self._cur = index
        if self._view_mode == "Single page":
            self._rebuild_layout()
            self.verticalScrollBar().setValue(0)
        elif self._page_rects[index] is not None:
            self.verticalScrollBar().setValue(max(0, self._page_rects[index][1] - PAGE_MARGIN))
        self._repaint()
        if changed:
            self.pageChanged.emit(index)
        self._sync_hud()
        self._show_hud()

    def go_to_point(self, index: int, fraction: float):
        if not self._base_sizes:
            return
        self.go_to(index)
        rect = self._page_rects[index]
        self.verticalScrollBar().setValue(
            max(0, int(rect[1] + max(0.0, min(1.0, fraction)) * rect[3]
                       - self.viewport().height() / 3)))

    def _display_to_page(self, page, x, y):
        rotation = self._rotations.get(page, 0) % 360
        if rotation == 90:
            return y, 1.0 - x
        if rotation == 180:
            return 1.0 - x, 1.0 - y
        if rotation == 270:
            return 1.0 - y, x
        return x, y

    def _toggle_page(self, amount):
        self.go_to(self._cur + amount)

    def keyPressEvent(self, event):
        key = event.key()
        modifiers = event.modifiers()
        if key == Qt.Key.Key_PageDown:
            self._toggle_page(1)
        elif key == Qt.Key.Key_PageUp:
            self._toggle_page(-1)
        elif key == Qt.Key.Key_Home:
            self.go_to(0)
        elif key == Qt.Key.Key_End:
            self.go_to(len(self._base_sizes) - 1)
        elif key == Qt.Key.Key_Space:
            self._toggle_page(-1 if modifiers & Qt.KeyboardModifier.ShiftModifier else 1)
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_in()
        elif key == Qt.Key.Key_Minus:
            self.zoom_out()
        elif key == Qt.Key.Key_R:
            self.rotate_view(clockwise=not bool(modifiers & Qt.KeyboardModifier.ShiftModifier))
        elif key == Qt.Key.Key_0 and modifiers & Qt.KeyboardModifier.ControlModifier:
            self.fit_page()
        elif key == Qt.Key.Key_1 and modifiers & Qt.KeyboardModifier.ControlModifier:
            self.fit_width()
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._renderer:
            self._rebuild_layout()
        self._position_hud()

    def showEvent(self, event):
        super().showEvent(event)
        window = self.window().windowHandle()
        if window is not None and not getattr(self, "_screen_hooked", False):
            window.screenChanged.connect(self._on_screen_changed)
            self._screen_hooked = True

    def _on_screen_changed(self, _screen):
        if self._renderer:
            self._gen += 1
            self._pool.clear()
            self._pending.clear()
            self._rendered.clear()
            self._render_visible()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            point = self.viewport().mapFrom(self, event.position().toPoint())
            self._animate_zoom(self._zoom * (1.15 if event.angleDelta().y() > 0 else 1 / 1.15), point.y())
            event.accept()
            return
        super().wheelEvent(event)

    def _render_visible(self):
        if not self._renderer or not self._row_starts:
            return
        top = self.verticalScrollBar().value()
        bottom = top + self.viewport().height()
        first = max(0, bisect_right(self._row_starts, top) - 1 - 2)
        last = min(len(self._row_starts), bisect_right(self._row_starts, bottom) + 2)
        wanted = {
            page for row in self._page_rows_data[first:last] for page in row
        }
        for page in wanted:
            rect = self._page_rects[page]
            if rect is None:
                continue
            label = self._labels.get(page)
            if label is None:
                label = PageLabel(self, page)
                self._labels[page] = label
                label.setGeometry(*rect)
                label.show()
            if self._rendered.get(page) != (self._zoom, self._screen_dpr(), self._rotations.get(page, 0)):
                if page not in self._pending:
                    self._request(page)
        for page, label in tuple(self._labels.items()):
            if page not in wanted:
                label.deleteLater()
                del self._labels[page]
                self._rendered.pop(page, None)
                self._pending.pop(page, None)

    def _request(self, page):
        zoom, generation, dpr = self._zoom, self._gen, self._screen_dpr()
        rotation = self._rotations.get(page, 0)
        self._pending[page] = (zoom, dpr, rotation)

        def done(image, page=page, zoom=zoom, generation=generation, dpr=dpr, rotation=rotation):
            if generation != self._gen:
                return
            if self._pending.get(page) != (zoom, dpr, rotation):
                return
            self._pending.pop(page, None)
            label = self._labels.get(page)
            if label is None or image.isNull():
                if label is not None:
                    label.setText("Page could not be rendered")
                return
            if rotation:
                image = image.transformed(QTransform().rotate(rotation), Qt.TransformationMode.SmoothTransformation)
                image.setDevicePixelRatio(dpr)
            if zoom != self._zoom:
                return
            label.setPixmap(QPixmap.fromImage(image))
            self._rendered[page] = (zoom, dpr, rotation)

        self._pool.request(self._renderer, page, zoom * PX_PER_PT, done, dpr=dpr)

    def _on_scroll(self, _value):
        self._render_visible()
        self._show_hud()
        if not self._renderer or not self._page_rects:
            return
        if self._view_mode == "Single page":
            return
        page, _fraction = self._page_at_viewport_y(self.viewport().height() // 3)
        center_x = self.horizontalScrollBar().value() + self.viewport().width() // 2
        row_pages = self._page_rows_data[self._page_rows[page]]
        page = min(row_pages, key=lambda p: abs(self._page_rects[p][0] + self._page_rects[p][2] // 2 - center_x))
        if page != self._cur:
            self._cur = page
            self.pageChanged.emit(page)
            self._repaint()
            self._sync_hud()

    def _sync_hud(self):
        if not hasattr(self, "hud_page"):
            return
        total = len(self._base_sizes)
        self.hud_page.blockSignals(True)
        self.hud_page.setRange(1, max(1, total))
        self.hud_page.setValue(self._cur + 1 if total else 1)
        self.hud_page.blockSignals(False)
        self.hud_total.setText(f"/ {total}")
        self.hud_zoom.setText(f"{round(self._zoom * 100)}%")
        self.hud_mode.blockSignals(True)
        self.hud_mode.setCurrentText(self._view_mode)
        self.hud_mode.blockSignals(False)

    def _save_view_settings(self):
        from PySide6.QtCore import QSettings
        QSettings("PDFStudio", "PDFStudio").setValue("viewer/view_mode", self._view_mode)

    def _refresh_theme(self, _name):
        palette = self._host.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(theme.CANVAS))
        self._host.setPalette(palette)
        for button, glyph in ((self.hud_zoom_out, "zoom-out"), (self.hud_zoom_in, "zoom-in")):
            button.setIcon(icon(glyph, 16))
        for label in self._labels.values():
            palette = label.palette()
            palette.setColor(QPalette.ColorRole.Window, QColor(theme.PAGE))
            palette.setColor(QPalette.ColorRole.Base, QColor(theme.PAGE))
            label.setPalette(palette)
            label.update()
