import os

from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import (ArrayObject, BooleanObject, DecodedStreamObject, DictionaryObject, FloatObject,
                           NameObject, NumberObject, TextStringObject)

from core.page_manager import _frac_to_box
from core.textedit import frac_to_user, geometry


def _write(w, dst):
    with open(dst, "wb") as f:
        w.write(f)


def add_blank_page(src, dst, after_index):
    r = PdfReader(src)
    ref = r.pages[after_index]
    w = PdfWriter(clone_from=r)
    w.insert_blank_page(width=float(ref.mediabox.width), height=float(ref.mediabox.height),
                        index=after_index + 1)
    _write(w, dst)


def reverse_pages(src, dst):
    r = PdfReader(src)
    w = PdfWriter()
    for p in reversed(r.pages):
        w.add_page(p)
    _write(w, dst)


def get_info(path):
    r = PdfReader(path)
    m = r.metadata or {}

    def g(k):
        v = m.get(k)
        return str(v) if v else ""

    return {"pages": len(r.pages), "title": g("/Title"), "author": g("/Author"), "subject": g("/Subject"),
            "keywords": g("/Keywords"), "creator": g("/Creator"), "producer": g("/Producer"),
            "pdf_version": str(r.pdf_header).replace("%PDF-", ""), "size": os.path.getsize(path)}


def set_metadata(src, dst, meta):
    w = PdfWriter(clone_from=PdfReader(src))
    w.add_metadata({"/Title": meta["title"], "/Author": meta["author"], "/Subject": meta["subject"],
                    "/Keywords": meta["keywords"]})
    _write(w, dst)


def add_bookmark(src, dst, title, page_index):
    w = PdfWriter(clone_from=PdfReader(src))
    w.add_outline_item(title, page_index)
    _write(w, dst)


def clear_bookmarks(src, dst):
    w = PdfWriter(clone_from=PdfReader(src))
    key = NameObject("/Outlines")
    if key not in w._root_object:
        raise ValueError("The document has no bookmarks.")
    del w._root_object[key]
    _write(w, dst)


def add_link(src, dst, page_index, frac_rect, url=None, target=None):
    w = PdfWriter(clone_from=PdfReader(src))
    page = w.pages[page_index]
    box = _frac_to_box(page, frac_rect)
    rect = (float(box.left), float(box.bottom), float(box.right), float(box.top))
    ann = Link(rect=rect, url=url) if url else Link(rect=rect, target_page_index=target)
    w.add_annotation(page_number=page_index, annotation=ann)
    _write(w, dst)


def add_ink(src, dst, page_index, pts, color, width=2.0):
    """Real Ink annotation (with appearance) from a freehand path of display fractions."""
    if len(pts) > 400:
        step = len(pts) // 400 + 1
        pts = pts[::step] + [pts[-1]]
    g = geometry(src, page_index)
    user = [frac_to_user(g, u, v) for u, v in pts]
    xs, ys = [p[0] for p in user], [p[1] for p in user]
    pad = width + 1
    box = [min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad]
    ops = [f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG {width:.2f} w 1 J 1 j",
           f"{user[0][0]:.2f} {user[0][1]:.2f} m"]
    ops += [f"{x:.2f} {y:.2f} l" for x, y in user[1:]]
    ops.append("S")
    w = PdfWriter(clone_from=PdfReader(src))
    ann = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Ink"),
        NameObject("/Rect"): ArrayObject([FloatObject(v) for v in box]),
        NameObject("/InkList"): ArrayObject([ArrayObject([FloatObject(c) for p in user for c in p])]),
        NameObject("/C"): ArrayObject([FloatObject(v) for v in color]),
        NameObject("/BS"): DictionaryObject({NameObject("/W"): FloatObject(width)}),
        NameObject("/F"): NumberObject(4),
    })
    try:
        ap = DecodedStreamObject()
        ap.set_data("\n".join(ops).encode())
        ap.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
                   NameObject("/BBox"): ArrayObject([FloatObject(v) for v in box])})
        ann[NameObject("/AP")] = DictionaryObject({NameObject("/N"): w._add_object(ap)})
    except Exception:
        pass
    w.add_annotation(page_number=page_index, annotation=ann)
    _write(w, dst)


def add_form_field(src, dst, page_index, frac_rect, kind, name):
    """Create an AcroForm text field ('text') or checkbox ('check')."""
    r = PdfReader(src)
    existing = set((r.get_fields() or {}).keys())
    base, k, unique = name or "Field", 1, name or "Field"
    while unique in existing:
        k += 1
        unique = f"{base}{k}"
    w = PdfWriter(clone_from=r)
    page = w.pages[page_index]
    box = _frac_to_box(page, frac_rect)
    rect = ArrayObject([FloatObject(float(v)) for v in (box.left, box.bottom, box.right, box.top)])
    field = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/FT"): NameObject("/Tx" if kind == "text" else "/Btn"),
        NameObject("/T"): TextStringObject(unique), NameObject("/Rect"): rect, NameObject("/F"): NumberObject(4),
        NameObject("/P"): page.indirect_reference,
        NameObject("/MK"): DictionaryObject({
            NameObject("/BC"): ArrayObject([FloatObject(0.0)] * 3),
            NameObject("/BG"): ArrayObject([FloatObject(1.0)] * 3)}),
    })
    if kind == "text":
        field[NameObject("/DA")] = TextStringObject("/Helv 0 Tf 0 g")
        field[NameObject("/V")] = TextStringObject("")
    else:
        field[NameObject("/V")] = NameObject("/Off")
        field[NameObject("/AS")] = NameObject("/Off")
        field[NameObject("/MK")][NameObject("/CA")] = TextStringObject("4")
    ref = w._add_object(field)

    annots = page.get("/Annots")
    if annots is None:
        page[NameObject("/Annots")] = ArrayObject()
        annots = page["/Annots"]
    annots.append(ref)

    root = w._root_object
    if "/AcroForm" not in root:
        root[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject()})
    acro = root["/AcroForm"]
    if "/Fields" not in acro:
        acro[NameObject("/Fields")] = ArrayObject()
    acro["/Fields"].append(ref)
    if "/DR" not in acro:
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica"),
                                 NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
        acro[NameObject("/DR")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/Helv"): w._add_object(font)})})
    if "/DA" not in acro:
        acro[NameObject("/DA")] = TextStringObject("/Helv 0 Tf 0 g")
    acro[NameObject("/NeedAppearances")] = BooleanObject(True)
    _write(w, dst)