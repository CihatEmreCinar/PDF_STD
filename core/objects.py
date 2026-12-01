import os
import shutil

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from core.pdf_editor import apply_items
from core.textedit import geometry, user_to_frac

TEXT, PATH, IMAGE = 1, 2, 3
_NAMES = {1: "text", 2: "shape", 3: "image", 4: "shading", 5: "form"}
# All functions of this module are wrapped with the PDFium lock (see app/pro_window.py).


def _objs(page):
    return [(o, o.get_bounds()) for o in page.get_objects(max_depth=1)]


def _edit(src, dst, page_index, fn):
    pdf = pdfium.PdfDocument(src)
    try:
        page = pdf[page_index]
        try:
            res = fn(page)
        finally:
            page.close()
        pdf.save(dst)
        return res
    finally:
        pdf.close()


def _obj(page, idx):
    objs = _objs(page)
    if not 0 <= idx < len(objs):
        raise ValueError("The object no longer exists.")
    return objs[idx]


def find_object(src, page_index, x, y, tol=3.0):
    """Smallest top-level page object under a user-space point: {index, type, bounds} or None."""
    pdf = pdfium.PdfDocument(src)
    try:
        page = pdf[page_index]
        try:
            best = None
            for k, (o, bb) in enumerate(_objs(page)):
                l, b, r, t = bb
                if l - tol <= x <= r + tol and b - tol <= y <= t + tol:
                    area = max(1e-6, (r - l) * (t - b))
                    if best is None or area < best["area"]:
                        best = {"index": k, "type": _NAMES.get(o.type, "object"), "bounds": bb, "area": area}
            return best
        finally:
            page.close()
    finally:
        pdf.close()


def move_object(src, dst, page_index, idx, dx, dy):
    def fn(page):
        o, _ = _obj(page, idx)
        pdfium_c.FPDFPageObj_Transform(o.raw, 1, 0, 0, 1, dx, dy)
        page.gen_content()
    _edit(src, dst, page_index, fn)


def scale_object(src, dst, page_index, idx, factor):
    def fn(page):
        o, (l, b, r, t) = _obj(page, idx)
        cx, cy = (l + r) / 2, (b + t) / 2
        pdfium_c.FPDFPageObj_Transform(o.raw, factor, 0, 0, factor, cx * (1 - factor), cy * (1 - factor))
        page.gen_content()
    _edit(src, dst, page_index, fn)


def delete_object(src, dst, page_index, idx):
    def fn(page):
        o, _ = _obj(page, idx)
        page.remove_obj(o)
        page.gen_content()
    _edit(src, dst, page_index, fn)


def replace_image(src, dst, page_index, idx, image_path):
    g = geometry(src, page_index)
    holder = {}

    def fn(page):
        o, bb = _obj(page, idx)
        if o.type != IMAGE:
            raise ValueError("The clicked object is not an image.")
        holder["bb"] = bb
        page.remove_obj(o)
        page.gen_content()

    tmp = dst + ".rm.pdf"
    try:
        _edit(src, tmp, page_index, fn)
        l, b, r, t = holder["bb"]
        u0, v0 = user_to_frac(g, l, t)
        u1, v1 = user_to_frac(g, r, b)
        apply_items(tmp, dst, [{"kind": "image", "page": page_index, "x0": u0, "y0": v0, "x1": u1, "y1": v1,
                                "path": image_path}])
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def redact_area(src, dst, page_index, rect, remove_images=True):
    """Permanent redaction: text objects touching the area are removed (not just covered), images optionally,
    shapes fully inside are removed, then a black box is drawn."""
    L, B, R, T = rect

    def fn(page):
        hits = []
        for o, (l, b, r, t) in _objs(page):
            if r < L or l > R or t < B or b > T:
                continue
            full = l >= L and r <= R and b >= B and t <= T
            if o.type == TEXT or (o.type == IMAGE and (full or remove_images)) or (o.type == PATH and full):
                hits.append(o)
        for o in hits:
            page.remove_obj(o)
        box = pdfium_c.FPDFPageObj_CreateNewRect(L, B, R - L, T - B)
        pdfium_c.FPDFPageObj_SetFillColor(box, 0, 0, 0, 255)
        pdfium_c.FPDFPath_SetDrawMode(box, 1, 0)
        pdfium_c.FPDFPage_InsertObject(page.raw, box)
        page.gen_content()
    _edit(src, dst, page_index, fn)


def purge_outside_crop(src, dst):
    """Remove page objects lying completely outside each page's crop box (makes a crop permanent)."""
    pdf = pdfium.PdfDocument(src)
    removed = 0
    try:
        for i in range(len(pdf)):
            page = pdf[i]
            try:
                l, b, r, t = page.get_cropbox()
                hits = [o for o, bb in _objs(page) if bb[2] < l or bb[0] > r or bb[3] < b or bb[1] > t]
                for o in hits:
                    page.remove_obj(o)
                if hits:
                    page.gen_content()
                    removed += len(hits)
            finally:
                page.close()
        if not removed:
            raise ValueError("Nothing outside the crop area to remove.")
        pdf.save(dst)
    finally:
        pdf.close()


def flatten(src, dst):
    """Merge annotations and form fields into the page content."""
    pdf = pdfium.PdfDocument(src)
    done = 0
    try:
        for i in range(len(pdf)):
            page = pdf[i]
            try:
                if pdfium_c.FPDFPage_Flatten(page.raw, 0) == 1:
                    done += 1
            finally:
                page.close()
        if not done:
            raise ValueError("No annotations or form fields to flatten.")
        pdf.save(dst)
    finally:
        pdf.close()