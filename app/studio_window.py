from PySide6.QtWidgets import QInputDialog, QMessageBox

from app import theme
from app.dialogs_ext import TextStyleDialog
from app.main_window import MainWindow
from core import annotations as an
from core import fonts
from core import pdf_editor as ed
from core import textedit

HINTS = {
    "edit_text": "Drag over the text to edit (or click a line). Esc stops.",
    "delete_text": "Drag over the text to delete. Esc stops.",
    "type_text": "Click where the text should start. Near existing text, its font and size are copied. Esc stops.",
    "t_highlight": "Drag from the start to the end of the text to highlight. Esc stops.",
    "t_underline": "Drag from the start to the end of the text to underline. Esc stops.",
    "t_strike": "Drag from the start to the end of the text to strike through. Esc stops.",
}
NO_TEXT = "No editable text there (scanned page? run OCR first; text inside embedded forms is not supported)."


class StudioWindow(MainWindow):
    def __init__(self):
        super().__init__()
        P = self.panel
        s = P.section("Text Editing", expanded=True, index=0)
        s.add("Edit Text…", lambda: self.start_tool("edit_text"),
              "Edit existing text in place. The original is removed; new text uses the closest installed font.")
        s.add("Delete Text", lambda: self.start_tool("delete_text"), "Removes the selected text from the page.")
        s.add("Type Text (match font)", lambda: self.start_tool("type_text"),
              "Click and type. Font, size, color and baseline are copied from nearby text.")
        s.add("Find and Replace…", self.find_replace, "Replace text across the whole document, same style.")
        s.add("Highlight Text", lambda: self.start_tool("t_highlight"), "Real highlight annotation snapped to text.")
        s.add("Underline Text", lambda: self.start_tool("t_underline"), "Real underline annotation snapped to text.")
        s.add("Strikethrough Text", lambda: self.start_tool("t_strike"),
              "Real strikethrough annotation snapped to text.")
        d = P.section("Document", expanded=False, index=1)
        d.add("Watermark…", self.watermark, "Diagonal text watermark on every page.")
        d.add("Header / Footer…", self.header_footer, "Text or page numbers at the top/bottom of every page.")
        P.set_doc_enabled(self.renderer is not None)

    # ---------- routing ----------
    def start_tool(self, kind):
        if kind not in HINTS:
            return super().start_tool(kind)
        if not self.renderer:
            return
        self.tool, self.tool_props = kind, {}
        self.viewer.set_tool(kind)
        self.panel.set_active_tool(kind)
        self.statusBar().showMessage(HINTS[kind])

    def _on_area(self, page, x0, y0, x1, y1):
        k = self.tool
        if k not in HINTS or not self.renderer:
            return super()._on_area(page, x0, y0, x1, y1)
        self._cur_page = page
        try:
            if k in ("t_highlight", "t_underline", "t_strike"):
                self._text_markup(k, page, x0, y0, x1, y1)
            elif k == "edit_text":
                self._edit_text(page, x0, y0, x1, y1)
            elif k == "delete_text":
                self._delete_text(page, x0, y0, x1, y1)
            elif k == "type_text":
                self._type_text(page, x0, y0)
        except Exception as e:
            QMessageBox.critical(self, "Text tool", str(e))

    @staticmethod
    def _user_rect(g, x0, y0, x1, y1):
        ax, ay = textedit.frac_to_user(g, min(x0, x1), min(y0, y1))
        bx, by = textedit.frac_to_user(g, max(x0, x1), max(y0, y1))
        r = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
        if r[2] - r[0] < 4 and r[3] - r[1] < 4:
            cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            r = (cx - 2, cy - 2, cx + 2, cy + 2)
        return r

    # ---------- tools ----------
    def _text_markup(self, k, page, x0, y0, x1, y1):
        src = self.hist[self.hi]
        g = textedit.geometry(src, page)
        rects = textedit.selection_rects(src, page, g, (x0, y0), (x1, y1))
        if not rects:
            self.statusBar().showMessage("Start and end of the drag must be on text (scanned page? run OCR).", 5000)
            return
        kind = {"t_highlight": "highlight", "t_underline": "underline", "t_strike": "strike"}[k]
        color = theme.HIGHLIGHT_RGB if k == "t_highlight" else self.ann_color
        self._apply(an.add_text_markup, page, rects, kind, color, label=f"{kind.capitalize()} added")

    def _edit_text(self, page, x0, y0, x1, y1):
        src = self.hist[self.hi]
        g = textedit.geometry(src, page)
        rect = self._user_rect(g, x0, y0, x1, y1)
        info = textedit.analyze(src, page, rect)
        if not info:
            self.statusBar().showMessage(NO_TEXT, 6000)
            return
        st = info["style"]
        fam = fonts.guess_family(st["name"])
        dlg = TextStyleDialog(
            "Edit Text", "\n".join(l["text"] for l in info["lines"]), fonts.families(), fam, st["size"],
            st["color"], st["bold"], st["italic"], False, False,
            info=f"Detected: {st['name'] or 'unknown font'}, {st['size']} pt. "
                 f"Written with the closest installed font ({fam}); change it below if needed.",
            parent=self)
        if not dlg.exec():
            return
        res = dlg.values()
        positions = [textedit.user_to_frac(g, l["x"], l["y"]) for l in info["lines"]]
        items = textedit.make_items(g, page, res, positions)
        self._apply(textedit.replace_text, page, rect, items, label="Text edited")

    def _delete_text(self, page, x0, y0, x1, y1):
        src = self.hist[self.hi]
        g = textedit.geometry(src, page)
        rect = self._user_rect(g, x0, y0, x1, y1)
        if not textedit.analyze(src, page, rect):
            self.statusBar().showMessage(NO_TEXT, 6000)
            return
        self._apply(textedit.remove_text, page, rect, label="Text deleted")

    def _type_text(self, page, x0, y0):
        src = self.hist[self.hi]
        g = textedit.geometry(src, page)
        ux, uy = textedit.frac_to_user(g, x0, y0)
        st = textedit.sample_style(src, page, ux, uy)
        fam, size, color, bold, italic = fonts.default_family(), 12.0, (0.0, 0.0, 0.0), False, False
        info = "No nearby text found: default style."
        if st:
            fam, size, color = fonts.guess_family(st["name"]), st["size"], st["color"]
            bold, italic = st["bold"], st["italic"]
            info = f"Style copied from nearby text: {st['name'] or 'unknown font'}, {size} pt (font: {fam})."
            if abs(uy - st["y"]) < 0.8 * size:
                uy = st["y"]  # align with the neighbouring baseline
        dlg = TextStyleDialog("Type Text", "", fonts.families(), fam, size, color, bold, italic, False, False,
                              info=info, parent=self)
        if not dlg.exec():
            return
        res = dlg.values()
        items = textedit.make_items(g, page, res, [textedit.user_to_frac(g, ux, uy)])
        self._apply(ed.apply_items, items, label="Text added")

    # ---------- document-level ----------
    def find_replace(self):
        if not self.renderer:
            return
        find, ok = QInputDialog.getText(self, "Find and Replace", "Find:")
        if not ok or not find:
            return
        repl, ok = QInputDialog.getText(self, "Find and Replace", "Replace with:")
        if not ok:
            return
        cs = QMessageBox.question(self, "Find and Replace", "Match case?") == QMessageBox.StandardButton.Yes
        self._apply(textedit.find_replace, find, repl, cs, label="Replace done")

    def watermark(self):
        text, ok = QInputDialog.getText(self, "Watermark", "Watermark text:", text="CONFIDENTIAL")
        if not ok or not text.strip():
            return
        size, ok = QInputDialog.getInt(self, "Watermark", "Font size (pt):", 80, 10, 300)
        if not ok:
            return
        op, ok = QInputDialog.getInt(self, "Watermark", "Opacity (%):", 18, 3, 100)
        if not ok:
            return
        self._apply(ed.add_watermark, text.strip(), size, op / 100, label="Watermark added")

    def header_footer(self):
        codes = {"Bottom center": "bc", "Bottom right": "br", "Bottom left": "bl",
                 "Top center": "tc", "Top right": "tr", "Top left": "tl"}
        pos, ok = QInputDialog.getItem(self, "Header / Footer", "Position:", list(codes), 0, False)
        if not ok:
            return
        fmt, ok = QInputDialog.getItem(self, "Header / Footer", "Text ({n} = page, {total} = page count):",
                                       ["Page {n} of {total}", "{n}", "Confidential"], 0, True)
        if not ok or not fmt.strip():
            return
        start, ok = QInputDialog.getInt(self, "Header / Footer", "First page number:", 1, 0, 100000)
        if not ok:
            return
        size, ok = QInputDialog.getInt(self, "Header / Footer", "Font size (pt):", 10, 6, 48)
        if not ok:
            return
        self._apply(ed.add_page_numbers, codes[pos], fmt, start, size, label="Header/footer added")
