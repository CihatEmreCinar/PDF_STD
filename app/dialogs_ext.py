from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from app.theme import contrast_text_for

class ReportDialog(QDialog):
    def __init__(self, title, text, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(780, 520)
        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        box.setPlainText(text)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(box)
        lay.addWidget(bb)


class FormDialog(QDialog):
    def __init__(self, fields, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Fill Form")
        self.resize(520, 560)
        inner = QWidget()
        form = QFormLayout(inner)
        self._w = {}
        for name, kind, val, extra in fields:
            if kind == "check":
                w = QCheckBox()
                w.setChecked(bool(val))
            elif kind == "choice" and extra:
                w = QComboBox()
                w.addItems(extra)
                w.setCurrentIndex(max(0, w.findText(val)))
            else:
                kind = "text" if kind == "choice" else kind
                w = QLineEdit(str(val))
            form.addRow(name, w)
            self._w[name] = (kind, w, extra)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(inner)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Apply")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(sc)
        lay.addWidget(bb)

    def values(self):
        out = {}
        for name, (kind, w, extra) in self._w.items():
            if kind == "check":
                out[name] = extra if w.isChecked() else "/Off"
            elif isinstance(w, QComboBox):
                out[name] = w.currentText()
            else:
                out[name] = w.text()
        return out


class AnnotDialog(QDialog):
    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Manage Annotations")
        self.resize(560, 420)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        for p, a, st, txt in items:
            it = QListWidgetItem(f"Page {p + 1}  -  {st}  -  {txt[:70]}")
            it.setData(Qt.ItemDataRole.UserRole, (p, a))
            self.list.addItem(it)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Remove selected")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(self.list)
        lay.addWidget(bb)

    def selected(self):
        return [it.data(Qt.ItemDataRole.UserRole) for it in self.list.selectedItems()]


class TextStyleDialog(QDialog):
    """Text + font family, size, B/I/U/S and color."""

    def __init__(self, title, text, families, family, size, color, bold, italic, underline, strike,
                 info="", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(480, 420)
        self._color = tuple(color)
        lay = QVBoxLayout(self)
        if info:
            lab = QLabel(info)
            lab.setWordWrap(True)
            lay.addWidget(lab)
        self.edit = QPlainTextEdit(text)
        lay.addWidget(self.edit)
        row = QHBoxLayout()
        self.fam = QComboBox()
        self.fam.addItems(families)
        self.fam.setCurrentIndex(max(0, self.fam.findText(family)))
        self.size = QDoubleSpinBox()
        self.size.setRange(1, 400)
        self.size.setDecimals(1)
        self.size.setSuffix(" pt")
        self.size.setValue(float(size))
        row.addWidget(self.fam, 1)
        row.addWidget(self.size)
        lay.addLayout(row)
        row2 = QHBoxLayout()
        self.b, self.i = QCheckBox("Bold"), QCheckBox("Italic")
        self.u, self.s = QCheckBox("Underline"), QCheckBox("Strikethrough")
        for cb, v in ((self.b, bold), (self.i, italic), (self.u, underline), (self.s, strike)):
            cb.setChecked(bool(v))
            row2.addWidget(cb)
        self.colbtn = QPushButton("Color…")
        self.colbtn.clicked.connect(self._pick)
        row2.addWidget(self.colbtn)
        lay.addLayout(row2)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._paint()

    def _paint(self):
        c = QColor.fromRgbF(*self._color)
        self.colbtn.setStyleSheet(f"background: {c.name()}; color: {contrast_text_for(c.name())};")

    def _pick(self):
        c = QColorDialog.getColor(QColor.fromRgbF(*self._color), self)
        if c.isValid():
            self._color = (c.redF(), c.greenF(), c.blueF())
            self._paint()

    def accept(self):
        if not self.edit.toPlainText().strip():
            QMessageBox.warning(self, self.windowTitle(), "Enter some text.")
            return
        super().accept()

    def values(self):
        return {"text": self.edit.toPlainText(), "family": self.fam.currentText(),
                "size": float(self.size.value()), "color": self._color, "bold": self.b.isChecked(),
                "italic": self.i.isChecked(), "underline": self.u.isChecked(), "strike": self.s.isChecked()}