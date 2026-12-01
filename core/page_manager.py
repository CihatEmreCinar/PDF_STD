import os

from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject


def _open_reader(path: str, password: str | None = None) -> PdfReader:
    r = PdfReader(path)
    if r.is_encrypted and not r.decrypt(password or ""):
        raise ValueError(f"{os.path.basename(path)} is password-protected or the password is incorrect.")
    if not r.pages:
        raise ValueError(f"{os.path.basename(path)} contains no pages.")
    return r


def _save(writer: PdfWriter, dst: str):
    tmp = dst + ".tmp"
    try:
        with open(tmp, "wb") as stream:
            writer.write(stream)
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def unique_path(path: str) -> str:
    base, ext = os.path.splitext(path)
    cand, k = path, 2
    while os.path.exists(cand):
        cand = f"{base} ({k}){ext}"
        k += 1
    return cand


def parse_ranges(text: str, total: int) -> list[list[int]]:
    """'1-3,5,8-' -> [[0,1,2],[4],[7..total-1]] (0-based). Blank -> all pages as one group."""
    if not text.strip():
        return [list(range(total))]
    groups = []
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            if "-" in part:
                a, b = (s.strip() for s in part.split("-", 1))
                a = int(a) if a else 1
                b = int(b) if b else total
            else:
                a = b = int(part)
        except ValueError:
            raise ValueError(f"Invalid range: '{part}'") from None
        if not (1 <= a <= b <= total):
            raise ValueError(f"Range '{part}' is outside 1-{total}.")
        groups.append(list(range(a - 1, b)))
    if not groups:
        raise ValueError("No pages specified.")
    return groups


def page_count(path: str) -> int:
    return len(_open_reader(path).pages)


# ---- operations that produce a new document (src -> dst) ----

def delete_pages(src, dst, indices):
    r = _open_reader(src)
    drop = set(indices)
    if len(drop) >= len(r.pages):
        raise ValueError("Cannot delete all pages.")
    w = PdfWriter()
    for i, p in enumerate(r.pages):
        if i not in drop:
            w.add_page(p)
    _save(w, dst)


def reorder_pages(src, dst, order):
    r = _open_reader(src)
    if sorted(order) != list(range(len(r.pages))):
        raise ValueError("Invalid page order.")
    w = PdfWriter()
    for i in order:
        w.add_page(r.pages[i])
    _save(w, dst)


def duplicate_pages(src, dst, indices):
    a, b = _open_reader(src), _open_reader(src)  # 2nd reader supplies the copies
    sel = set(indices)
    w = PdfWriter()
    for i in range(len(a.pages)):
        w.add_page(a.pages[i])
        if i in sel:
            w.add_page(b.pages[i])
    _save(w, dst)


def insert_pdf(src, dst, other, other_indices, at):
    """Insert pages of `other` so they start at position `at` (0 = beginning, n = end)."""
    a, b = _open_reader(src), _open_reader(other)
    ins = list(dict.fromkeys(other_indices))
    n = len(a.pages)
    w = PdfWriter()
    for i in range(n):
        if i == at:
            for j in ins:
                w.add_page(b.pages[j])
        w.add_page(a.pages[i])
    if at >= n:
        for j in ins:
            w.add_page(b.pages[j])
    _save(w, dst)


def rotate_pages(src, dst, indices, angle):
    if angle % 90:
        raise ValueError("Angle must be a multiple of 90.")
    w = PdfWriter(clone_from=_open_reader(src))
    for i in set(indices):
        w.pages[i].rotate(angle % 360)
    _save(w, dst)


def _frac_to_box(page, frac):
    """frac = (l, t, r, b) as fractions of the DISPLAYED page (origin top-left)."""
    l, t, r, b = frac
    box = page.cropbox
    x0, y0, x1, y1 = float(box.left), float(box.bottom), float(box.right), float(box.top)
    w, h = x1 - x0, y1 - y0
    rot = int(page.rotation) % 360

    def to_ab(u, v):  # displayed -> unrotated fractions (a: along x, b: along y, origin bottom-left)
        if rot == 0:
            return u, 1 - v
        if rot == 90:
            return v, u
        if rot == 180:
            return 1 - u, v
        return 1 - v, 1 - u

    a1, b1 = to_ab(l, t)
    a2, b2 = to_ab(r, b)
    a_lo, a_hi = sorted((a1, a2))
    b_lo, b_hi = sorted((b1, b2))
    return RectangleObject((x0 + a_lo * w, y0 + b_lo * h, x0 + a_hi * w, y0 + b_hi * h))


def crop_pages(src, dst, indices, frac):
    l, t, r, b = frac
    if r - l < 0.02 or b - t < 0.02:
        raise ValueError("Crop area is too small.")
    w = PdfWriter(clone_from=_open_reader(src))
    for i in set(indices):
        page = w.pages[i]
        page.cropbox = _frac_to_box(page, frac)
    _save(w, dst)


# ---- operations that write new files elsewhere ----

def extract_pages(src, dst, indices):
    r = _open_reader(src)
    w = PdfWriter()
    for i in dict.fromkeys(sorted(indices)):
        w.add_page(r.pages[i])
    _save(w, dst)


def merge_pdfs(paths, dst, page_ranges=None, passwords=None, bookmarks=True,
               cancel=None, progress=None, bookmark_titles=None):
    """Merge selected page ranges and optionally add one outline entry per source file."""
    if not paths or len(paths) < 2:
        raise ValueError("Select at least two PDF files.")
    if _norm_path(dst) in {_norm_path(path) for path in paths} or os.path.exists(dst):
        dst = unique_path(dst)
    w = PdfWriter()
    page_ranges = page_ranges or [""] * len(paths)
    passwords = passwords or [None] * len(paths)
    bookmark_titles = bookmark_titles or [os.path.basename(path) for path in paths]
    if len(page_ranges) != len(paths) or len(passwords) != len(paths):
        raise ValueError("Each input PDF must have one range and password entry.")
    if len(bookmark_titles) != len(paths):
        raise ValueError("Each input PDF must have one bookmark title.")
    inputs = []
    total_pages = 0
    for path, page_range, password in zip(paths, page_ranges, passwords):
        reader = _open_reader(path, password)
        indices = [i for group in parse_ranges(page_range, len(reader.pages)) for i in group]
        total_pages += len(indices)
        inputs.append((path, reader, indices))
    completed = 0
    for (path, reader, indices), title in zip(inputs, bookmark_titles):
        start = len(w.pages)
        for index in indices:
            if cancel and cancel.is_set():
                raise InterruptedError("Cancelled")
            w.add_page(reader.pages[index])
            completed += 1
            if progress:
                progress(completed, total_pages)
        if bookmarks and indices:
            w.add_outline_item(title, start)
    _save(w, dst)
    check = PdfReader(dst, strict=True)
    if check.is_encrypted or not check.pages:
        raise ValueError("The merged PDF failed validation.")
    return dst


def _norm_path(path):
    return os.path.normcase(os.path.abspath(path))


def split_pdf(src, out_dir, groups, base):
    r = _open_reader(src)
    out = []
    for g in groups:
        w = PdfWriter()
        for i in g:
            w.add_page(r.pages[i])
        name = f"{base}_p{g[0] + 1}.pdf" if len(g) == 1 else f"{base}_p{g[0] + 1}-{g[-1] + 1}.pdf"
        path = unique_path(os.path.join(out_dir, name))
        _save(w, path)
        out.append(path)
    return out