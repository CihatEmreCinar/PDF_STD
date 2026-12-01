import os
import shutil
import tempfile

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QColorDialog, QDockWidget, QFileDialog, QInputDialog, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QSizePolicy, QSlider, QSpinBox, QSplitter, QTabBar,
                               QToolBar, QVBoxLayout, QWidget)

from app.dialogs import CropDialog, MergeDialog
from app.brand import application_icon, application_logo
from app.ext_actions import ExtActions
from app.icons import action_icon_name, icon as fluent_icon
from app.notify import notify
from app import theme
from app.sidebar import Sidebar
from app.theme import theme_changed_signal
from app.toolpanel import ToolPanel
from app.viewer import Viewer
from core import annotations as an
from core import pdf_editor as ed
from core import page_manager as pm
from core.compressor import compress_pdf
from core.converter import export_pages, extract_text, images_to_pdf, txt_to_pdf
from core.pdf_engine import make_working_copy, save_copy
from core.pdf_renderer import PasswordRequired, PdfOpenError, PdfRenderer

IMG_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)"
TOOL_LABELS = {"text": "Text added", "image": "Image added", "highlight": "Highlight added",
               "underline": "Underline added", "strikeout": "Strikethrough added", "rect": "Rectangle added",
               "ellipse": "Ellipse added", "line": "Line added", "arrow": "Arrow added", "stamp": "Stamp added"}


def _fmt_size(n):
    return f"{n / 1024:.0f} KB" if n < 1024 * 1024 else f"{n / (1024 * 1024):.2f} MB"


def _norm(p):
    return os.path.normcase(os.path.abspath(p))


