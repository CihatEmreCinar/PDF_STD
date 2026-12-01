import math
import os

from PySide6.QtCore import QRect, QSettings, Qt
from PySide6.QtGui import QKeySequence, QPainter
from PySide6.QtPrintSupport import QPrinter, QPrintDialog
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import (QApplication, QDockWidget, QFileDialog, QInputDialog, QLineEdit, QMessageBox)

from app.command_palette import CommandPalette
from app.dialogs_ext import ReportDialog
from app.dialogs_more import PropertiesDialog
from app.icons import action_icon_name, icon
from app.studio_window import StudioWindow
from app.theme import current_theme, set_theme, theme_changed_signal
from app.viewer import VIEW_MODES
from core import compare, extras, objects, pdfium_lock, security, textedit
from core.textedit import frac_to_user, user_to_frac
from utils.qt_utils import pil_to_qimage

# PDFium is not thread-safe: the render thread and these modules share one lock.
pdfium_lock.guard_module(textedit)
pdfium_lock.guard_module(objects)

PRO_HINTS = {
    "select_text": "Drag over text to select it, then Ctrl+C to copy. Esc stops.",
    "pen": "Draw freehand on the page (real Ink annotation, current color). Esc stops.",
    "obj_move": "Press on an object (text, image, shape) and drag it to a new position. Esc stops.",
    "obj_delete": "Click an object to delete it. Esc stops.",
    "obj_scale": "Click an object, then enter a scale percentage. Esc stops.",
    "obj_image": "Click an image to replace it with another file. Esc stops.",
    "redact": "Drag over the area to redact permanently. Esc stops.",
    "link": "Drag over the area that should become a link. Esc stops.",
    "field_text": "Drag to place a text field. Esc stops.",
    "field_check": "Drag to place a checkbox. Esc stops.",
    "sign_vis": "Drag the area for a visible digital signature. Esc stops.",
}

SHORTCUTS = """Ctrl+O  Open               Ctrl+S  Save             Ctrl+Shift+S  Save As
Ctrl+P  Print              Ctrl+Z / Ctrl+Y  Undo / Redo
Ctrl+F  Search             F3 / Shift+F3  Next / previous match
Ctrl+C  Copy selected text (Select Text tool)
Ctrl+ +/-  Zoom            Ctrl+0  Fit page      Ctrl+1  Fit width
Ctrl+Wheel  Zoom           PgUp/PgDn  Previous / next page    Home/End  First / last page
F4  Toggle page sidebar    F9  Toggle tool library    F11  Full screen
Ctrl+E  Edit Text tool     Esc  Stop the active tool"""


def _norm(p):
    return os.path.normcase(os.path.abspath(p))


