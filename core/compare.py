import difflib
import os

from PIL import Image, ImageChops

from core.page_manager import unique_path
from core.pdf_renderer import PdfRenderer


def _diff_mask(ia, ib):
    if ib.size != ia.size:
        ib = ib.resize(ia.size)
    return ImageChops.difference(ia, ib).convert("L").point(lambda p: 255 if p > 32 else 0)


def compare_pdfs(path_a, path_b, max_lines=60) -> str:
    a, b = PdfRenderer(path_a), PdfRenderer(path_b)
    try:
        na, nb = len(a), len(b)
        out = [f"A: {path_a}  ({na} pages)", f"B: {path_b}  ({nb} pages)", ""]
        if na != nb:
            out.append(f"Page count differs ({na} vs {nb}). Comparing the first {min(na, nb)} pages.\n")
        same = True
        for i in range(min(na, nb)):
            ta = [l.strip() for l in a.text(i).splitlines() if l.strip()]
            tb = [l.strip() for l in b.text(i).splitlines() if l.strip()]
            diff = [l for l in difflib.unified_diff(ta, tb, "A", "B", lineterm="", n=0)
                    if not l.startswith(("---", "+++", "@@"))]
            ia, ib = a.render(i, 0.5).convert("RGB"), b.render(i, 0.5).convert("RGB")
            pct = _diff_mask(ia, ib).histogram()[255] * 100 / (ia.width * ia.height)
            if not diff and pct < 0.05:
                continue
            same = False
            out.append(f"Page {i + 1}: visual difference {pct:.2f}%  |  text lines changed: {len(diff)}")
            out += ["    " + l[:160] for l in diff[:max_lines]]
            if len(diff) > max_lines:
                out.append(f"    ... {len(diff) - max_lines} more")
        if same:
            out.append("No differences found.")
        return "\n".join(out)
    finally:
        a.close()
        b.close()


def diff_images(path_a, path_b, out_dir, dpi=100):
    """Save a PNG per differing page: document A faded, changed pixels in red."""
    a, b = PdfRenderer(path_a), PdfRenderer(path_b)
    files = []
    try:
        for i in range(min(len(a), len(b))):
            ia, ib = a.render(i, dpi / 72).convert("RGB"), b.render(i, dpi / 72).convert("RGB")
            mask = _diff_mask(ia, ib)
            if mask.histogram()[255] * 100 / (ia.width * ia.height) < 0.05:
                continue
            faded = Image.blend(ia, Image.new("RGB", ia.size, (255, 255, 255)), 0.55)
            out = Image.composite(Image.new("RGB", ia.size, (255, 0, 0)), faded, mask)
            path = unique_path(os.path.join(out_dir, f"diff_page_{i + 1}.png"))
            out.save(path, "PNG")
            files.append(path)
        return files
    finally:
        a.close()
        b.close()