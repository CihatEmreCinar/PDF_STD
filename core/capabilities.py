import importlib.metadata as md
import importlib.util
import os
import shutil

from core import ocr_engine
from core.office_convert import find_soffice

# label, pip dist, import name, required, purpose
LIBS = [
    ("PySide6", "PySide6", "PySide6", True, "GUI"),
    ("pypdf", "pypdf", "pypdf", True, "page operations, forms, encryption"),
    ("pypdfium2", "pypdfium2", "pypdfium2", True, "rendering, text search"),
    ("Pillow", "Pillow", "PIL", True, "images"),
    ("ReportLab", "reportlab", "reportlab", True, "overlays, text/images to PDF"),
    ("cryptography", "cryptography", "cryptography", True, "AES-256, certificates"),
    ("pikepdf", "pikepdf", "pikepdf", False, "structural optimization (optional, MPL-2.0)"),
    ("OCRmyPDF", "ocrmypdf", "ocrmypdf", False, "OCR (MPL-2.0; Ghostscript has separate terms)"),
    ("pyHanko", "pyHanko", "pyhanko", False, "digital signatures"),
    ("pdf2docx", "pdf2docx", "pdf2docx", False, "PDF to DOCX (PyMuPDF AGPL/commercial license required)"),
    ("pdfplumber", "pdfplumber", "pdfplumber", False, "PDF tables to Excel (MIT)"),
    ("openpyxl", "openpyxl", "openpyxl", False, "Excel workbook creation (MIT)"),
    ("python-pptx", "python-pptx", "pptx", False, "PowerPoint creation (MIT)"),
    ("img2pdf", "img2pdf", "img2pdf", False, "Lossless image-to-PDF (LGPL-3.0)"),
    ("docx2pdf", "docx2pdf", "docx2pdf", False, "DOCX fallback (requires Microsoft Word)"),
]


def _ver(dist):
    try:
        return md.version(dist)
    except Exception:
        return "?"


def report_text() -> str:
    lines = ["Python libraries"]
    for label, dist, mod, req, why in LIBS:
        ok = importlib.util.find_spec(mod) is not None
        tail = "" if ok else f"   ->  pip install {dist}"
        lines.append(f"  [{'OK' if ok else '--'}] {label} {_ver(dist) if ok else ''} - {why}{tail}")
    lines += ["", "External programs"]
    soffice = find_soffice()
    lines.append(f"  [{'OK' if soffice else '--'}] LibreOffice - {soffice or 'not found; install LibreOffice'}")
    word = shutil.which("WINWORD.EXE") or shutil.which("winword")
    if not word:
        for candidate in (
            r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE",
            r"C:\Program Files (x86)\Microsoft Office\root\Office16\WINWORD.EXE",
        ):
            if os.path.isfile(candidate):
                word = candidate
                break
    lines.append(f"  [{'OK' if word else '--'}] Microsoft Word - "
                 f"{word or 'not found; required only by the optional DOCX fallback'}")
    ocr_module = importlib.util.find_spec("ocrmypdf") is not None
    g = ocr_engine.find_ghostscript()
    pdfa_ready = ocr_module and bool(g)
    lines.append(
        f"  [{'OK' if pdfa_ready else '--'}] PDF/A runtime - "
        "OCRmyPDF + Ghostscript (optional; review Ghostscript AGPL/commercial terms)"
    )
    lines += ["", "OCR runtime"]
    t = ocr_engine.find_tesseract()
    lines.append(f"  [{'OK' if t else '--'}] Tesseract - {t or 'not found'}")
    if t:
        langs = ocr_engine.languages()
        for code, name in (("tur", "Turkish"), ("eng", "English")):
            lines.append(f"        [{'OK' if code in langs else '--'}] {name} language data ({code})")
    lines.append(f"  [{'OK' if g else '--'}] Ghostscript - {g or 'not found (OCRmyPDF may need it on Windows)'}")
    return "\n".join(lines)