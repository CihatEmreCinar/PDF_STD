import os

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout,
                               QCheckBox, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from app import theme
from core.page_manager import parse_ranges
from utils.qt_utils import pil_to_pixmap

EDGE = 8
MAX_W, MAX_H = 760, 620

_CURSORS = {
    "l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor,
    "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
    "lt": Qt.CursorShape.SizeFDiagCursor, "rb": Qt.CursorShape.SizeFDiagCursor,
    "rt": Qt.CursorShape.SizeBDiagCursor, "lb": Qt.CursorShape.SizeBDiagCursor,
    "move": Qt.CursorShape.SizeAllCursor,
}


class CropCanvas(QWidget):
    """Page image with an adjustable crop rectangle. Darkened area = will be removed."""

    def __init__(self, pixmap):
        super().__init__()
        self.pm = pixmap
        w, h = pixmap.width(), pixmap.height()
        self.setFixedSize(w, h)
        self.setMouseTracking(True)
        self.sel = QRect(int(w * 0.05), int(h * 0.05), int(w * 0.9), int(h * 0.9))
        self._mode = None
        self._orig = QRect()
        self._anchor = QPoint()

    def fractions(self):
        w, h, r = self.width(), self.height(), self.sel
        return (r.left() / w, r.top() / h, (r.right() + 1) / w, (r.bottom() + 1) / h)

    def _clamp(self, p):
        return QPoint(max(0, min(self.width() - 1, p.x())), max(0, min(self.height() - 1, p.y())))

    def _hit(self, p):
        r = self.sel
        near = lambda a, b: abs(a - b) <= EDGE
        in_x = r.left() - EDGE <= p.x() <= r.right() + EDGE
        in_y = r.top() - EDGE <= p.y() <= r.bottom() + EDGE
        m = ""
        if in_y and near(p.x(), r.left()):
            m += "l"
        elif in_y and near(p.x(), r.right()):
            m += "r"
        if in_x and near(p.y(), r.top()):
            m += "t"
        elif in_x and near(p.y(), r.bottom()):
            m += "b"
        if m:
            return m
        return "move" if r.contains(p) else None

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        p = self._clamp(e.position().toPoint())
        hit = self._hit(p)
        if hit:
            self._mode = hit
        else:
            self._mode = "new"
            self.sel = QRect(p, p)
        self._orig = QRect(self.sel)
        self._anchor = p

    def mouseMoveEvent(self, e):
        p = self._clamp(e.position().toPoint())
        if not (e.buttons() & Qt.MouseButton.LeftButton) or not self._mode:
            self.setCursor(_CURSORS.get(self._hit(p), Qt.CursorShape.CrossCursor))
            return
        if self._mode == "new":
            r = QRect(self._anchor, p).normalized()
        elif self._mode == "move":
            r = self._orig.translated(p - self._anchor)
            if r.left() < 0:
                r.translate(-r.left(), 0)
            if r.right() > self.width() - 1:
                r.translate(self.width() - 1 - r.right(), 0)
            if r.top() < 0:
                r.translate(0, -r.top())
            if r.bottom() > self.height() - 1:
                r.translate(0, self.height() - 1 - r.bottom())
        else:
            r = QRect(self._orig)
            if "l" in self._mode:
                r.setLeft(p.x())
            if "r" in self._mode:
                r.setRight(p.x())
            if "t" in self._mode:
                r.setTop(p.y())
            if "b" in self._mode:
                r.setBottom(p.y())
            r = r.normalized()
        self.sel = r
        self.update()

    def mouseReleaseEvent(self, e):
        self._mode = None

    def paintEvent(self, e):
        p = QPainter(self)
        p.drawPixmap(0, 0, self.pm)
        path = QPainterPath()
        path.addRect(0, 0, self.width(), self.height())
        path.addRect(self.sel)
        scrim = QColor(theme.SCRIM)
        scrim.setAlpha(120)
        p.fillPath(path, scrim)
        p.setPen(QPen(QColor(theme.NEON_CYAN), 2))
        p.drawRect(self.sel)


