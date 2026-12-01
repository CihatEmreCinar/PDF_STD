import ctypes

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from core.pdfium_lock import LOCK


class PdfOpenError(Exception):
    pass


class PasswordRequired(PdfOpenError):
    pass


def _rects(tp, i0, cnt):
    """Line rects (l, b, r, t) in user space for a character range."""
    out = []
    n = pdfium_c.FPDFText_CountRects(tp.raw, i0, cnt)
    for k in range(n):
        l, t, r, b = (ctypes.c_double() for _ in range(4))
        if pdfium_c.FPDFText_GetRect(tp.raw, k, ctypes.byref(l), ctypes.byref(t), ctypes.byref(r),
                                     ctypes.byref(b)):
            out.append((l.value, min(t.value, b.value), r.value, max(t.value, b.value)))
    return out


class PdfRenderer:
    def __init__(self, path: str, password: str | None = None):
        self.path = path
        self.closed = False
        with LOCK:
            try:
                self._pdf = pdfium.PdfDocument(path, password=password)
            except Exception as e:
                if "password" in str(e).lower():
                    raise PasswordRequired(str(e)) from e
                raise PdfOpenError(str(e)) from e
            self._page_count = len(self._pdf)
            try:  # makes form fields visible
                if self._pdf.get_formtype() != 0:
                    self._pdf.init_forms()
            except Exception:
                pass
            self._sizes, self._geoms = [], []
            for i in range(self._page_count):
                page = self._pdf[i]
                try:
                    w, h = page.get_size()
                    self._sizes.append((w, h))
                    try:
                        l, b, r, t = page.get_cropbox()
                        rot = int(page.get_rotation()) % 360
                        cw, ch = r - l, t - b
                        if cw <= 0 or ch <= 0:
                            raise ValueError
                    except Exception:
                        l, b, cw, ch, rot = 0.0, 0.0, w, h, 0
                    wd, hd = (ch, cw) if rot in (90, 270) else (cw, ch)
                    self._geoms.append((l, b, cw, ch, rot, wd, hd))
                finally:
                    page.close()

    def __len__(self):
        return self._page_count

    def page_size(self, i: int):
        """(width, height) of the displayed page in PDF points."""
        return self._sizes[i]

    def geom(self, i: int):
        """(x0, y0, w, h, rotation, display_w, display_h) of the crop box."""
        return self._geoms[i]

    def render(self, i: int, scale: float):
        with LOCK:
            if self.closed:
                raise RuntimeError("document closed")
            page = self._pdf[i]
            try:
                return page.render(scale=scale).to_pil()
            finally:
                page.close()

    def text(self, i: int) -> str:
        with LOCK:
            if self.closed:
                raise RuntimeError("document closed")
            page = self._pdf[i]
            try:
                tp = page.get_textpage()
                try:
                    return tp.get_text_range()
                finally:
                    tp.close()
            finally:
                page.close()

    def range_rects(self, i, ranges):
        """[(start, count)] -> [[rects]] for one page, opening its text page only once."""
        with LOCK:
            if self.closed:
                raise RuntimeError("document closed")
            page = self._pdf[i]
            try:
                tp = page.get_textpage()
                try:
                    return [_rects(tp, s, c) for s, c in ranges]
                finally:
                    tp.close()
            finally:
                page.close()

    def toc(self):
        """[(level, title, page_index|None)]"""
        out = []
        with LOCK:
            try:
                for item in self._pdf.get_toc():
                    out.append((item.level, item.title or "", item.page_index))
            except Exception:
                pass
        return out

    def search(self, text: str, start: int = 0):
        text = text.lower()
        n = self._page_count
        for k in range(n):
            i = (start + k) % n
            if text in self.text(i).lower():
                return i
        return None

    def find_all(self, term: str, match_case: bool = False, limit: int = 3000):
        """[(page_index, [rects in user space])] - one entry per match (pdfium search, slower)."""
        out = []
        with LOCK:
            for i in range(self._page_count):
                page = self._pdf[i]
                try:
                    tp = page.get_textpage()
                    try:
                        s = tp.search(term, match_case=match_case)
                        while len(out) < limit:
                            m = s.get_next()
                            if not m:
                                break
                            out.append((i, _rects(tp, m[0], m[1])))
                    finally:
                        tp.close()
                finally:
                    page.close()
        return out

    def selection(self, i, x0, y0, x1, y1, tol=12.0):
        """Text between two user-space points -> (text, [rects]). ('', []) if not on text."""
        with LOCK:
            page = self._pdf[i]
            try:
                tp = page.get_textpage()
                try:
                    a = pdfium_c.FPDFText_GetCharIndexAtPos(tp.raw, x0, y0, tol, tol)
                    b = pdfium_c.FPDFText_GetCharIndexAtPos(tp.raw, x1, y1, tol, tol)
                    if a < 0 or b < 0:
                        return "", []
                    i0, i1 = min(a, b), max(a, b)
                    cnt = i1 - i0 + 1
                    return tp.get_text_range(index=i0, count=cnt), _rects(tp, i0, cnt)
                finally:
                    tp.close()
            finally:
                page.close()

    def close(self):
        with LOCK:
            self.closed = True
            try:
                self._pdf.close()
            except Exception:
                pass