import os
import shutil
import tempfile

from PIL import Image
from pypdf import PdfWriter

from core.page_manager import _open_reader

LEVELS = {"high": (85, None), "medium": (70, 2000), "low": (50, 1200)}
_QUALITY_ORDER = ("high", "medium", "low")


def _compress_once(src, dst, level, password=None, cancel=None, progress=None):
    quality, maxdim = LEVELS[level]
    writer = PdfWriter(clone_from=_open_reader(src, password))
    seen = set()
    total = len(writer.pages)
    for page_number, page in enumerate(writer.pages, start=1):
        if cancel and cancel.is_set():
            raise InterruptedError("Cancelled")
        page.compress_content_streams()
        for image in page.images:
            ref = getattr(image, "indirect_reference", None)
            if ref is not None:
                key = (ref.idnum, ref.generation)
                if key in seen:
                    continue
                seen.add(key)
            original = image.image
            if original.mode not in ("RGB", "L") or min(original.size) < 64:
                continue
            converted = original
            if maxdim and max(original.size) > maxdim:
                scale = maxdim / max(original.size)
                converted = original.resize(
                    (max(1, round(original.width * scale)), max(1, round(original.height * scale))),
                    Image.Resampling.LANCZOS)
            image.replace(converted, quality=quality)
        if progress:
            progress(page_number, total)
    writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    with open(dst, "wb") as stream:
        writer.write(stream)


def compress_pdf(src, dst, level="medium", target_mb=None, password=None, cancel=None, progress=None):
    """Create the smallest successful quality trial without saving non-beneficial output."""
    if level not in LEVELS:
        raise ValueError(f"Unknown compression preset: {level}")
    target_bytes = None if target_mb in (None, "") else float(target_mb) * 1024 * 1024
    if target_bytes is not None and target_bytes <= 0:
        raise ValueError("Target size must be greater than zero MB.")
    source_size = os.path.getsize(src)
    start = _QUALITY_ORDER.index(level)
    trials = _QUALITY_ORDER[start:]
    best = None
    with tempfile.TemporaryDirectory(prefix="pdfstudio_compress_") as folder:
        try:
            for attempt, candidate_level in enumerate(trials):
                if cancel and cancel.is_set():
                    raise InterruptedError("Cancelled")
                trial = os.path.join(folder, f"trial_{attempt}.pdf")
                _compress_once(src, trial, candidate_level, password, cancel, progress)
                from pypdf import PdfReader
                check = PdfReader(trial, strict=True)
                if check.is_encrypted or not check.pages:
                    raise ValueError("Compressed output failed PDF validation.")
                size = os.path.getsize(trial)
                if size < source_size and (best is None or size < best[0]):
                    if best:
                        os.remove(best[1])
                    retained = os.path.join(folder, "best.pdf")
                    shutil.copyfile(trial, retained)
                    best = (size, retained, candidate_level)
                if target_bytes is not None and size <= target_bytes and size < source_size:
                    break
            if best is None:
                raise ValueError("Compression did not reduce file size; no output was saved.")
            if cancel and cancel.is_set():
                raise InterruptedError("Cancelled")
            shutil.copyfile(best[1], dst)
        finally:
            if os.path.exists(dst):
                from pypdf import PdfReader
                check = PdfReader(dst, strict=True)
                if check.is_encrypted or not check.pages:
                    os.remove(dst)
                    raise ValueError("Compressed output failed PDF validation.")
    final_size = os.path.getsize(dst)
    return {"original_size": source_size, "size": final_size,
            "reduction_percent": round((1 - final_size / source_size) * 100, 1),
            "level": best[2], "target_met": target_bytes is None or final_size <= target_bytes}