class MainWindow(ExtActions, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDF Studio")
        self.setWindowIcon(application_icon())
        self.resize(1400, 820)
        self.renderer = None
        self.path = None          # file the user opened / last saved to
        self.workdir = None       # temp dir holding working copies (originals are never modified)
        self.hist: list[str] = []  # working-copy versions (undo/redo)
        self.hi = -1
        self.saved_hi = -1
        self._n = 0
        self._decrypted = False
        self._cur_page = 0
        self._tab_switching = False
        self._documents = {}
        self._brand_icon = None
        self._last_term = ""
        self._last_hit = None
        self.tool = None
        self.tool_props = {}
        self.ann_color = theme.ACCENT_RGB
        self._ann_color_custom = False

        self.viewer = Viewer()
        self.sidebar = Sidebar()
        split = QSplitter()
        split.addWidget(self.sidebar)
        split.addWidget(self.viewer)
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        split.setSizes([220, 980])
        self.doc_tabs = QTabBar()
        self.doc_tabs.setObjectName("documentTabs")
        self.doc_tabs.setDocumentMode(True)
        self.doc_tabs.setMovable(True)
        self.doc_tabs.setTabsClosable(True)
        self.doc_tabs.setExpanding(False)
        self.doc_tabs.setElideMode(Qt.TextElideMode.ElideRight)
        self.doc_tabs.currentChanged.connect(self._switch_document_tab)
        self.doc_tabs.tabCloseRequested.connect(self._close_document_tab)
        workspace = QWidget()
        workspace_layout = QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(0)
        workspace_layout.addWidget(self.doc_tabs)
        workspace_layout.addWidget(split, 1)
        self.setCentralWidget(workspace)

        self._build_toolbar()
        self._build_tools()
        self._build_status()
        QShortcut(QKeySequence("Esc"), self).activated.connect(self.stop_tool)

        self.viewer.pageChanged.connect(self._on_page_changed)
        self.viewer.zoomChanged.connect(self._on_zoom_changed)
        self.viewer.areaDrawn.connect(self._on_area)
        self.sidebar.pageRequested.connect(self.viewer.go_to)
        self.sidebar.orderChanged.connect(self._on_reorder)
        self._set_doc_enabled(False)

    # ================= UI =================
    def _act(self, text, slot, shortcut=None, icon=None):
        a = QAction(text, self)
        icon_name = icon or action_icon_name(text)[0]
        a.setIcon(fluent_icon(icon_name, 16))
        a.setProperty("fluentIconName", icon_name)
        a.setProperty("fluentIconSize", 16)
        a.setProperty("fluentIconColor", "text-secondary")
        if shortcut:
            if isinstance(shortcut, list):
                a.setShortcuts(shortcut)
            else:
                a.setShortcut(shortcut)
        a.triggered.connect(slot)
        return a

    def _build_toolbar(self):
        tb = QToolBar("Main")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tb.setIconSize(QSize(16, 16))
        tb.setFloatable(False)
        self.addToolBar(tb)
        brand = QLabel()
        brand.setContentsMargins(4, 0, 0, 0)
        brand.setToolTip("PDF Studio")
        self._brand_icon = brand
        self._refresh_brand_icon()
        title = QLabel("PDF STUDIO")
        title.setObjectName("appBrandTitle")
        tb.addWidget(brand)
        tb.addWidget(title)
        tb.addSeparator()
        self.a_open = self._act("Open", self.open_dialog, QKeySequence.StandardKey.Open, "folder-open")
        self.a_save = self._act("Save", self.save, QKeySequence.StandardKey.Save, "save")
        self.a_saveas = self._act("Save As", self.save_as, QKeySequence("Ctrl+Shift+S"))
        self.a_undo = self._act("Undo", self.undo, QKeySequence.StandardKey.Undo, "undo")
        self.a_redo = self._act("Redo", self.redo,
                                [QKeySequence(QKeySequence.StandardKey.Redo), QKeySequence("Ctrl+Y")], "redo")
        self.a_zin = self._act("Zoom In", self.viewer.zoom_in,
                               [QKeySequence("Ctrl++"), QKeySequence("Ctrl+=")], "zoom-in")
        self.a_zout = self._act("Zoom Out", self.viewer.zoom_out, QKeySequence("Ctrl+-"), "zoom-out")
        self.a_fitpage = self._act("Fit Page", self.viewer.fit_page, QKeySequence("Ctrl+0"), "maximize")
        self.a_fitw = self._act("Fit Width", self.viewer.fit_width, QKeySequence("Ctrl+1"), "columns")
        self.a_find = self._act("Search", self.find_next, QKeySequence.StandardKey.Find, "search")

        tb.addAction(self.a_open)
        tb.addAction(self.a_save)
        tb.addAction(self.a_saveas)
        tb.addSeparator()
        tb.addAction(self.a_undo)
        tb.addAction(self.a_redo)
        tb.addSeparator()
        for a in (self.a_zout, self.a_zin, self.a_fitpage, self.a_fitw):
            tb.addAction(a)
        tb.addSeparator()
        self.spin = QSpinBox()
        self.spin.setMinimum(1)
        self.spin.valueChanged.connect(lambda v: self.viewer.go_to(v - 1))
        self.total_lbl = QLabel(" / 0 ")
        tb.addWidget(self.spin)
        tb.addWidget(self.total_lbl)
        tb.addSeparator()
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search text…  (Enter)")
        self.search_box.setFixedWidth(220)
        self.search_box.returnPressed.connect(self.find_next)
        tb.addWidget(self.search_box)
        tb.addAction(self.a_find)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        self._corner_logo = QLabel()
        self._corner_logo.setObjectName("appCornerLogo")
        self._corner_logo.setToolTip("PDF Studio")
        self._corner_logo.setFixedSize(38, 38)
        self._corner_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._corner_logo.setPixmap(application_logo(32))
        tb.addWidget(self._corner_logo)
        self._doc_widgets = [self.a_save, self.a_saveas, self.a_zin, self.a_zout, self.a_fitpage, self.a_fitw,
                             self.a_find, self.spin, self.search_box]
        theme_changed_signal().connect(self._on_theme_changed)

    def _refresh_brand_icon(self):
        if self._brand_icon is not None:
            self._brand_icon.setPixmap(fluent_icon("file", 20, "primary-text").pixmap(20, 20))

    def _on_theme_changed(self, _name):
        self._refresh_brand_icon()
        if not self._ann_color_custom:
            self.ann_color = theme.ACCENT_RGB

    def _build_tools(self):
        dock = QDockWidget("Tool Library", self)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable |
                         QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        dock.setMinimumWidth(252)
        dock.setMaximumWidth(420)
        dock.setObjectName("toolLibraryDock")
        self.panel = P = ToolPanel()

        sel = "Applies to the selected thumbnails, or the current page if none are selected."
        ov = "Adds new content on top of the page (existing page text is not edited). Drag on the page; Esc stops."

        s = P.section("Page Management", expanded=True)
        s.add("Rotate Left", lambda: self.rotate(270), sel)
        s.add("Rotate Right", lambda: self.rotate(90), sel)
        s.add("Delete Pages", self.delete_pages, sel)
        s.add("Duplicate Pages", self.duplicate_pages, sel)
        s.add("Extract Pages…", self.extract, sel)
        s.add("Insert from PDF…", self.insert, "Insert pages from another PDF.")
        s.add("Crop Pages…", self.crop, "Crop the current page or several pages.")
        s.add("Merge PDFs…", self.merge, "Combine several PDFs into one new file.", needs_doc=False)
        s.add("Split PDF…", self.split)

        s = P.section("Objects", expanded=True)
        s.add("Add Text…", lambda: self.start_tool("text"), ov)
        s.add("Stamp…", lambda: self.start_tool("stamp"), ov)
        s.add("Page Numbers…", self.page_numbers, "Adds page numbers to all pages.")

        s = P.section("Image Tools")
        s.add("Add Image…", lambda: self.start_tool("image"), ov)

        s = P.section("Annotation")
        s.add("Highlight", lambda: self.start_tool("highlight"), ov)
        s.add("Underline", lambda: self.start_tool("underline"), ov)
        s.add("Strikethrough", lambda: self.start_tool("strikeout"), ov)
        s.add("Rectangle", lambda: self.start_tool("rect"), ov)
        s.add("Ellipse", lambda: self.start_tool("ellipse"), ov)
        s.add("Line", lambda: self.start_tool("line"), ov)
        s.add("Arrow", lambda: self.start_tool("arrow"), ov)
        s.add("Sticky Note (comment)", lambda: self.start_tool("note"),
              "Real PDF comment annotation. Click on the page.")
        s.add("Manage Annotations…", self.manage_annotations, "List and remove real annotation objects.")
        s.add("Color…", self.pick_color, "Color for text, marks, shapes and stamps (highlight is always yellow).")
        s.add("Stop tool (Esc)", self.stop_tool)

        s = P.section("Forms & Signing")
        s.add("Fill Form…", self.fill_form, "Fill AcroForm fields (text, checkbox, choice).")

        s = P.section("Document Operations")
        s.add("Export as Images…", self.export_images, "Export pages as PNG or JPEG.")
        s.add("Extract Text (TXT)…", self.export_text)
        s.add("PDF → Word (DOCX)…", self.export_docx, "Optional: needs pdf2docx (AGPL).")
        s.add("Images → PDF…", self.images_to_pdf_action, "Combine images into a new PDF.", needs_doc=False)
        s.add("Text file → PDF…", self.txt_to_pdf_action, needs_doc=False)

        s = P.section("Optimize")
        s.add("Compress PDF…", self.compress, "Writes a smaller copy as a new file.")

        s = P.section("Converter Hub")
        s.add("Open Converter Hub…", self.open_converter_hub,
              "Batch conversion center for PDF, office documents and images.", needs_doc=False)

        s = P.section("OCR")
        s.add("OCR Document… (Turkish/English)", self.ocr_document,
              "Makes scanned pages searchable. Needs OCRmyPDF + Tesseract.")

        s = P.section("Security")
        s.add("Protect with Password…", self.protect_document, "AES-256. Saves a new file.")
        s.add("Remove Password (save copy)…", self.unlock_copy,
              "For a PDF you opened with its password: saves an unprotected copy.")
        s.add("Create Signing Certificate…", self.create_certificate, "Self-signed .pfx.", needs_doc=False)
        s.add("Sign Document…", self.sign_document, "Digital signature with a .pfx / .p12 certificate.")
        s.add("Verify Signatures…", self.verify_signatures, needs_doc=False)

        s = P.section("Compare")
        s.add("Compare Documents…", self.compare_documents, "Text and visual differences against another PDF.")

        s = P.section("Help")
        s.add("Tool library status…", self.show_tool_status, "Installed libraries, Tesseract, language data.",
              needs_doc=False)

        dock.setWidget(P)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)

    def _build_status(self):
        sb = self.statusBar()
        self.page_lbl = QLabel("Page – / –")
        self.zoom_lbl = QLabel("100%")
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(10, 600)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(112)
        self.zoom_slider.setToolTip("Zoom")
        self.zoom_slider.valueChanged.connect(lambda value: self.viewer.set_zoom(value / 100))
        self._doc_widgets.append(self.zoom_slider)
        self.info_lbl = QLabel("No document")
        sb.addWidget(self.page_lbl)
        sb.addWidget(self.zoom_lbl)
        sb.addWidget(self.zoom_slider)
        self._set_doc_enabled(False)
        sb.addPermanentWidget(self.info_lbl)

    def _on_zoom_changed(self, zoom):
        self.zoom_lbl.setText(f"{round(zoom * 100)}%")
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(round(zoom * 100))
        self.zoom_slider.blockSignals(False)

    def _set_doc_enabled(self, on: bool):
        for w in self._doc_widgets:
            w.setEnabled(on)
        self.panel.set_doc_enabled(on)
        self._update_undo()

    def _update_undo(self):
        on = self.renderer is not None
        self.a_undo.setEnabled(on and self.hi > 0)
        self.a_redo.setEnabled(on and self.hi < len(self.hist) - 1)

    def _dirty(self):
        return self.renderer is not None and self.hi != self.saved_hi

    def _refresh_title(self):
        name = os.path.basename(self.path) if self.path else "PDF Studio"
        self.setWindowTitle(f"{'*' if self._dirty() else ''}{name} — PDF Studio")
        if self.path:
            index = self._find_tab(self.path)
            if index >= 0:
                self.doc_tabs.setTabText(index, f"{'* ' if self._dirty() else ''}{name}")
        self._update_undo()

    def _active_document_state(self):
        if not self.path or not self.workdir or not self.hist or self.hi < 0:
            return None
        return {
            "path": self.path,
            "workdir": self.workdir,
            "hist": list(self.hist),
            "hi": self.hi,
            "saved_hi": self.saved_hi,
            "next_version": self._n,
            "decrypted": self._decrypted,
            "page": self._cur_page,
            "zoom": self.viewer.zoom,
        }

    def _store_active_document(self):
        state = self._active_document_state()
        if state is not None:
            self._documents[_norm(self.path)] = state

    def _restore_document_state(self, state):
        self.path = state["path"]
        self.workdir = state["workdir"]
        self.hist = list(state["hist"])
        self.hi = state["hi"]
        self.saved_hi = state["saved_hi"]
        self._n = state["next_version"]
        self._decrypted = state["decrypted"]
        self._cur_page = state["page"]

    def _activate_document(self, path):
        state = self._documents.get(_norm(path))
        if state is None:
            return False
        self._store_active_document()
        previous = self._active_document_state()
        target_page = state["page"]
        self._restore_document_state(state)
        try:
            self._show(self.hist[self.hi], target_page, os.path.basename(self.path))
            self.viewer.set_zoom(state["zoom"])
            self.viewer.go_to(target_page)
        except Exception as exc:
            if previous is not None:
                self._restore_document_state(previous)
            QMessageBox.critical(self, "Cannot switch document", str(exc))
            return False
        self._set_doc_enabled(True)
        self._sync_document_tab(self.path)
        self._refresh_title()
        return True

    def _find_tab(self, path):
        target = _norm(path)
        for index in range(self.doc_tabs.count()):
            tab_path = self.doc_tabs.tabData(index)
            if tab_path and _norm(tab_path) == target:
                return index
        return -1

    def _sync_document_tab(self, path):
        index = self._find_tab(path)
        if index < 0:
            index = self.doc_tabs.addTab(os.path.basename(path))
        self.doc_tabs.setTabData(index, path)
        self.doc_tabs.setTabToolTip(index, path)
        self.doc_tabs.setTabText(index, f"{'* ' if self._dirty() else ''}{os.path.basename(path)}")
        self._tab_switching = True
        self.doc_tabs.setCurrentIndex(index)
        self._tab_switching = False

    def _switch_document_tab(self, index):
        if self._tab_switching or index < 0:
            return
        path = self.doc_tabs.tabData(index)
        if not path or (self.path and _norm(path) == _norm(self.path)):
            return
        if not self._activate_document(path):
            current = self._find_tab(self.path) if self.path else -1
            self._tab_switching = True
            self.doc_tabs.setCurrentIndex(current)
            self._tab_switching = False

    def _close_document_tab(self, index):
        if index < 0:
            return
        path = self.doc_tabs.tabData(index)
        if self.path and path and _norm(path) == _norm(self.path):
            if not self._confirm_discard():
                return
            self._remove_active_document_tab()
            return
        if path:
            state = self._documents.get(_norm(path))
            active_path = self.path
            if state and state["hi"] != state["saved_hi"]:
                if not self._activate_document(path) or not self._confirm_discard():
                    if active_path:
                        self._activate_document(active_path)
                    return
                self._remove_active_document_tab()
                return
            state = self._documents.pop(_norm(path), None)
            if state:
                shutil.rmtree(state["workdir"], ignore_errors=True)
        self.doc_tabs.removeTab(index)

    def _remove_active_document_tab(self):
        path = self.path
        index = self._find_tab(path) if path else -1
        if path:
            self._documents.pop(_norm(path), None)
        if self.workdir:
            shutil.rmtree(self.workdir, ignore_errors=True)
        self.viewer.clear()
        self.sidebar.clear()
        if self.renderer:
            self.renderer.close()
            self.renderer = None
        self._tab_switching = True
        if index >= 0:
            self.doc_tabs.removeTab(index)
        self._tab_switching = False
        self._clear_active_document()
        if self.doc_tabs.count():
            next_index = min(max(index, 0), self.doc_tabs.count() - 1)
            next_path = self.doc_tabs.tabData(next_index)
            self._activate_document(next_path)

    def _clear_active_document(self):
        self.path = None
        self.workdir = None
        self.hist, self.hi, self.saved_hi, self._n = [], -1, -1, 0
        self._decrypted = False
        self._cur_page = 0
        self._clear_search()
        self.viewer.clear()
        self.sidebar.clear()
        self.spin.setValue(1)
        self.total_lbl.setText(" / 0 ")
        self.page_lbl.setText("Page – / –")
        self.info_lbl.setText("No document")
        self._set_doc_enabled(False)
        self._refresh_title()

    # ================= open / show =================
    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open PDF", "", "PDF files (*.pdf)")
        if path:
            self.open_path(path)

    def open_path(self, path: str):
        if self.path and _norm(self.path) == _norm(path):
            return
        existing = self._documents.get(_norm(path))
        if existing:
            self._activate_document(path)
            return
        self._store_active_document()
        password = None
        while True:
            try:
                r = PdfRenderer(path, password)
                break
            except PasswordRequired:
                password, ok = QInputDialog.getText(self, "Password required",
                                                    "This PDF is password-protected:", QLineEdit.EchoMode.Password)
                if not ok:
                    return
            except PdfOpenError as e:
                QMessageBox.critical(self, "Cannot open PDF", f"{os.path.basename(path)}\n\n{e}")
                return
        n = len(r)
        r.close()
        if n == 0:
            QMessageBox.warning(self, "Empty PDF", "This document has no pages.")
            return

        workdir = tempfile.mkdtemp(prefix="pdfstudio_")
        first = os.path.join(workdir, "v0.pdf")
        try:
            decrypted = make_working_copy(path, first, password)
            self._show(first, 0, os.path.basename(path))
        except Exception as e:
            shutil.rmtree(workdir, ignore_errors=True)
            QMessageBox.critical(self, "Cannot open PDF", f"{os.path.basename(path)}\n\n{e}")
            return
        self.stop_tool()
        self.workdir, self.path = workdir, path
        self.hist, self.hi, self.saved_hi, self._n = [first], 0, 0, 0
        self._decrypted = decrypted
        self.viewer.fit_width()
        self._set_doc_enabled(True)
        self._sync_document_tab(path)
        self._store_active_document()
        self._refresh_title()

    def _show(self, file: str, page: int = 0, name: str | None = None):
        """Load a PDF file into viewer + sidebar. Raises (leaving the current view untouched) on failure."""
        r = PdfRenderer(file)
        if len(r) == 0:
            r.close()
            raise PdfOpenError("The document has no pages.")
        old = self.renderer
        self.sidebar.clear()
        self.viewer.clear()
        if old:
            old.close()
        self.renderer = r
        n = len(r)
        self.spin.blockSignals(True)
        self.spin.setMaximum(n)
        self.spin.setValue(1)
        self.spin.blockSignals(False)
        self.total_lbl.setText(f" / {n} ")
        self.viewer.load(r)
        self.sidebar.load(r)
        self._last_hit = None
        name = name or (os.path.basename(self.path) if self.path else "")
        self.info_lbl.setText(f"{name} — {n} pages — {_fmt_size(os.path.getsize(file))}")
        page = min(page, n - 1)
        if page > 0:
            QTimer.singleShot(30, lambda: self.viewer.go_to(page))

    # ================= edit pipeline (undo/redo) =================
    def _next_path(self):
        self._n += 1
        return os.path.join(self.workdir, f"v{self._n}.pdf")

    @staticmethod
    def _discard(path):
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

    def _apply(self, fn, *args, label=""):
        if not self.renderer:
            return False
        new = self._next_path()
        try:
            fn(self.hist[self.hi], new, *args)
        except Exception as e:
            self._discard(new)
            if self.renderer:
                self.sidebar.load(self.renderer)  # resync thumbnails (e.g. after a failed drag reorder)
            QMessageBox.critical(self, "Operation failed", str(e))
            return False
        return self._commit(new, label)

    def _commit(self, new, label=""):
        """Register `new` (already written in the workdir) as the next history version and show it."""
        try:
            self._show(new, self._cur_page)
        except Exception as e:
            self._discard(new)
            if self.renderer:
                self.sidebar.load(self.renderer)
            QMessageBox.critical(self, "Operation failed", str(e))
            return False
        for f in self.hist[self.hi + 1:]:
            self._discard(f)
        del self.hist[self.hi + 1:]
        if self.saved_hi > self.hi:
            self.saved_hi = -1
        self.hist.append(new)
        self.hi += 1
        self._refresh_title()
        if label:
            notify("success", label, parent=self, action=("Undo", self.undo))
        return True

    def _goto_hist(self, k):
        try:
            self._show(self.hist[k], self._cur_page)
        except Exception as e:
            QMessageBox.critical(self, "Undo/Redo failed", str(e))
            return
        self.hi = k
        self._refresh_title()

    def undo(self):
        if self.renderer and self.hi > 0:
            self._goto_hist(self.hi - 1)

    def redo(self):
        if self.renderer and self.hi < len(self.hist) - 1:
            self._goto_hist(self.hi + 1)

    # ================= save =================
    def save(self):
        if not self.renderer or not self.path:
            return False
        msg = f"Overwrite the original file?\n\n{self.path}"
        if self._decrypted:
            msg += "\n\nThe saved file will NOT be password-protected."
        if QMessageBox.question(self, "Save", msg) != QMessageBox.StandardButton.Yes:
            return False
        return self._write_to(self.path)

    def save_as(self):
        if not self.renderer:
            return False
        dst, _ = QFileDialog.getSaveFileName(self, "Save As", self.path or "", "PDF files (*.pdf)")
        if not dst:
            return False
        if not dst.lower().endswith(".pdf"):
            dst += ".pdf"
        return self._write_to(dst)

    def _write_to(self, dst):
        old_path = self.path
        open_index = self._find_tab(dst) if dst else -1
        if open_index >= 0 and old_path and _norm(dst) != _norm(old_path):
            QMessageBox.warning(self, "Save As", "That PDF is already open in another tab. Choose a different file.")
            return False
        try:
            save_copy(self.hist[self.hi], dst)
        except Exception as e:
            QMessageBox.critical(self, "Save failed", str(e))
            return False
        self.path = dst
        self.saved_hi = self.hi
        self._decrypted = False
        if old_path:
            self._documents.pop(_norm(old_path), None)
            old_index = self._find_tab(old_path)
            target_index = self._find_tab(dst)
            if old_index >= 0 and target_index < 0:
                self.doc_tabs.setTabData(old_index, dst)
                self.doc_tabs.setTabToolTip(old_index, dst)
                self.doc_tabs.setTabText(old_index, os.path.basename(dst))
                self._tab_switching = True
                self.doc_tabs.setCurrentIndex(old_index)
                self._tab_switching = False
            else:
                self._sync_document_tab(dst)
        else:
            self._sync_document_tab(dst)
        self._store_active_document()
        self._refresh_title()
        notify("success", f"Saved: {dst}", parent=self)
        return True

    def _confirm_discard(self):
        if not self._dirty():
            return True
        m = QMessageBox(self)
        m.setWindowTitle("Unsaved changes")
        m.setText("The document has unsaved changes.")
        B = QMessageBox.StandardButton
        m.setStandardButtons(B.Save | B.Discard | B.Cancel)
        m.button(B.Save).setText("Save As…")
        r = m.exec()
        if r == B.Save:
            return self.save_as()
        return r == B.Discard

    # ================= page operations =================
    def _targets(self):
        return self.sidebar.selected_pages() or [self._cur_page]

    def _ask_groups(self, title, prompt, default):
        text, ok = QInputDialog.getText(self, title, prompt, text=default)
        if not ok:
            return None
        try:
            return pm.parse_ranges(text, len(self.renderer))
        except ValueError as e:
            QMessageBox.warning(self, title, str(e))
            return None

    def rotate(self, angle):
        self._apply(pm.rotate_pages, self._targets(), angle, label="Pages rotated")

    def delete_pages(self):
        t = self._targets()
        if len(set(t)) >= len(self.renderer):
            QMessageBox.warning(self, "Delete", "Cannot delete all pages.")
            return
        self._apply(pm.delete_pages, t, label=f"Deleted {len(t)} page(s)")

    def duplicate_pages(self):
        t = self._targets()
        self._apply(pm.duplicate_pages, t, label=f"Duplicated {len(t)} page(s)")

    def _on_reorder(self, order):
        self._apply(pm.reorder_pages, order, label="Pages reordered")

    def extract(self):
        t = self._targets()
        start = os.path.join(os.path.dirname(self.path or ""), "extracted.pdf")
        dst, _ = QFileDialog.getSaveFileName(self, "Extract pages to…", start, "PDF files (*.pdf)")
        if not dst:
            return
        if not dst.lower().endswith(".pdf"):
            dst += ".pdf"
        try:
            pm.extract_pages(self.hist[self.hi], dst, t)
        except Exception as e:
            QMessageBox.critical(self, "Extract failed", str(e))
            return
        self.statusBar().showMessage(f"Extracted {len(t)} page(s): {dst}", 6000)

    def insert(self):
        other, _ = QFileDialog.getOpenFileName(self, "Insert pages from…", "", "PDF files (*.pdf)")
        if not other:
            return
        try:
            total = pm.page_count(other)
        except Exception as e:
            QMessageBox.critical(self, "Insert failed", str(e))
            return
        text, ok = QInputDialog.getText(self, "Insert pages", f"Pages of that file (1-{total}; blank = all):")
        if not ok:
            return
        try:
            idx = [i for g in pm.parse_ranges(text, total) for i in g]
        except ValueError as e:
            QMessageBox.warning(self, "Insert", str(e))
            return
        n = len(self.renderer)
        at, ok = QInputDialog.getInt(self, "Insert pages", "Insert after page (0 = at start):",
                                     max(self._targets()) + 1, 0, n)
        if not ok:
            return
        self._apply(pm.insert_pdf, other, idx, at, label=f"Inserted {len(set(idx))} page(s)")

    def crop(self):
        try:
            dlg = CropDialog(self.renderer, self._cur_page, len(self.renderer), self)
        except Exception as e:
            QMessageBox.critical(self, "Crop failed", str(e))
            return
        if dlg.exec():
            self._apply(pm.crop_pages, dlg.indices, dlg.frac, label=f"Cropped {len(dlg.indices)} page(s)")

    def merge(self):
        dlg = MergeDialog(self)
        if not dlg.exec():
            return
        paths = dlg.paths()
        start = os.path.join(os.path.dirname(paths[0]), "merged.pdf")
        dst, _ = QFileDialog.getSaveFileName(self, "Save merged PDF", start, "PDF files (*.pdf)")
        if not dst:
            return
        if not dst.lower().endswith(".pdf"):
            dst += ".pdf"
        if _norm(dst) in {_norm(p) for p in paths}:
            QMessageBox.warning(self, "Merge", "Choose an output file different from the inputs.")
            return
        try:
            dst = pm.merge_pdfs(paths, dst, [entry["range"] for entry in dlg.entries()],
                                [entry["password"] for entry in dlg.entries()], dlg.bookmarks.isChecked())
        except Exception as e:
            QMessageBox.critical(self, "Merge failed", str(e))
            return
        self._offer_open(dst, f"Merged {len(paths)} files.")

    def split(self):
        n = len(self.renderer)
        groups = self._ask_groups(
            "Split PDF",
            f"Each comma-separated range becomes its own file (pages 1-{n}).\nExample: 1-3,4-6,7",
            f"1-{n}")
        if not groups:
            return
        outdir = QFileDialog.getExistingDirectory(self, "Output folder", os.path.dirname(self.path or ""))
        if not outdir:
            return
        base = os.path.splitext(os.path.basename(self.path))[0]
        try:
            files = pm.split_pdf(self.hist[self.hi], outdir, groups, base)
        except Exception as e:
            QMessageBox.critical(self, "Split failed", str(e))
            return
        self.statusBar().showMessage(f"Created {len(files)} file(s) in {outdir}", 6000)

    def _offer_open(self, dst, msg):
        if QMessageBox.question(self, "Done", f"{msg}\nOpen the result?") == QMessageBox.StandardButton.Yes:
            self.open_path(dst)

    # ================= overlays / annotations =================
    def start_tool(self, kind):
        if not self.renderer:
            return
        props = {}
        if kind == "text":
            text, ok = QInputDialog.getMultiLineText(self, "Add Text", "Text:")
            if not ok or not text.strip():
                return
            size, ok = QInputDialog.getInt(self, "Add Text", "Font size (pt):", 14, 4, 200)
            if not ok:
                return
            props = {"text": text, "size": size}
        elif kind == "image":
            f, _ = QFileDialog.getOpenFileName(self, "Choose image", "", IMG_FILTER)
            if not f:
                return
            props = {"path": f}
        elif kind == "stamp":
            t, ok = QInputDialog.getItem(self, "Stamp", "Stamp text (editable):",
                                         ["APPROVED", "DRAFT", "CONFIDENTIAL", "REJECTED", "FINAL", "COPY"],
                                         0, True)
            if not ok or not t.strip():
                return
            props = {"text": t.strip()}
        self.tool, self.tool_props = kind, props
        self.viewer.set_tool(kind)
        self.panel.set_active_tool(kind)
        self.statusBar().showMessage("Drag (or click for notes) on the page. Esc stops the tool. "
                                     "Each placement is one Undo step.")

    def stop_tool(self):
        had = self.tool is not None
        self.tool, self.tool_props = None, {}
        self.viewer.set_tool(None)
        if hasattr(self, "panel"):
            self.panel.set_active_tool(None)
        if had:
            self.statusBar().showMessage("Tool stopped", 3000)

    def pick_color(self):
        c = QColorDialog.getColor(QColor.fromRgbF(*self.ann_color), self, "Choose color")
        if c.isValid():
            self.ann_color = (c.redF(), c.greenF(), c.blueF())
            self._ann_color_custom = True

    def _on_area(self, page, x0, y0, x1, y1):
        k = self.tool
        if not k or not self.renderer:
            return
        if k == "note":
            text, ok = QInputDialog.getMultiLineText(self, "Sticky Note", "Comment:")
            if ok and text.strip():
                self._cur_page = page
                self._apply(an.add_note, page, x0, y0, text.strip(), label="Note added")
            return
        if abs(x1 - x0) < 0.01 and abs(y1 - y0) < 0.01:
            if k in ("text", "stamp", "image"):  # plain click -> default box
                wf, hf = {"text": (0.4, 0.12), "stamp": (0.3, 0.08), "image": (0.3, 0.3)}[k]
                x1, y1 = min(1.0, x0 + wf), min(1.0, y0 + hf)
            else:
                self.statusBar().showMessage("Drag to draw", 3000)
                return
        item = {"kind": k, "page": page, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                "color": theme.HIGHLIGHT_RGB if k == "highlight" else self.ann_color, **self.tool_props}
        self._cur_page = page
        self._apply(ed.apply_items, [item], label=TOOL_LABELS.get(k, "Added"))

    def page_numbers(self):
        codes = {"Bottom center": "bc", "Bottom right": "br", "Bottom left": "bl",
                 "Top center": "tc", "Top right": "tr", "Top left": "tl"}
        pos, ok = QInputDialog.getItem(self, "Page numbers", "Position:", list(codes), 0, False)
        if not ok:
            return
        fmt, ok = QInputDialog.getItem(self, "Page numbers", "Format:",
                                       ["{n}", "Page {n}", "{n} / {total}", "Page {n} of {total}"], 0, False)
        if not ok:
            return
        start, ok = QInputDialog.getInt(self, "Page numbers", "First page number:", 1, 0, 100000)
        if not ok:
            return
        size, ok = QInputDialog.getInt(self, "Page numbers", "Font size (pt):", 10, 6, 48)
        if not ok:
            return
        self._apply(ed.add_page_numbers, codes[pos], fmt, start, size, label="Page numbers added")

    # ================= conversion / compression =================
    def export_images(self):
        default = ",".join(str(i + 1) for i in self._targets())
        groups = self._ask_groups("Export images",
                                  f"Pages (1-{len(self.renderer)}; blank = all):", default)
        if not groups:
            return
        idx = list(dict.fromkeys(i for g in groups for i in g))
        fmt, ok = QInputDialog.getItem(self, "Export images", "Format:", ["PNG", "JPEG"], 0, False)
        if not ok:
            return
        dpi, ok = QInputDialog.getItem(self, "Export images", "Resolution (DPI):", ["72", "150", "300"], 1, False)
        if not ok:
            return
        outdir = QFileDialog.getExistingDirectory(self, "Output folder", os.path.dirname(self.path or ""))
        if not outdir:
            return
        base = os.path.splitext(os.path.basename(self.path or "page"))[0]
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            files = export_pages(self.renderer, idx, outdir, fmt, int(dpi), base)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Export failed", str(e))
            return
        QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(f"Exported {len(files)} image(s) to {outdir}", 6000)

    def export_text(self):
        groups = self._ask_groups("Extract text", f"Pages (1-{len(self.renderer)}; blank = all):", "")
        if not groups:
            return
        idx = list(dict.fromkeys(i for g in groups for i in g))
        base = os.path.splitext(os.path.basename(self.path or "document"))[0]
        start = os.path.join(os.path.dirname(self.path or ""), base + ".txt")
        dst, _ = QFileDialog.getSaveFileName(self, "Save text", start, "Text files (*.txt)")
        if not dst:
            return
        if not dst.lower().endswith(".txt"):
            dst += ".txt"
        try:
            chars = extract_text(self.renderer, idx, dst)
        except Exception as e:
            QMessageBox.critical(self, "Extract failed", str(e))
            return
        if chars < 20:
            QMessageBox.information(self, "Extract text",
                                    "Almost no text was found. This looks like a scanned document; "
                                    "run Tools > OCR Document first.")
        self.statusBar().showMessage(f"Text saved: {dst}", 6000)

    def images_to_pdf_action(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose images (in page order)", "", IMG_FILTER)
        if not files:
            return
        dst, _ = QFileDialog.getSaveFileName(self, "Save PDF",
                                             os.path.join(os.path.dirname(files[0]), "images.pdf"),
                                             "PDF files (*.pdf)")
        if not dst:
            return
        if not dst.lower().endswith(".pdf"):
            dst += ".pdf"
        try:
            images_to_pdf(files, dst)
        except Exception as e:
            QMessageBox.critical(self, "Conversion failed", str(e))
            return
        self._offer_open(dst, f"Created a PDF from {len(files)} image(s).")

    def txt_to_pdf_action(self):
        f, _ = QFileDialog.getOpenFileName(self, "Choose text file", "", "Text files (*.txt)")
        if not f:
            return
        dst, _ = QFileDialog.getSaveFileName(self, "Save PDF", os.path.splitext(f)[0] + ".pdf",
                                             "PDF files (*.pdf)")
        if not dst:
            return
        if not dst.lower().endswith(".pdf"):
            dst += ".pdf"
        try:
            txt_to_pdf(f, dst)
        except Exception as e:
            QMessageBox.critical(self, "Conversion failed", str(e))
            return
        self._offer_open(dst, "Text converted to PDF.")

    def compress(self):
        levels = ["High quality (light compression)", "Medium (balanced)", "Low quality (smallest)"]
        choice, ok = QInputDialog.getItem(self, "Compress PDF", "Quality:", levels, 1, False)
        if not ok:
            return
        key = ["high", "medium", "low"][levels.index(choice)]
        src = self.hist[self.hi]
        tmp = os.path.join(self.workdir, "compressed.pdf")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            compress_pdf(src, tmp, key)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Compression failed", str(e))
            return
        QApplication.restoreOverrideCursor()

        a, b = os.path.getsize(src), os.path.getsize(tmp)
        if b >= a:
            self._discard(tmp)
            QMessageBox.information(self, "Compress PDF",
                                    f"No size reduction.\nOriginal: {_fmt_size(a)}\nCompressed: {_fmt_size(b)}\n"
                                    "Nothing was saved.")
            return
        pct = (1 - b / a) * 100
        if QMessageBox.question(self, "Compress PDF",
                                f"Original: {_fmt_size(a)}\nCompressed: {_fmt_size(b)} (−{pct:.0f}%)\n\n"
                                "Save the compressed copy as a new file?") != QMessageBox.StandardButton.Yes:
            self._discard(tmp)
            return
        base = os.path.splitext(os.path.basename(self.path or "document"))[0]
        dst, _ = QFileDialog.getSaveFileName(self, "Save compressed PDF",
                                             os.path.join(os.path.dirname(self.path or ""), base + "_compressed.pdf"),
                                             "PDF files (*.pdf)")
        if not dst:
            self._discard(tmp)
            return
        if not dst.lower().endswith(".pdf"):
            dst += ".pdf"
        if self.path and _norm(dst) == _norm(self.path):
            self._discard(tmp)
            QMessageBox.warning(self, "Compress PDF", "Choose a file different from the original.")
            return
        try:
            save_copy(tmp, dst)
        except Exception as e:
            QMessageBox.critical(self, "Save failed", str(e))
            return
        finally:
            self._discard(tmp)
        self.statusBar().showMessage(f"Compressed copy saved: {dst}", 6000)

    # ================= search / navigation =================
    def find_next(self):
        term = self.search_box.text().strip()
        if not term or not self.renderer:
            return
        if term == self._last_term and self._last_hit is not None:
            start = self._last_hit + 1
        else:
            start = self.spin.value() - 1
        hit = self.renderer.search(term, start % len(self.renderer))
        self._last_term = term
        self._last_hit = hit
        if hit is None:
            self.statusBar().showMessage("No matches found", 4000)
        else:
            self.viewer.go_to(hit)
            self.statusBar().showMessage(f"Found on page {hit + 1}", 4000)

    def _on_page_changed(self, i: int):
        self._cur_page = i
        n = len(self.renderer) if self.renderer else 0
        self.page_lbl.setText(f"Page {i + 1} / {n}")
        self.spin.blockSignals(True)
        self.spin.setValue(i + 1)
        self.spin.blockSignals(False)
        self.sidebar.set_current(i)

    def closeEvent(self, e):
        self._store_active_document()
        original_path = self.path
        for state in list(self._documents.values()):
            if state["hi"] == state["saved_hi"]:
                continue
            if not self.path or _norm(self.path) != _norm(state["path"]):
                if not self._activate_document(state["path"]):
                    e.ignore()
                    return
            if not self._confirm_discard():
                if original_path and self.path and _norm(self.path) != _norm(original_path):
                    self._activate_document(original_path)
                e.ignore()
                return
        self._store_active_document()
        self.sidebar.clear()
        self.viewer.clear()
        if self.renderer:
            self.renderer.close()
            self.renderer = None
        for state in self._documents.values():
            shutil.rmtree(state["workdir"], ignore_errors=True)
        self._documents.clear()
        self.workdir = None
        super().closeEvent(e)