import os
import subprocess
import sys
import tempfile
import time

from PIL import ImageOps
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from pypdf import PdfReader, PdfWriter, Transformation

from core.page_manager import _open_reader
from core.pdf_renderer import PdfRenderer


def _validate_pdf(path):
    reader = PdfReader(path, strict=True)
    if reader.is_encrypted:
        raise ValueError("The generated PDF is unexpectedly encrypted.")
    if not reader.pages:
        raise ValueError("The generated PDF contains no pages.")


def _write(writer, dst):
    with open(dst, "wb") as stream:
        writer.write(stream)
    _validate_pdf(dst)


def to_grayscale(src, dst, dpi=150, password=None, cancel=None, progress=None):
    """Create a grayscale, rasterized copy page by page."""
    renderer = PdfRenderer(src, password)
    try:
        c = canvas.Canvas(dst)
        try:
            for index in range(len(renderer)):
                if cancel and cancel.is_set():
                    raise InterruptedError("Cancelled")
                width, height = renderer.page_size(index)
                image = ImageOps.grayscale(renderer.render(index, int(dpi) / 72))
                c.setPageSize((width, height))
                c.drawImage(ImageReader(image), 0, 0, width, height)
                c.showPage()
                if progress:
                    progress(index + 1, len(renderer))
        finally:
            c.save()
        _validate_pdf(dst)
        return dst
    finally:
        renderer.close()


def sanitize(src, dst, password=None):
    """Remove document metadata, active content, attachments and page annotations."""
    reader = _open_reader(src, password)
    writer = PdfWriter(clone_from=reader)
    root = writer._root_object
    for key in ("/OpenAction", "/AA", "/Names", "/AcroForm", "/Collection",
                "/Perms", "/Metadata", "/Outlines"):
        root.pop(key, None)
    for page in writer.pages:
        page.pop("/Annots", None)
        page.pop("/AA", None)
        page.pop("/Metadata", None)
    if writer._info:
        writer._info.get_object().clear()
    _write(writer, dst)
    return dst


def remove_blank_pages(src, dst, password=None, cancel=None, progress=None,
                       dark_pixel_threshold=0.0015):
    """Remove pages whose rendered content is effectively white."""
    reader = _open_reader(src, password)
    renderer = PdfRenderer(src, password)
    try:
        blank = set()
        total = len(reader.pages)
        for index in range(total):
            if cancel and cancel.is_set():
                raise InterruptedError("Cancelled")
            if not renderer.text(index).strip():
                image = renderer.render(index, 0.5).convert("L")
                histogram = image.histogram()
                dark_pixels = sum(histogram[:245])
                if dark_pixels / max(1, image.width * image.height) <= dark_pixel_threshold:
                    blank.add(index)
            if progress:
                progress(index + 1, total)
        if len(blank) == total:
            raise ValueError("Every page appears blank; no output was created.")
        writer = PdfWriter()
        for index, page in enumerate(reader.pages):
            if index not in blank:
                writer.add_page(page)
        _write(writer, dst)
        return len(blank)
    finally:
        renderer.close()


def n_up(src, dst, pages_per_sheet=2, password=None, cancel=None, progress=None):
    """Place two or four original PDF pages on each larger PDF page."""
    if pages_per_sheet not in (2, 4):
        raise ValueError("N-up supports 2 or 4 pages per sheet.")
    reader = _open_reader(src, password)
    writer = PdfWriter()
    cols = 2 if pages_per_sheet == 4 else 1
    rows = 2 if pages_per_sheet == 4 else 2
    total = len(reader.pages)
    for start in range(0, total, pages_per_sheet):
        if cancel and cancel.is_set():
            raise InterruptedError("Cancelled")
        group = reader.pages[start:start + pages_per_sheet]
        widths = [float(page.mediabox.width) for page in group]
        heights = [float(page.mediabox.height) for page in group]
        cell_w, cell_h = max(widths), max(heights)
        output = writer.add_blank_page(width=cell_w * cols, height=cell_h * rows)
        for offset, page in enumerate(group):
            row, col = divmod(offset, cols)
            scale = min(cell_w / float(page.mediabox.width), cell_h / float(page.mediabox.height))
            x = col * cell_w + (cell_w - float(page.mediabox.width) * scale) / 2
            y = (rows - row - 1) * cell_h + (cell_h - float(page.mediabox.height) * scale) / 2
            output.merge_transformed_page(page, Transformation().scale(scale).translate(x, y))
        if progress:
            progress(min(start + len(group), total), total)
    _write(writer, dst)
    return dst


def to_pdfa(src, dst, cancel=None, timeout=600):
    """Run optional OCRmyPDF's PDF/A conversion through a private temporary output."""
    try:
        import ocrmypdf
    except ImportError:
        raise RuntimeError("OCRmyPDF is missing. Install it with `pip install ocrmypdf`.") from None
    del ocrmypdf
    with tempfile.TemporaryDirectory(prefix="pdfstudio_pdfa_") as folder:
        temp_output = os.path.join(folder, "converted.pdf")
        command = [sys.executable, "-m", "ocrmypdf", "--output-type", "pdfa", "--skip-text",
                   "--jobs", "1", src, temp_output]
        log_path = os.path.join(folder, "ocrmypdf.log")
        with open(log_path, "w", encoding="utf-8") as log:
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, shell=False)
            deadline = time.monotonic() + timeout
            while process.poll() is None:
                if cancel and cancel.is_set():
                    process.kill()
                    process.wait()
                    raise InterruptedError("Cancelled")
                if time.monotonic() >= deadline:
                    process.kill()
                    process.wait()
                    with open(log_path, "r", encoding="utf-8", errors="replace") as stream:
                        output = stream.read()[-3000:]
                    raise TimeoutError(f"PDF/A conversion exceeded the {timeout}-second time limit.\n{output}")
                time.sleep(0.1)
            if process.returncode:
                with open(log_path, "r", encoding="utf-8", errors="replace") as stream:
                    output = stream.read()[-3000:]
                raise RuntimeError(f"OCRmyPDF failed (exit {process.returncode}):\n{output}")
            if cancel and cancel.is_set():
                raise InterruptedError("Cancelled")
            _validate_pdf(temp_output)
            os.replace(temp_output, dst)
    return dst
