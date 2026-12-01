import io
import math
import os

from pypdf import PdfReader, PdfWriter, Transformation
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

_FONT = None
_REG: dict = {}


def get_font() -> str:
    """A Unicode TTF (Turkish characters work). Falls back to Helvetica if none is found."""
    global _FONT
    if _FONT:
        return _FONT
    cands = [r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\segoeui.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/Library/Fonts/Arial.ttf"]
    for c in cands:
        if os.path.exists(c):
            try:
                pdfmetrics.registerFont(TTFont("StudioFont", c))
                _FONT = "StudioFont"
                return _FONT
            except Exception:
                pass
    _FONT = "Helvetica"
    return _FONT


def font_for_path(path) -> str:
    if not path:
        return get_font()
    if path in _REG:
        return _REG[path]
    try:
        name = f"F{len(_REG)}"
        pdfmetrics.registerFont(TTFont(name, path))
        _REG[path] = name
    except Exception:
        _REG[path] = get_font()
    return _REG[path]


def wrap_text(text, font, size, maxw):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            t = f"{cur} {word}" if cur else word
            if not cur or pdfmetrics.stringWidth(t, font, size) <= maxw:
                cur = t
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


# ---- page geometry: overlay is drawn in DISPLAYED orientation, then mapped onto the page ----

def _geom(page):
    box = page.cropbox
    x0, y0, x1, y1 = float(box.left), float(box.bottom), float(box.right), float(box.top)
    w, h = x1 - x0, y1 - y0
    rot = int(page.rotation) % 360
    wd, hd = (h, w) if rot in (90, 270) else (w, h)
    return x0, y0, w, h, rot, wd, hd


def _ctm(x0, y0, w, h, rot):
    if rot == 0:
        t = Transformation()
    elif rot == 90:
        t = Transformation((0, 1, -1, 0, w, 0))
    elif rot == 180:
        t = Transformation((-1, 0, 0, -1, w, h))
    else:
        t = Transformation((0, -1, 1, 0, 0, h))
    return t.translate(x0, y0)


def _decor(c, it, ff, size, text, x, y):
    if not (it.get("underline") or it.get("strike")):
        return
    tw = pdfmetrics.stringWidth(text, ff, size)
    c.setLineWidth(max(0.5, size * 0.06))
    if it.get("underline"):
        c.line(x, y - size * 0.12, x + tw, y - size * 0.12)
    if it.get("strike"):
        c.line(x, y + size * 0.30, x + tw, y + size * 0.30)


def _draw(c, it, wd, hd):
    kind = it["kind"]
    f = get_font()
    col = it.get("color", (0.8, 0.1, 0.1))

    if kind == "pagenum":
        size, text, pos = it["size"], it["text"], it["pos"]
        m = 28
        tw = pdfmetrics.stringWidth(text, f, size)
        x = {"l": m, "c": (wd - tw) / 2, "r": wd - m - tw}[pos[1]]
        y = m if pos[0] == "b" else hd - m - size
        c.setFont(f, size)
        c.setFillColorRGB(0, 0, 0)
        c.drawString(x, y, text)
        return

    if kind == "watermark":
        size, text = it["size"], it["text"]
        maxw = math.hypot(wd, hd) * 0.8
        tw = pdfmetrics.stringWidth(text, f, size)
        if tw > maxw:
            size *= maxw / tw
        c.saveState()
        c.setFillColorRGB(*it.get("color", (0.5, 0.5, 0.5)))
        c.setFillAlpha(it.get("opacity", 0.18))
        c.setFont(f, size)
        c.translate(wd / 2, hd / 2)
        c.rotate(it.get("angle", 45))
        c.drawCentredString(0, -size * 0.3, text)
        c.restoreState()
        return

    if kind == "textat":  # single line, anchored at its baseline-left point
        ff = font_for_path(it.get("font"))
        size = it["size"]
        x, y = it["x0"] * wd, (1 - it["y0"]) * hd
        c.saveState()
        c.setFillColorRGB(*it.get("color", (0, 0, 0)))
        c.setStrokeColorRGB(*it.get("color", (0, 0, 0)))
        c.setFont(ff, size)
        c.drawString(x, y, it["text"])
        _decor(c, it, ff, size, it["text"], x, y)
        c.restoreState()
        return

    ax, ay = it["x0"] * wd, (1 - it["y0"]) * hd
    bx, by = it["x1"] * wd, (1 - it["y1"]) * hd
    l, r = sorted((ax, bx))
    b, t = sorted((ay, by))
    bw, bh = r - l, t - b

    c.saveState()
    c.setStrokeColorRGB(*col)
    c.setFillColorRGB(*col)
    c.setLineWidth(2)
    if kind == "highlight":
        c.setFillAlpha(0.4)
        c.rect(l, b, bw, bh, stroke=0, fill=1)
    elif kind == "underline":
        c.line(l, b, r, b)
    elif kind == "strikeout":
        c.line(l, (b + t) / 2, r, (b + t) / 2)
    elif kind == "rect":
        c.rect(l, b, bw, bh, stroke=1, fill=0)
    elif kind == "ellipse":
        c.ellipse(l, b, r, t, stroke=1, fill=0)
    elif kind in ("line", "arrow"):
        c.line(ax, ay, bx, by)
        if kind == "arrow":
            ang = math.atan2(by - ay, bx - ax)
            for d in (math.radians(155), math.radians(-155)):
                c.line(bx, by, bx + 12 * math.cos(ang + d), by + 12 * math.sin(ang + d))
    elif kind == "text":
        size = it["size"]
        ff = font_for_path(it.get("font"))
        c.setFont(ff, size)
        y = t - size
        for line in wrap_text(it["text"], ff, size, max(bw, size * 2)):
            c.drawString(l, y, line)
            _decor(c, it, ff, size, line, l, y)
            y -= size * 1.2
    elif kind == "image":
        if bw > 2 and bh > 2:
            c.drawImage(ImageReader(it["path"]), l, b, bw, bh, mask="auto",
                        preserveAspectRatio=True, anchor="c")
    elif kind == "stamp":
        if bw > 8 and bh > 8:
            text = it["text"]
            c.setLineWidth(2.5)
            c.roundRect(l, b, bw, bh, 6, stroke=1, fill=0)
            fs = max(4, min(bh * 0.55, bw * 0.88 / max(1e-3, pdfmetrics.stringWidth(text, f, 1))))
            c.setFont(f, fs)
            c.drawCentredString(l + bw / 2, b + bh / 2 - fs * 0.35, text)
    c.restoreState()


def apply_items(src, dst, items):
    """Flatten overlay items into the page content (permanent marks)."""
    w = PdfWriter(clone_from=PdfReader(src))
    by_page = {}
    for it in items:
        by_page.setdefault(it["page"], []).append(it)
    for i, its in by_page.items():
        page = w.pages[i]
        x0, y0, pw, ph, rot, wd, hd = _geom(page)
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(wd, hd))
        for it in its:
            _draw(c, it, wd, hd)
        c.showPage()
        c.save()
        buf.seek(0)
        page.merge_transformed_page(PdfReader(buf).pages[0], _ctm(x0, y0, pw, ph, rot), over=True)
    with open(dst, "wb") as fh:
        w.write(fh)


def add_page_numbers(src, dst, pos="bc", fmt="{n}", start=1, size=10):
    """Page numbers / header / footer text. fmt may use {n} and {total}."""
    n = len(PdfReader(src).pages)
    items = []
    for i in range(n):
        try:
            text = fmt.format(n=start + i, total=start + n - 1)
        except (KeyError, IndexError, ValueError):
            raise ValueError("Invalid format. Use only {n} and {total}.") from None
        items.append({"kind": "pagenum", "page": i, "pos": pos, "size": size, "text": text})
    apply_items(src, dst, items)


def add_watermark(src, dst, text, size=80, opacity=0.18):
    n = len(PdfReader(src).pages)
    apply_items(src, dst, [{"kind": "watermark", "page": i, "text": text, "size": size, "opacity": opacity}
                           for i in range(n)])