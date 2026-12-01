import ctypes
import math
import os
import re
import shutil

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from pypdf import PdfReader

from core import fonts
from core.pdf_editor import _geom, apply_items

TEXT = pdfium_c.FPDF_PAGEOBJ_TEXT


# ---------- geometry ----------

def geometry(path, page_index):
    return _geom(PdfReader(path).pages[page_index])


def frac_to_user(g, u, v):
    """Displayed-page fractions (top-left origin) -> PDF user space."""
    x0, y0, w, h, rot, _, _ = g
    if rot == 0:
        a, b = u, 1 - v
    elif rot == 90:
        a, b = v, u
    elif rot == 180:
        a, b = 1 - u, v
    else:
        a, b = 1 - v, 1 - u
    return x0 + a * w, y0 + b * h


def user_to_frac(g, x, y):
    x0, y0, w, h, rot, _, _ = g
    a, b = (x - x0) / w, (y - y0) / h
    if rot == 0:
        return a, 1 - b
    if rot == 90:
        return b, a
    if rot == 180:
        return 1 - a, b
    return 1 - b, 1 - a


# ---------- page object helpers (top-level text objects only) ----------

def _text_objs(page):
    for o in page.get_objects(filter=(TEXT,), max_depth=1):
        yield o, o.get_bounds()


def _hit(bb, rect):
    l, b, r, t = bb
    L, B, R, T = rect
    il, ib, ir, it = max(l, L), max(b, B), min(r, R), min(t, T)
    if ir < il or it < ib:
        return False
    if (R - L) < 8 and (T - B) < 8:  # a click: any text under the pointer
        return True
    area = (r - l) * (t - b)
    if area <= 0:
        return True
    if (ir - il) * (it - ib) / area >= 0.5:
        return True
    cx, cy = (l + r) / 2, (b + t) / 2
    return L <= cx <= R and B <= cy <= T


