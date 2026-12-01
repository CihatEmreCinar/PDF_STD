import io
import os
import zipfile

from PIL import Image, ImageOps
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from core.page_manager import unique_path
from core.pdf_renderer import PdfRenderer

_SUPPORTED_IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
_PAGE_SIZES = {"A4": A4, "Letter": letter}


def _validate_pdf(path):
    from pypdf import PdfReader

    reader = PdfReader(path, strict=True)
    if reader.is_encrypted:
        raise ValueError("The generated PDF is encrypted unexpectedly.")
    if not reader.pages:
        raise ValueError("The generated PDF contains no pages.")


def images_to_pdf(paths, dst, page_size="A4", margin_mm=10, fit_mode="Fit", cancel=None, progress=None):
    """Create a new PDF, applying EXIF orientation and preserving source aspect ratios."""
    if not paths:
        raise ValueError("Add at least one image.")
    original_size = page_size in ("Original size", "Orijinal boyut")
    image_size = page_size in ("Image size", "Görüntü boyutu")
    margin = max(0, float(margin_mm)) * 72 / 25.4
    if original_size and not margin and fit_mode == "Fit" and all(
            os.path.splitext(path)[1].lower() in (".jpg", ".jpeg", ".png") for path in paths):
        try:
            import img2pdf
        except ImportError:
            img2pdf = None
        if img2pdf:
            oriented = True
            for path in paths:
                if cancel and cancel.is_set():
                    raise InterruptedError("Cancelled")
                with Image.open(path) as image:
                    if image.getexif().get(274, 1) != 1:
                        oriented = False
                        break
            if oriented:
                data = img2pdf.convert(paths)
                with open(dst, "wb") as stream:
                    stream.write(data)
                _validate_pdf(dst)
                return dst
    c = canvas.Canvas(dst)
    try:
        for position, path in enumerate(paths):
            if cancel and cancel.is_set():
                raise InterruptedError("Cancelled")
            if os.path.splitext(path)[1].lower() not in _SUPPORTED_IMAGES:
                raise ValueError(f"Unsupported image format: {os.path.basename(path)}")
            with Image.open(path) as source:
                image = ImageOps.exif_transpose(source)
                image.load()
                width, height = image.size
                if width < 1 or height < 1:
                    raise ValueError(f"Invalid image dimensions: {os.path.basename(path)}")
                if original_size:
                    page_w, page_h = width * 72 / 96, height * 72 / 96
                else:
                    page_w, page_h = _PAGE_SIZES.get(page_size, A4)
                    if image_size:
                        page_w, page_h = width * 72 / 96, height * 72 / 96
                    elif height > width:
                        page_w, page_h = min(page_w, page_h), max(page_w, page_h)
                    else:
                        page_w, page_h = max(page_w, page_h), min(page_w, page_h)
                available_w, available_h = max(1, page_w - 2 * margin), max(1, page_h - 2 * margin)
                scale = (min(available_w / width, available_h / height) if fit_mode == "Fit"
                         else max(available_w / width, available_h / height))
                draw_w, draw_h = width * scale, height * scale
                c.setPageSize((page_w, page_h))
                c.drawImage(ImageReader(image), (page_w - draw_w) / 2, (page_h - draw_h) / 2,
                            draw_w, draw_h, preserveAspectRatio=True, mask="auto")
                c.showPage()
                if progress:
                    progress(position + 1, len(paths))
        c.save()
    except Exception:
        if os.path.isfile(dst):
            os.remove(dst)
        raise
    _validate_pdf(dst)
    return dst


def _page_indices(renderer, page_range):
    from core.page_manager import parse_ranges

    return list(dict.fromkeys(i for group in parse_ranges(page_range, len(renderer)) for i in group))


def _opaque(image):
    if image.mode in ("RGBA", "LA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, "white")
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def pdf_to_images(src, output_dir, fmt="PNG", dpi=150, page_range="", zip_output=False,
                  white_background=True, cancel=None, progress=None, password=None):
    """Render selected PDF pages to separate files or a single ZIP archive."""
    fmt = fmt.upper()
    formats = {"PNG": ("PNG", "png"), "JPEG": ("JPEG", "jpg"),
               "WEBP": ("WEBP", "webp"), "TIFF": ("TIFF", "tiff")}
    if fmt not in formats:
        raise ValueError(f"Unsupported image format: {fmt}")
    if int(dpi) not in (72, 150, 300, 600):
        raise ValueError("DPI must be 72, 150, 300 or 600.")
    renderer = PdfRenderer(src, password)
    try:
        indices = _page_indices(renderer, page_range)
        if not indices:
            raise ValueError("No pages selected.")
        name = os.path.splitext(os.path.basename(src))[0]
        paths = []
        archive_path = unique_path(os.path.join(output_dir, name + "_images.zip")) if zip_output else None
        archive = zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) if archive_path else None
        try:
            for position, page in enumerate(indices):
                if cancel and cancel.is_set():
                    raise InterruptedError("Cancelled")
                image = renderer.render(page, int(dpi) / 72)
                if fmt == "JPEG" or white_background:
                    image = _opaque(image)
                ext = formats[fmt][1]
                filename = f"{name}_p{page + 1}.{ext}"
                if archive:
                    buffer = io.BytesIO()
                    image.save(buffer, formats[fmt][0])
                    archive.writestr(filename, buffer.getvalue())
                else:
                    target = unique_path(os.path.join(output_dir, filename))
                    image.save(target, formats[fmt][0])
                    paths.append(target)
                if progress:
                    progress(position + 1, len(indices))
        finally:
            if archive:
                archive.close()
        return [archive_path] if archive_path else paths
    except Exception:
        if "archive_path" in locals() and archive_path and os.path.exists(archive_path):
            os.remove(archive_path)
        if "paths" in locals():
            for path in paths:
                if os.path.exists(path):
                    os.remove(path)
        raise
    finally:
        renderer.close()


def extract_embedded_images(src, output_dir, zip_output=False, cancel=None, progress=None, password=None):
    """Extract raster images stored in a PDF without rendering whole pages."""
    from pypdf import PdfReader

    reader = PdfReader(src, strict=True)
    if reader.is_encrypted and not reader.decrypt(password or ""):
        raise ValueError("The PDF is password-protected or the password is incorrect.")
    name = os.path.splitext(os.path.basename(src))[0]
    archive_path = unique_path(os.path.join(output_dir, name + "_embedded_images.zip")) if zip_output else None
    archive = zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) if archive_path else None
    outputs = []
    try:
        total = len(reader.pages)
        counter = 0
        for page_number, page in enumerate(reader.pages, start=1):
            if cancel and cancel.is_set():
                raise InterruptedError("Cancelled")
            for image in page.images:
                counter += 1
                ext = os.path.splitext(image.name)[1].lstrip(".").lower() or "bin"
                filename = f"{name}_p{page_number}_{counter}.{ext}"
                data = image.data
                if archive:
                    archive.writestr(filename, data)
                else:
                    target = unique_path(os.path.join(output_dir, filename))
                    with open(target, "wb") as stream:
                        stream.write(data)
                    outputs.append(target)
            if progress:
                progress(page_number, total)
        if not counter:
            raise ValueError("No embedded images were found in this PDF.")
        return [archive_path] if archive else outputs
    except Exception:
        if archive:
            archive.close()
        if archive_path and os.path.exists(archive_path):
            os.remove(archive_path)
        for path in outputs:
            if os.path.exists(path):
                os.remove(path)
        raise
    finally:
        if archive:
            archive.close()
