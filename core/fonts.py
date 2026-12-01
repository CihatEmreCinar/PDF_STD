import os
import re

_WIN = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
_DIRS = [_WIN, "/usr/share/fonts/truetype/dejavu", "/Library/Fonts", "/System/Library/Fonts/Supplemental"]

# family -> (regular, bold, italic, bold-italic)
_FAMILIES = {
    "Arial": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    "Times New Roman": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"),
    "Courier New": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf"),
    "Calibri": ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"),
    "Verdana": ("verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf"),
    "Tahoma": ("tahoma.ttf", "tahomabd.ttf", None, None),
    "Georgia": ("georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf"),
    "Segoe UI": ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
    "Trebuchet MS": ("trebuc.ttf", "trebucbd.ttf", "trebucit.ttf", "trebucbi.ttf"),
    "Consolas": ("consola.ttf", "consolab.ttf", "consolai.ttf", "consolaz.ttf"),
    "DejaVu Sans": ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf",
                    "DejaVuSans-BoldOblique.ttf"),
}

_KEYWORDS = [("times", "Times New Roman"), ("georgia", "Georgia"), ("cour", "Courier New"),
             ("consol", "Consolas"), ("calibri", "Calibri"), ("verdana", "Verdana"), ("tahoma", "Tahoma"),
             ("segoe", "Segoe UI"), ("trebuc", "Trebuchet MS"), ("arial", "Arial"), ("helvet", "Arial"),
             ("cambria", "Times New Roman")]


def _find(fn):
    if not fn:
        return None
    for d in _DIRS:
        p = os.path.join(d, fn)
        if os.path.exists(p):
            return p
    return None


def families() -> list[str]:
    out = [f for f, files in _FAMILIES.items() if _find(files[0])]
    return out or ["Arial"]


def default_family() -> str:
    return families()[0]


def path_for(family, bold=False, italic=False):
    """Path of the best matching installed TTF, or None (caller falls back to a default font)."""
    files = _FAMILIES.get(family) or _FAMILIES.get(default_family())
    if not files:
        return None
    idx = (1 if bold else 0) + (2 if italic else 0)
    for cand in (files[idx], files[1 if bold else 0], files[2 if italic else 0], files[0]):
        p = _find(cand)
        if p:
            return p
    return None


def guess_family(pdf_font_name: str) -> str:
    n = re.sub(r"^[a-z]{6}\+", "", (pdf_font_name or "").lower())
    avail = families()
    for key, fam in _KEYWORDS:
        if key in n and fam in avail:
            return fam
    return avail[0]


def style_flags(pdf_font_name: str, weight: int = 0):
    n = (pdf_font_name or "").lower()
    bold = any(k in n for k in ("bold", "black", "heavy", "semibold")) or weight >= 600
    italic = any(k in n for k in ("italic", "oblique"))
    return bold, italic