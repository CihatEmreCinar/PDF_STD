import glob
import importlib.util
import os
import shutil
import subprocess

_TESS_DEFAULTS = [r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                  r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"]


def find_tesseract():
    p = shutil.which("tesseract")
    if p:
        return p
    for c in _TESS_DEFAULTS:
        if os.path.exists(c):
            return c
    return None


def find_ghostscript():
    for n in ("gswin64c", "gswin32c", "gs"):
        p = shutil.which(n)
        if p:
            return p
    hits = sorted(glob.glob(r"C:\Program Files\gs\gs*\bin\gswin64c.exe"))
    return hits[-1] if hits else None


def ocrmypdf_installed() -> bool:
    return importlib.util.find_spec("ocrmypdf") is not None


def languages() -> set:
    t = find_tesseract()
    if not t:
        return set()
    try:
        r = subprocess.run([t, "--list-langs"], capture_output=True, text=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return set()
    lines = (r.stdout + "\n" + r.stderr).splitlines()
    return {l.strip() for l in lines if l.strip() and not l.lower().startswith("list of")}


def tessdata_dir() -> str:
    t = find_tesseract()
    return os.path.join(os.path.dirname(t), "tessdata") if t else ""


def problems() -> list[str]:
    out = []
    if not ocrmypdf_installed():
        out.append("OCRmyPDF is not installed.\n\n    pip install ocrmypdf")
    if not find_tesseract():
        out.append("Tesseract OCR was not found.\n\nInstall the 64-bit build (UB-Mannheim: "
                   "github.com/UB-Mannheim/tesseract/wiki) and tick Turkish under 'Additional language data'.")
    return out


def missing_language_help(missing) -> str:
    return (f"Tesseract language data missing: {', '.join(sorted(missing))}\n\n"
            "Re-run the Tesseract installer and tick the language under 'Additional language data', or copy "
            f"<code>.traineddata</code> files (github.com/tesseract-ocr/tessdata_fast) into:\n{tessdata_dir()}")


def build_args(src, dst, lang, force=False):
    return ["-m", "ocrmypdf", "-l", lang, "--deskew",
            "--force-ocr" if force else "--skip-text",
            "--output-type", "pdf", src, dst]


def extended_path(path: str) -> str:
    extra = [os.path.dirname(p) for p in (find_tesseract(), find_ghostscript()) if p]
    return os.pathsep.join(extra + [path]) if extra else path