class CropDialog(QDialog):
    def __init__(self, renderer, page, total, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Crop Pages")
        self.page, self.total = page, total
        self.indices: list[int] = []
        self.frac = None

        w, h = renderer.page_size(page)
        scale = min(MAX_W / w, MAX_H / h)
        self.canvas = CropCanvas(pil_to_pixmap(renderer.render(page, scale)))

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Drag to draw the crop area; drag edges/corners or the inside to adjust.\n"
                             "The darkened area will be removed (preview). Undo is available after applying."))
        lay.addWidget(self.canvas, alignment=Qt.AlignmentFlag.AlignCenter)

        row = QHBoxLayout()
        row.addWidget(QLabel("Apply to:"))
        self.mode = QComboBox()
        self.mode.addItems(["This page only", "All pages", "Page range:"])
        self.range = QLineEdit(str(page + 1))
        self.range.setEnabled(False)
        self.mode.currentIndexChanged.connect(lambda k: self.range.setEnabled(k == 2))
        row.addWidget(self.mode)
        row.addWidget(self.range)
        lay.addLayout(row)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Apply crop")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def accept(self):
        r = self.canvas.sel
        if r.width() < 20 or r.height() < 20:
            QMessageBox.warning(self, "Crop", "Select a larger crop area.")
            return
        k = self.mode.currentIndex()
        if k == 0:
            idx = [self.page]
        elif k == 1:
            idx = list(range(self.total))
        else:
            try:
                idx = [i for g in parse_ranges(self.range.text(), self.total) for i in g]
            except ValueError as e:
                QMessageBox.warning(self, "Crop", str(e))
                return
        self.indices = idx
        self.frac = self.canvas.fractions()
        super().accept()


class MergeDialog(QDialog):
    def __init__(self, parent=None, initial_paths=None):
        super().__init__(parent)
        from PySide6.QtCore import QSettings

        self.setWindowTitle("Merge PDFs")
        self.resize(760, 420)
        self._settings = QSettings("PDFStudio", "PDFStudio")
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["PDF", "Page range (blank = all)", "Password"])
        self.table.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.table.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.bookmarks = QCheckBox("Add one file-name bookmark per input")
        self.bookmarks.setChecked(True)
        add, rm = QPushButton("Add files…"), QPushButton("Remove")
        add.clicked.connect(self._add)
        rm.clicked.connect(self._remove)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch()
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Merge")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Drag rows to set file order. Enter page ranges such as 1-3,7. "
                             "Password prompts are only for files you can already unlock."))
        lay.addWidget(self.table)
        lay.addLayout(row)
        lay.addWidget(self.bookmarks)
        lay.addWidget(bb)
        for path in initial_paths or []:
            self._add_path(path)

    def _add(self):
        folder = self._settings.value("converter/last_folder", "")
        files, _ = QFileDialog.getOpenFileNames(self, "Add PDFs", folder, "PDF files (*.pdf)")
        for f in files:
            self._add_path(f)
        if files:
            self._settings.setValue("converter/last_folder", os.path.dirname(files[-1]))

    def _add_path(self, path):
        from pypdf import PdfReader

        if any(self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) == path
               for row in range(self.table.rowCount())):
            return
        password = ""
        try:
            reader = PdfReader(path, strict=True)
            if reader.is_encrypted:
                password, ok = QInputDialog.getText(self, "PDF password",
                                                    f"Enter the known password for {os.path.basename(path)}:",
                                                    QLineEdit.EchoMode.Password)
                if not ok or not reader.decrypt(password):
                    QMessageBox.warning(self, "Merge", f"Could not unlock {os.path.basename(path)}.")
                    return
            if not reader.pages:
                raise ValueError("PDF contains no pages.")
        except Exception as exc:
            QMessageBox.warning(self, "Merge", f"Cannot read {os.path.basename(path)}:\n{exc}")
            return
        row = self.table.rowCount()
        self.table.insertRow(row)
        file_item = QTableWidgetItem(os.path.basename(path))
        file_item.setToolTip(path)
        file_item.setData(Qt.ItemDataRole.UserRole, path)
        file_item.setData(Qt.ItemDataRole.UserRole + 1, password)
        self.table.setItem(row, 0, file_item)
        self.table.setItem(row, 1, QTableWidgetItem(""))
        password_item = QTableWidgetItem("••••••" if password else "")
        password_item.setFlags(password_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        password_item.setToolTip("Password captured securely for this session." if password else
                                 "No password required.")
        self.table.setItem(row, 2, password_item)

    def _remove(self):
        for row in sorted({item.row() for item in self.table.selectedItems()}, reverse=True):
            self.table.removeRow(row)

    def paths(self):
        return [entry["path"] for entry in self.entries()]

    def entries(self):
        entries = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            entries.append({"path": item.data(Qt.ItemDataRole.UserRole),
                            "range": self.table.item(row, 1).text(),
                            "password": item.data(Qt.ItemDataRole.UserRole + 1) or ""})
        return entries

    def accept(self):
        if self.table.rowCount() < 2:
            QMessageBox.warning(self, "Merge", "Add at least two PDFs.")
            return
        from core.page_manager import parse_ranges
        from pypdf import PdfReader

        for entry in self.entries():
            try:
                reader = PdfReader(entry["path"], strict=True)
                if reader.is_encrypted and not reader.decrypt(entry["password"]):
                    raise ValueError("Incorrect PDF password.")
                if not reader.pages:
                    raise ValueError("PDF contains no pages.")
                parse_ranges(entry["range"], len(reader.pages))
            except Exception as exc:
                QMessageBox.warning(self, "Merge", f"{os.path.basename(entry['path'])}:\n{exc}")
                return
        super().accept()