class ProWindow(StudioWindow):
    def __init__(self):
        super().__init__()
        self._settings = QSettings("PDFStudio", "PDFStudio")
        self._matches, self._mi, self._mterm = [], -1, ""
        self._sel_text = ""
        self.setAcceptDrops(True)
        self._build_pro_tools()
        self._build_menus()
        self._build_command_palette()
        self.search_box.textChanged.connect(self._on_search_text)
        self.viewer.pathDrawn.connect(self._on_path)
        geo = self._settings.value("geometry")
        if geo:
            self.restoreGeometry(geo)
        state = self._settings.value("window_state")
        if state:
            self.restoreState(state)

    # ================= tool library / menus =================
    def _build_pro_tools(self):
        P = self.panel
        s = P.section("Selection Tools", expanded=True, index=0)
        s.add("Select Text (copy)", lambda: self.start_tool("select_text"), "Drag over text, then Ctrl+C.")
        s.add("Pen (freehand)", lambda: self.start_tool("pen"), "Real Ink annotation in the current color.")
        s = P.section("Objects", expanded=True, index=2)
        s.add("Move Object", lambda: self.start_tool("obj_move"), "Drag any text, image or shape to move it.")
        s.add("Delete Object", lambda: self.start_tool("obj_delete"), "Click an object to delete it.")
        s.add("Scale Object…", lambda: self.start_tool("obj_scale"), "Click an object, enter a percentage.")
        s.add("Replace Image…", lambda: self.start_tool("obj_image"), "Click an image, choose a new one.")
        s.add("Redact Area…", lambda: self.start_tool("redact"),
              "Permanent: removes the text under the area and draws a black box.")
        s.add("Apply Crop Permanently", self.apply_crop_permanently,
              "Removes content that lies outside each page's crop box.")
        s.add("Flatten Annotations and Forms", self.flatten_doc, "Makes annotations and form fields part of the page.")
        s = P.section("Pages & Document", expanded=False, index=4)
        s.add("Add Blank Page", self.add_blank, "Inserts a blank page after the current page.")
        s.add("Reverse Page Order", self.reverse_order)
        s.add("Document Properties…", self.properties, "Title, author, subject, keywords.")
        s.add("Add Bookmark…", self.add_bookmark, "Bookmark for the current page.")
        s.add("Remove All Bookmarks", self.remove_bookmarks)
        s.add("Add Link…", lambda: self.start_tool("link"), "Web address or page link over a dragged area.")
        s = P.section("Forms & Signing", expanded=False)
        s.add("Add Text Field", lambda: self.start_tool("field_text"), "Creates a fillable text field.")
        s.add("Add Checkbox", lambda: self.start_tool("field_check"), "Creates a checkbox.")
        s.add("Sign (visible)…", lambda: self.start_tool("sign_vis"), "Digital signature with a visible stamp.")
        P.set_doc_enabled(self.renderer is not None)

    def _build_menus(self):
        mb = self.menuBar()
        new = []

        def act(text, slot, shortcut=None):
            a = self._act(text, slot, shortcut)
            new.append(a)
            return a

        f = mb.addMenu("&File")
        self._set_menu_icon(f, "folder")
        f.addAction(self.a_open)
        self._recent_menu = f.addMenu("Open &Recent")
        self._recent_menu.aboutToShow.connect(self._fill_recent)
        f.addSeparator()
        f.addAction(self.a_save)
        f.addAction(self.a_saveas)
        f.addAction(act("&Print…", self.print_document, QKeySequence.StandardKey.Print))
        f.addAction(act("Document &Properties…", self.properties))
        f.addSeparator()
        quit_act = self._act("E&xit", self.close, QKeySequence("Ctrl+Q"))
        f.addAction(quit_act)

        e = mb.addMenu("&Edit")
        self._set_menu_icon(e, "edit")
        e.addAction(self.a_undo)
        e.addAction(self.a_redo)
        e.addSeparator()
        e.addAction(act("&Copy Text", self.copy_text, QKeySequence.StandardKey.Copy))
        e.addSeparator()
        e.addAction(self.a_find)
        e.addAction(act("Find &Next", self.find_next, QKeySequence("F3")))
        e.addAction(act("Find &Previous", self.find_prev, QKeySequence("Shift+F3")))

        v = mb.addMenu("&View")
        self._set_menu_icon(v, "eye")
        for a in (self.a_zin, self.a_zout, self.a_fitpage, self.a_fitw):
            v.addAction(a)
        v.addSeparator()
        v.addAction(self._act("Toggle &Page Sidebar", self.toggle_sidebar, QKeySequence("F4")))
        v.addAction(self._act("Toggle &Tool Library", self.toggle_tools, QKeySequence("F9")))
        v.addAction(self._act("&Full Screen", self.toggle_fullscreen, QKeySequence("F11")))
        v.addSeparator()
        layouts = v.addMenu("Page layout")
        self._set_menu_icon(layouts, "layout")
        layout_group = QActionGroup(self)
        layout_group.setExclusive(True)
        self._view_mode_actions = []
        for mode in VIEW_MODES:
            action = self._act(mode, lambda _checked=False, value=mode: self.viewer.set_view_mode(value))
            action.setCheckable(True)
            action.setChecked(self.viewer.view_mode() == mode)
            layout_group.addAction(action)
            layouts.addAction(action)
            self._view_mode_actions.append((action, mode))
        self.viewer.viewModeChanged.connect(self._sync_view_mode_actions)

        theme_menu = v.addMenu("Theme")
        self._set_menu_icon(theme_menu, "palette")
        theme_group = QActionGroup(self)
        theme_group.setExclusive(True)
        self._theme_actions = []
        for theme_name, label in (
            ("studio-neon-dark", "Anthracite"),
            ("studio-light", "Studio Light"),
            ("high-contrast", "High Contrast"),
        ):
            action = self._act(label, lambda _checked=False, name=theme_name: set_theme(name, QApplication.instance()))
            action.setCheckable(True)
            action.setChecked(current_theme() == theme_name)
            theme_group.addAction(action)
            theme_menu.addAction(action)
            self._theme_actions.append((action, theme_name))
        theme_changed_signal().connect(self._sync_theme_actions)

        t = mb.addMenu("&Tools")
        self._set_menu_icon(t, "grid")
        t.addAction(act("&Edit Text", lambda: self.start_tool("edit_text"), QKeySequence("Ctrl+E")))
        t.addAction(act("&Type Text (match font)", lambda: self.start_tool("type_text")))
        t.addAction(act("&Select Text", lambda: self.start_tool("select_text")))
        t.addAction(act("Find and &Replace…", self.find_replace))
        t.addAction(act("&OCR Document…", self.ocr_document))
        t.addAction(act("&Compress PDF…", self.compress))
        t.addAction(act("Compare &Documents…", self.compare_documents))
        hub_action = self._act("&Converter Hub…", self.open_converter_hub, QKeySequence("Ctrl+Shift+M"))
        t.addAction(hub_action)

        h = mb.addMenu("&Help")
        self._set_menu_icon(h, "help")
        h.addAction(self._act("&Keyboard Shortcuts", lambda: ReportDialog("Keyboard shortcuts", SHORTCUTS, self).exec()))
        h.addAction(self._act("Tool Library &Status…", self.show_tool_status))
        h.addAction(self._act("&About", lambda: QMessageBox.about(
            self, "About PDF Studio", "PDF Studio\nLocal, offline PDF viewer and editor.")))

        for a in new:
            a.setEnabled(False)
        self._doc_widgets.extend(new)

    @staticmethod
    def _set_menu_icon(menu, name):
        action = menu.menuAction()
        action.setIcon(icon(name, 16))
        action.setProperty("fluentIconName", name)
        action.setProperty("fluentIconSize", 16)
        action.setProperty("fluentIconColor", "text-secondary")

    def _sync_theme_actions(self, name):
        for action, theme_name in getattr(self, "_theme_actions", ()):
            action.setChecked(name == theme_name)

    def _sync_view_mode_actions(self, mode):
        for action, mode_name in getattr(self, "_view_mode_actions", ()):
            action.setChecked(mode == mode_name)

    def _build_command_palette(self):
        entries = []
        seen = set()
        counter = 0

        def append_action(action):
            nonlocal counter
            if id(action) in seen or action.isSeparator() or action.menu():
                return
            title = action.text().replace("&", "").strip()
            if not title:
                return
            seen.add(id(action))
            counter += 1
            icon_name, _approx = action_icon_name(title)
            entries.append({
                "id": f"menu-{counter}",
                "title": title,
                "subtitle": "Menu command",
                "shortcut": action.shortcut().toString(),
                "icon": icon_name,
                "keywords": title,
                "action": lambda target=action: target.trigger(),
            })

        def visit_menu(menu):
            for action in menu.actions():
                append_action(action)
                if action.menu():
                    visit_menu(action.menu())

        for menu_action in self.menuBar().actions():
            if menu_action.menu():
                visit_menu(menu_action.menu())
        for section in self.panel._sections:
            for button in section.buttons:
                counter += 1
                title = button.text().strip()
                icon_name, _approx = action_icon_name(title)
                entries.append({
                    "id": f"tool-{counter}",
                    "title": title,
                    "subtitle": section.head.text(),
                    "shortcut": "",
                    "icon": icon_name,
                    "keywords": f"{title} {section.head.text()} {button.toolTip()}",
                    "action": lambda target=button: target.click(),
                })
        self._command_palette = CommandPalette(self, entries)

    # ================= window plumbing =================
    def toggle_sidebar(self):
        self.sidebar.setVisible(not self.sidebar.isVisible())

    def toggle_tools(self):
        d = self.findChild(QDockWidget)
        if d:
            d.setVisible(not d.isVisible())

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.sidebar.setVisible(getattr(self, "_fullscreen_sidebar_visible", True))
            dock = self.findChild(QDockWidget)
            if dock is not None:
                dock.setVisible(getattr(self, "_fullscreen_tools_visible", True))
            self.viewer.set_hud_visible(True)
        else:
            self._fullscreen_sidebar_visible = self.sidebar.isVisible()
            dock = self.findChild(QDockWidget)
            self._fullscreen_tools_visible = dock.isVisible() if dock is not None else False
            self.sidebar.hide()
            if dock is not None:
                dock.hide()
            self.viewer.set_hud_visible(False)
            self.showFullScreen()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and any(u.toLocalFile().lower().endswith(".pdf") for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            if p.lower().endswith(".pdf"):
                self.open_path(p)
                break

    def closeEvent(self, e):
        super().closeEvent(e)
        if e.isAccepted():
            self._settings.setValue("geometry", self.saveGeometry())
            self._settings.setValue("window_state", self.saveState())

    # ---- recent files ----
    def _recent(self):
        v = self._settings.value("recent", [])
        if isinstance(v, str):
            v = [v]
        return [p for p in (v or []) if os.path.exists(p)]

    def _add_recent(self, path):
        lst = [path] + [p for p in self._recent() if _norm(p) != _norm(path)]
        self._settings.setValue("recent", lst[:10])

    def _fill_recent(self):
        self._recent_menu.clear()
        items = self._recent()
        if not items:
            self._recent_menu.addAction("(empty)").setEnabled(False)
        for p in items:
            a = self._recent_menu.addAction(os.path.basename(p))
            a.setToolTip(p)
            a.triggered.connect(lambda _=False, p=p: self.open_path(p))

    def open_path(self, path):
        super().open_path(path)
        if self.path and self.renderer and _norm(self.path) == _norm(path):
            self._add_recent(path)

    def _show(self, file, page=0, name=None):
        super()._show(file, page, name)
        self._clear_search()
        self._sel_text = ""
        self.viewer.set_selection({})

    def stop_tool(self):
        super().stop_tool()
        self.viewer.set_selection({})

    # ================= search with highlights =================
    def _clear_search(self):
        self._matches, self._mi, self._mterm = [], -1, ""
        self.viewer.set_search({})

    def _on_search_text(self, text):
        if not text.strip():
            self._clear_search()

    def find_next(self):
        self._find(1)

    def find_prev(self):
        self._find(-1)

    def _rect_frac(self, g, r):
        l, b, rr, t = r
        u0, v0 = user_to_frac(g, l, t)
        u1, v1 = user_to_frac(g, rr, b)
        return min(u0, u1), min(v0, v1), max(u0, u1), max(v0, v1)

    def _find(self, step):
        term = self.search_box.text().strip()
        if not term or not self.renderer:
            return
        if term != self._mterm or not self._matches:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                self._matches = self.renderer.find_all(term, False)
            finally:
                QApplication.restoreOverrideCursor()
            self._mterm = term
            if not self._matches:
                self.viewer.set_search({})
                self.statusBar().showMessage("No matches found", 4000)
                return
            if step > 0:
                first = next((k for k, (p, _) in enumerate(self._matches) if p >= self._cur_page), 0)
                self._mi = first - 1
            else:
                self._mi = len(self._matches)
        self._mi = (self._mi + step) % len(self._matches)
        marks = {}
        for k, (p, rects) in enumerate(self._matches):
            g = self.renderer.geom(p)
            marks.setdefault(p, []).extend(self._rect_frac(g, r) + (k == self._mi,) for r in rects)
        self.viewer.set_search(marks)
        page, rects = self._matches[self._mi]
        if rects:
            self.viewer.go_to_point(page, self._rect_frac(self.renderer.geom(page), rects[0])[1])
        else:
            self.viewer.go_to(page)
        self.statusBar().showMessage(f"Match {self._mi + 1} of {len(self._matches)}  (page {page + 1})", 5000)

    # ================= copy text =================
    def copy_text(self):
        if self._sel_text:
            QApplication.clipboard().setText(self._sel_text)
            self.statusBar().showMessage(f"Copied {len(self._sel_text)} characters", 3000)

    # ================= print =================
    def print_document(self):
        if not self.renderer:
            return
        n = len(self.renderer)
        pr = QPrinter(QPrinter.PrinterMode.HighResolution)
        pr.setFromTo(1, n)
        dlg = QPrintDialog(pr, self)
        dlg.setOption(QPrintDialog.PrintDialogOption.PrintPageRange, True)
        if not dlg.exec():
            return
        first, last = (pr.fromPage(), pr.toPage()) if pr.printRange() == QPrinter.PrintRange.PageRange else (1, n)
        first, last = max(1, first), min(n, last or n)
        painter = QPainter(pr)
        if not painter.isActive():
            QMessageBox.critical(self, "Print", "Could not start printing.")
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            dpi = min(pr.resolution(), 300)
            for k, i in enumerate(range(first - 1, last)):
                if k:
                    pr.newPage()
                img = pil_to_qimage(self.renderer.render(i, dpi / 72))
                rect = painter.viewport()
                s = min(rect.width() / img.width(), rect.height() / img.height())
                w, h = int(img.width() * s), int(img.height() * s)
                painter.drawImage(QRect(rect.x() + (rect.width() - w) // 2, rect.y(), w, h), img)
        finally:
            painter.end()
            QApplication.restoreOverrideCursor()
        self.statusBar().showMessage("Sent to printer", 4000)

    # ================= tool routing =================
    def start_tool(self, kind):
        if kind not in PRO_HINTS:
            return super().start_tool(kind)
        if not self.renderer:
            return
        self.tool, self.tool_props = kind, {}
        self.viewer.set_tool(kind)
        self.panel.set_active_tool(kind)
        self.statusBar().showMessage(PRO_HINTS[kind])

    def _on_area(self, page, x0, y0, x1, y1):
        k = self.tool
        if k not in PRO_HINTS or not self.renderer:
            return super()._on_area(page, x0, y0, x1, y1)
        self._cur_page = page
        try:
            g = self.renderer.geom(page)
            src = self.hist[self.hi]
            p0, p1 = frac_to_user(g, x0, y0), frac_to_user(g, x1, y1)
            if k == "select_text":
                self._select_text(page, g, p0, p1)
            elif k in ("obj_move", "obj_delete", "obj_scale", "obj_image"):
                self._object_tool(k, page, src, p0, p1)
            elif k == "redact":
                self._redact(page, p0, p1)
            elif k == "link":
                self._link(page, x0, y0, x1, y1)
            elif k in ("field_text", "field_check"):
                self._field(k, page, x0, y0, x1, y1)
            elif k == "sign_vis":
                self._sign_visible(page, p0, p1)
        except Exception as e:
            QMessageBox.critical(self, "Tool", str(e))

    def _on_path(self, page, pts):
        if self.tool != "pen" or not self.renderer:
            return
        self._cur_page = page
        self._apply(extras.add_ink, page, pts, self.ann_color, 2.0, label="Pen stroke added")

    # ---- individual tools ----
    def _select_text(self, page, g, p0, p1):
        text, rects = self.renderer.selection(page, p0[0], p0[1], p1[0], p1[1])
        if not text:
            self._sel_text = ""
            self.viewer.set_selection({})
            self.statusBar().showMessage("Start and end of the drag must be on text (scanned page? run OCR).", 5000)
            return
        self._sel_text = text
        self.viewer.set_selection({page: [self._rect_frac(g, r) for r in rects]})
        self.statusBar().showMessage(f"{len(text)} characters selected - Ctrl+C to copy", 6000)

    def _object_tool(self, k, page, src, p0, p1):
        o = objects.find_object(src, page, p0[0], p0[1])
        if not o:
            self.statusBar().showMessage("No object under the pointer", 4000)
            return
        kind = o["type"].capitalize()
        if k == "obj_move":
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            if math.hypot(dx, dy) < 1:
                self.statusBar().showMessage("Press on the object and drag it to a new position", 4000)
                return
            self._apply(objects.move_object, page, o["index"], dx, dy, label=f"{kind} moved")
        elif k == "obj_delete":
            self._apply(objects.delete_object, page, o["index"], label=f"{kind} deleted")
        elif k == "obj_scale":
            pct, ok = QInputDialog.getInt(self, "Scale object", f"Scale {kind.lower()} to (%):", 100, 5, 500)
            if ok and pct != 100:
                self._apply(objects.scale_object, page, o["index"], pct / 100, label=f"{kind} scaled")
        else:
            if o["type"] != "image":
                self.statusBar().showMessage("That object is not an image", 4000)
                return
            f, _ = QFileDialog.getOpenFileName(self, "New image", "",
                                               "Images (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)")
            if f:
                self._apply(objects.replace_image, page, o["index"], f, label="Image replaced")

    def _redact(self, page, p0, p1):
        rect = (min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1]))
        if rect[2] - rect[0] < 4 or rect[3] - rect[1] < 4:
            self.statusBar().showMessage("Drag over the area to redact", 4000)
            return
        B = QMessageBox.StandardButton
        r = QMessageBox.question(self, "Redact",
                                 "Text objects touching the area are removed permanently and a black box is "
                                 "drawn.\n\nAlso remove images that overlap the area (recommended)?",
                                 B.Yes | B.No | B.Cancel)
        if r == B.Cancel:
            return
        self._apply(objects.redact_area, page, rect, r == B.Yes, label="Area redacted")

    def _link(self, page, x0, y0, x1, y1):
        if abs(x1 - x0) < 0.01 or abs(y1 - y0) < 0.01:
            self.statusBar().showMessage("Drag over the area for the link", 4000)
            return
        kind, ok = QInputDialog.getItem(self, "Add Link", "Link to:",
                                        ["Web address (URL)", "Page in this document"], 0, False)
        if not ok:
            return
        url = target = None
        if kind.startswith("Web"):
            url, ok = QInputDialog.getText(self, "Add Link", "URL:", text="https://")
            if not ok or not url.strip():
                return
        else:
            n, ok = QInputDialog.getInt(self, "Add Link", "Page number:", 1, 1, len(self.renderer))
            if not ok:
                return
            target = n - 1
        frac = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        self._apply(extras.add_link, page, frac, url, target, label="Link added")

    def _field(self, k, page, x0, y0, x1, y1):
        if abs(x1 - x0) < 0.01 or abs(y1 - y0) < 0.01:
            self.statusBar().showMessage("Drag to size the field", 4000)
            return
        name, ok = QInputDialog.getText(self, "Form field", "Field name:",
                                        text="Text" if k == "field_text" else "Check")
        if not ok or not name.strip():
            return
        frac = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        self._apply(extras.add_form_field, page, frac, "text" if k == "field_text" else "check", name.strip(),
                    label="Form field added")

    def _sign_visible(self, page, p0, p1):
        if not security.pyhanko_available():
            QMessageBox.warning(self, "Sign", "pyHanko is not installed.\n\n    pip install pyHanko")
            return
        box = (min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1]))
        if box[2] - box[0] < 20 or box[3] - box[1] < 10:
            self.statusBar().showMessage("Drag a larger area for the signature", 4000)
            return
        pfx, _ = QFileDialog.getOpenFileName(self, "Certificate (.pfx / .p12)", "", "Certificates (*.pfx *.p12)")
        if not pfx:
            return
        pw, ok = QInputDialog.getText(self, "Sign", "Certificate password:", QLineEdit.EchoMode.Password)
        if not ok:
            return
        reason, ok = QInputDialog.getText(self, "Sign", "Reason (optional):")
        if not ok:
            return
        dst = self._pick_save("Save signed PDF", os.path.join(self._dir(), self._base() + "_signed.pdf"),
                              "PDF files (*.pdf)", ".pdf")
        if not dst:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            security.sign_pdf(self.hist[self.hi], dst, pfx, pw, reason, box=box, page=page)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Sign failed", str(e))
            return
        QApplication.restoreOverrideCursor()
        self._offer_open(dst, "Document signed. Any later edit invalidates the signature.")

    # ================= document-level actions =================
    def apply_crop_permanently(self):
        self._apply(objects.purge_outside_crop, label="Hidden content outside the crop removed")

    def flatten_doc(self):
        self._apply(objects.flatten, label="Annotations and forms flattened")

    def add_blank(self):
        self._apply(extras.add_blank_page, self._cur_page, label="Blank page added")

    def reverse_order(self):
        self._apply(extras.reverse_pages, label="Page order reversed")

    def properties(self):
        if not self.renderer:
            return
        dlg = PropertiesDialog(extras.get_info(self.hist[self.hi]), self)
        if dlg.exec():
            self._apply(extras.set_metadata, dlg.values(), label="Properties updated")

    def add_bookmark(self):
        title, ok = QInputDialog.getText(self, "Add Bookmark", f"Title for page {self._cur_page + 1}:")
        if ok and title.strip():
            self._apply(extras.add_bookmark, title.strip(), self._cur_page, label="Bookmark added")

    def remove_bookmarks(self):
        self._apply(extras.clear_bookmarks, label="Bookmarks removed")

    def compare_documents(self):
        other, _ = QFileDialog.getOpenFileName(self, "Compare with…", self._dir(), "PDF files (*.pdf)")
        if not other:
            return
        src = self.hist[self.hi]
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            text = compare.compare_pdfs(src, other)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Compare failed", str(e))
            return
        QApplication.restoreOverrideCursor()
        ReportDialog("Document comparison", text, self).exec()
        if QMessageBox.question(self, "Compare", "Export visual difference images (red = changed)?") \
                != QMessageBox.StandardButton.Yes:
            return
        outdir = QFileDialog.getExistingDirectory(self, "Output folder", self._dir())
        if not outdir:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            files = compare.diff_images(src, other, outdir)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Export failed", str(e))
            return
        QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(f"{len(files)} difference image(s) saved to {outdir}", 6000)