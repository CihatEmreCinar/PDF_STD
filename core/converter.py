import os
import zipfile

from PIL import Image
from reportlab.pdfgen import canvas

from core.page_manager import unique_path
from core.pdf_editor import get_font, wrap_text
from core.pdf_renderer import PdfRenderer

A4 = (595.28, 841.89)


def export_pages(renderer, indices, out_dir, fmt="png", dpi=150, base="page", zip_output=False,
                 cancel=None, progress=None):
    """Render pages as PNG, JPEG, WEBP or TIFF, optionally as one ZIP."""
    formats = {"png": ("PNG", "png"), "jpg": ("JPEG", "jpg"), "jpeg": ("JPEG", "jpg"),
               "webp": ("WEBP", "webp"), "tif": ("TIFF", "tiff"), "tiff": ("TIFF", "tiff")}
    key = fmt.lower()
    if key not in formats:
        raise ValueError(f"Unsupported image format: {fmt}")
    image_format, ext = formats[key]
    archive_path = unique_path(os.path.join(out_dir, f"{base}_images.zip")) if zip_output else None
    archive = zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) if archive_path else None
    scale = dpi / 72
    out = []
    try:
        for position, i in enumerate(indices):
            if cancel and cancel.is_set():
                raise InterruptedError("Cancelled")
            img = renderer.render(i, scale)
            if image_format == "JPEG" or img.mode in ("RGBA", "LA"):
                rgba = img.convert("RGBA")
                background = Image.new("RGB", rgba.size, "white")
                background.paste(rgba, mask=rgba.getchannel("A"))
                img = background
            name = f"{base}_p{i + 1}.{ext}"
            if archive:
                import io
                buffer = io.BytesIO()
                options = {"quality": 92} if image_format in ("JPEG", "WEBP") else {}
                img.save(buffer, image_format, **options)
                archive.writestr(name, buffer.getvalue())
            else:
                path = unique_path(os.path.join(out_dir, name))
                options = {"quality": 92} if image_format in ("JPEG", "WEBP") else {}
                img.save(path, image_format, **options)
                out.append(path)
            if progress:
                progress(position + 1, len(indices))
    except Exception:
        if archive:
            archive.close()
        if archive_path and os.path.exists(archive_path):
            os.remove(archive_path)
        for path in out:
            if os.path.exists(path):
                os.remove(path)
        raise
    finally:
        if archive:
            archive.close()
    if archive_path:
        return [archive_path]
    return out


def extract_text(renderer, indices, dst) -> int:
    """Write page text to a UTF-8 file. Returns the number of non-blank characters found."""
    parts, total = [], 0
    for i in indices:
        t = renderer.text(i).replace("\r\n", "\n").replace("\r", "\n")
        total += len(t.strip())
        parts.append(f"--- Page {i + 1} ---\n{t}")
    with open(dst, "w", encoding="utf-8") as f:
        f.write("\n\n".join(parts))
    return total


def extract_document(src, dst, fmt="TXT", page_range="", password=None, cancel=None, progress=None):
    """Extract selected-page text as UTF-8 TXT, HTML or Markdown."""
    from core.page_manager import parse_ranges

    renderer = PdfRenderer(src, password)
    try:
        indices = list(dict.fromkeys(i for group in parse_ranges(page_range, len(renderer)) for i in group))
        parts = []
        total = len(indices)
        for position, index in enumerate(indices):
            if cancel and cancel.is_set():
                raise InterruptedError("Cancelled")
            text = renderer.text(index).replace("\r\n", "\n").replace("\r", "\n")
            if fmt == "Markdown":
                parts.append(f"## Sayfa {index + 1}\n\n{text}")
            elif fmt == "HTML":
                from html import escape
                parts.append(f"<section><h2>Sayfa {index + 1}</h2><pre>{escape(text)}</pre></section>")
            else:
                parts.append(f"--- Page {index + 1} ---\n{text}")
            if progress:
                progress(position + 1, total)
        if fmt == "HTML":
            content = ("<!doctype html><html lang=\"tr\"><meta charset=\"utf-8\"><body>"
                       + "\n".join(parts) + "</body></html>")
        elif fmt == "Markdown":
            content = "\n\n".join(parts)
        else:
            content = "\n\n".join(parts)
        with open(dst, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
        return sum(len(part.strip()) for part in parts)
    finally:
        renderer.close()


def images_to_pdf(paths, dst, page_size="A4", margin_mm=10, fit_mode="Fit"):
    """Compatibility wrapper for the shared image-to-PDF conversion engine."""
    from core.convert_images import images_to_pdf as convert_images

    return convert_images(paths, dst, page_size, margin_mm, fit_mode)


def _validate_pdf(path):
    from pypdf import PdfReader

    reader = PdfReader(path, strict=True)
    if reader.is_encrypted or not reader.pages:
        raise ValueError("The generated PDF is encrypted or contains no pages.")


def txt_to_pdf(src, dst):
    data = open(src, "rb").read()
    text = ""
    for enc in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    f, size, lead, margin = get_font(), 11, 15, 56
    pw, ph = A4
    c = canvas.Canvas(dst, pagesize=A4)
    c.setFont(f, size)
    y = ph - margin
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ").split("\n"):
        for line in wrap_text(raw, f, size, pw - 2 * margin):
            if y < margin:
                c.showPage()
                c.setFont(f, size)
                y = ph - margin
            c.drawString(margin, y, line)
            y -= lead
    c.save()