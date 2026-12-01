from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Text
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject,
                           NumberObject, TextStringObject)

from core.page_manager import _frac_to_box

_SKIP = {"/Link", "/Widget", "/Popup"}
_SUBTYPES = {"highlight": "/Highlight", "underline": "/Underline", "strike": "/StrikeOut"}


def list_annots(path):
    """[(page_index, annot_index, subtype, contents)] - real annotation objects only."""
    out = []
    for pi, page in enumerate(PdfReader(path).pages):
        arr = page.get("/Annots")
        if arr is None:
            continue
        for ai, a in enumerate(arr.get_object()):
            o = a.get_object()
            st = str(o.get("/Subtype"))
            if st in _SKIP:
                continue
            out.append((pi, ai, st.lstrip("/"), str(o.get("/Contents") or "")))
    return out


def remove_annots(src, dst, pairs):
    w = PdfWriter(clone_from=PdfReader(src))
    by = {}
    for pi, ai in pairs:
        by.setdefault(pi, set()).add(ai)
    for pi, idx in by.items():
        page = w.pages[pi]
        if page.get("/Annots") is None:
            continue
        arr = page["/Annots"].get_object()
        page[NameObject("/Annots")] = ArrayObject([a for i, a in enumerate(arr) if i not in idx])
    with open(dst, "wb") as f:
        w.write(f)


def add_note(src, dst, page_index, fx, fy, text):
    """Real sticky-note annotation at a point (fractions of the displayed page, top-left origin)."""
    w = PdfWriter(clone_from=PdfReader(src))
    page = w.pages[page_index]
    box = _frac_to_box(page, (fx, fy, min(1.0, fx + 0.03), min(1.0, fy + 0.03)))
    ann = Text(rect=(float(box.left), float(box.bottom), float(box.right), float(box.top)),
               text=text, open=False)
    w.add_annotation(page_number=page_index, annotation=ann)
    with open(dst, "wb") as f:
        w.write(f)


def _ap_ops(kind, rects, color):
    r, g, b = color
    ops = []
    if kind == "highlight":
        ops += ["/GS gs", f"{r:.3f} {g:.3f} {b:.3f} rg"]
        for l, bt, rr, t in rects:
            ops.append(f"{l:.2f} {bt:.2f} {rr - l:.2f} {t - bt:.2f} re f")
    else:
        ops.append(f"{r:.3f} {g:.3f} {b:.3f} RG")
        for l, bt, rr, t in rects:
            h = t - bt
            y = bt + h * (0.5 if kind == "strike" else 0.12)
            ops += [f"{max(0.6, h * 0.07):.2f} w", f"{l:.2f} {y:.2f} m {rr:.2f} {y:.2f} l S"]
    return "\n".join(ops).encode()


def add_text_markup(src, dst, page_index, rects, kind, color):
    """Real Highlight/Underline/StrikeOut annotation over text rects (page user space: l, b, r, t)."""
    w = PdfWriter(clone_from=PdfReader(src))
    quads = []
    for l, b, r, t in rects:
        quads += [l, t, r, t, l, b, r, b]  # top-left, top-right, bottom-left, bottom-right
    pad = 2.0
    box = [min(r[0] for r in rects) - pad, min(r[1] for r in rects) - pad,
           max(r[2] for r in rects) + pad, max(r[3] for r in rects) + pad]
    ann = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"),
        NameObject("/Subtype"): NameObject(_SUBTYPES[kind]),
        NameObject("/Rect"): ArrayObject([FloatObject(v) for v in box]),
        NameObject("/QuadPoints"): ArrayObject([FloatObject(v) for v in quads]),
        NameObject("/C"): ArrayObject([FloatObject(v) for v in color]),
        NameObject("/F"): NumberObject(4),
        NameObject("/Contents"): TextStringObject(""),
    })
    try:  # explicit appearance so every viewer draws it the same way
        ap = DecodedStreamObject()
        ap.set_data(_ap_ops(kind, rects, color))
        ap.update({
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/BBox"): ArrayObject([FloatObject(v) for v in box]),
            NameObject("/Resources"): DictionaryObject({
                NameObject("/ExtGState"): DictionaryObject({
                    NameObject("/GS"): DictionaryObject({NameObject("/BM"): NameObject("/Multiply")})})}),
        })
        ref = w._add_object(ap)
        ann[NameObject("/AP")] = DictionaryObject({NameObject("/N"): ref})
    except Exception:
        pass  # viewers generate a default appearance
    w.add_annotation(page_number=page_index, annotation=ann)
    with open(dst, "wb") as f:
        w.write(f)