def _obj_text(o, tp):
    n = pdfium_c.FPDFTextObj_GetText(o.raw, tp.raw, None, 0)
    if n <= 2:
        return ""
    buf = (ctypes.c_ushort * (n // 2))()
    pdfium_c.FPDFTextObj_GetText(o.raw, tp.raw, buf, n)
    return bytes(buf).decode("utf-16le", "ignore").rstrip("\x00").replace("\r", "").replace("\n", " ")


def _style(o):
    bb = o.get_bounds()
    size = 0.0
    try:
        sz = ctypes.c_float()
        if pdfium_c.FPDFTextObj_GetFontSize(o.raw, ctypes.byref(sz)):
            size = sz.value
    except Exception:
        pass
    x, y, scale = bb[0], bb[1], 1.0
    try:
        m = o.get_matrix()
        x, y = m.e, m.f
        scale = math.hypot(m.a, m.b) or 1.0
    except Exception:
        pass
    eff = size * scale
    if not 3 <= eff <= 300:
        eff = max(4.0, (bb[3] - bb[1]) / 1.2)
    color = (0.0, 0.0, 0.0)
    try:
        r, g, b, a = (ctypes.c_uint() for _ in range(4))
        if pdfium_c.FPDFPageObj_GetFillColor(o.raw, ctypes.byref(r), ctypes.byref(g),
                                             ctypes.byref(b), ctypes.byref(a)):
            color = (r.value / 255, g.value / 255, b.value / 255)
    except Exception:
        pass
    name, weight = "", 0
    try:
        font = pdfium_c.FPDFTextObj_GetFont(o.raw)
        for fn in ("FPDFFont_GetBaseFontName", "FPDFFont_GetFamilyName"):
            f = getattr(pdfium_c, fn, None)
            if not f:
                continue
            n = f(font, None, 0)
            if n > 1:
                buf = ctypes.create_string_buffer(n)
                f(font, buf, n)
                name = buf.value.decode("latin-1", "ignore")
                break
        wf = getattr(pdfium_c, "FPDFFont_GetWeight", None)
        if wf:
            weight = int(wf(font))
    except Exception:
        pass
    bold, italic = fonts.style_flags(name, weight)
    return {"name": name, "size": round(eff, 1), "color": color, "bold": bold, "italic": italic,
            "x": x, "y": y, "bounds": bb}


# ---------- analysis ----------

def analyze(path, page_index, rect):
    """Text objects under rect -> {'lines': [{x, y, text}], 'style': {...}} or None."""
    objs = []
    pdf = pdfium.PdfDocument(path)
    try:
        page = pdf[page_index]
        try:
            tp = page.get_textpage()
            try:
                for o, bb in _text_objs(page):
                    if _hit(bb, rect):
                        st = _style(o)
                        st["text"] = _obj_text(o, tp)
                        objs.append(st)
            finally:
                tp.close()
        finally:
            page.close()
    finally:
        pdf.close()
    if not objs:
        return None
    clusters = []
    for st in sorted(objs, key=lambda s: -s["y"]):
        for cl in clusters:
            if abs(cl[0]["y"] - st["y"]) <= max(2.0, 0.3 * st["size"]):
                cl.append(st)
                break
        else:
            clusters.append([st])
    lines = []
    for cl in clusters:
        cl.sort(key=lambda s: s["x"])
        txt, prev_r = "", None
        for s in cl:
            t = s["text"]
            if prev_r is not None and s["bounds"][0] - prev_r > 0.2 * s["size"] \
                    and not txt.endswith(" ") and not t.startswith(" "):
                txt += " "
            txt += t
            prev_r = s["bounds"][2]
        lines.append({"x": cl[0]["x"], "y": cl[0]["y"], "text": txt})
    return {"lines": lines, "style": clusters[0][0]}


def sample_style(path, page_index, x, y, max_dist=40.0):
    """Style of the text object nearest to a user-space point (None if nothing within max_dist pt)."""
    pdf = pdfium.PdfDocument(path)
    try:
        page = pdf[page_index]
        try:
            best = None
            for o, bb in _text_objs(page):
                d = math.hypot(max(bb[0] - x, 0, x - bb[2]), max(bb[1] - y, 0, y - bb[3]))
                if d <= max_dist and (best is None or d < best[0]):
                    best = (d, _style(o))
            return best[1] if best else None
        finally:
            page.close()
    finally:
        pdf.close()


# ---------- modification ----------

def remove_text(src, dst, page_index, rect):
    """Genuinely removes the text objects under rect from the page content."""
    pdf = pdfium.PdfDocument(src)
    try:
        page = pdf[page_index]
        try:
            hits = [o for o, bb in _text_objs(page) if _hit(bb, rect)]
            if not hits:
                raise ValueError("No editable text found in the selected area.")
            for o in hits:
                page.remove_obj(o)
            page.gen_content()
        finally:
            page.close()
        pdf.save(dst)
    finally:
        pdf.close()


def make_items(g, page_index, res, positions):
    """Overlay 'textat' items for each line of res['text']; extra lines continue downwards."""
    hd = g[6]
    path = fonts.path_for(res["family"], res["bold"], res["italic"])
    out = []
    for k, txt in enumerate(res["text"].split("\n")):
        if not txt.strip():
            continue
        if k < len(positions):
            u, v = positions[k]
        else:
            u, v0 = positions[-1]
            v = v0 + (k - (len(positions) - 1)) * res["size"] * 1.2 / hd
        out.append({"kind": "textat", "page": page_index, "x0": u, "y0": v, "text": txt,
                    "size": res["size"], "color": res["color"], "font": path,
                    "underline": res["underline"], "strike": res["strike"]})
    return out


def replace_text(src, dst, page_index, rect, items):
    """Remove the original text and write the new lines: one undo step."""
    tmp = dst + ".rm.pdf"
    try:
        remove_text(src, tmp, page_index, rect)
        if items:
            apply_items(tmp, dst, items)
        else:
            shutil.copyfile(tmp, dst)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def find_replace(src, dst, find, repl, match_case=False):
    """Replace text in every text object that contains `find`, keeping its font/size/color."""
    reader = PdfReader(src)
    items, total = [], 0
    tmp = dst + ".rm.pdf"
    pdf = pdfium.PdfDocument(src)
    try:
        for pi in range(len(reader.pages)):
            g = _geom(reader.pages[pi])
            page = pdf[pi]
            try:
                hits = []
                tp = page.get_textpage()
                try:
                    for o, bb in _text_objs(page):
                        txt = _obj_text(o, tp)
                        if (find in txt) if match_case else (find.lower() in txt.lower()):
                            new = (txt.replace(find, repl) if match_case
                                   else re.sub(re.escape(find), lambda m: repl, txt, flags=re.I))
                            hits.append((o, _style(o), new))
                finally:
                    tp.close()
                for o, st, new in hits:
                    page.remove_obj(o)
                    u, v = user_to_frac(g, st["x"], st["y"])
                    res = {"text": new, "family": fonts.guess_family(st["name"]), "bold": st["bold"],
                           "italic": st["italic"], "size": st["size"], "color": st["color"],
                           "underline": False, "strike": False}
                    items += make_items(g, pi, res, [(u, v)])
                    total += 1
                if hits:
                    page.gen_content()
            finally:
                page.close()
        if total == 0:
            raise ValueError(f"'{find}' was not found in editable text.")
        pdf.save(tmp)
    finally:
        pdf.close()
    try:
        apply_items(tmp, dst, items)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return total


# ---------- text-snapped selection (for real markup annotations) ----------

def selection_rects(path, page_index, g, p0, p1, tol=12.0):
    """Line rects (l, b, r, t) in user space for the text between two display-fraction points."""
    x0, y0 = frac_to_user(g, *p0)
    x1, y1 = frac_to_user(g, *p1)
    pdf = pdfium.PdfDocument(path)
    try:
        page = pdf[page_index]
        try:
            tp = page.get_textpage()
            try:
                a = pdfium_c.FPDFText_GetCharIndexAtPos(tp.raw, x0, y0, tol, tol)
                b = pdfium_c.FPDFText_GetCharIndexAtPos(tp.raw, x1, y1, tol, tol)
                if a < 0 or b < 0:
                    return []
                i0, i1 = min(a, b), max(a, b)
                n = pdfium_c.FPDFText_CountRects(tp.raw, i0, i1 - i0 + 1)
                out = []
                for k in range(n):
                    l, t, r, bt = (ctypes.c_double() for _ in range(4))
                    if pdfium_c.FPDFText_GetRect(tp.raw, k, ctypes.byref(l), ctypes.byref(t),
                                                 ctypes.byref(r), ctypes.byref(bt)):
                        out.append((l.value, min(t.value, bt.value), r.value, max(t.value, bt.value)))
                return out
            finally:
                tp.close()
        finally:
            page.close()
    finally:
        pdf.close()