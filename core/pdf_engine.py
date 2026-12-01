import os
import shutil

from pypdf import PdfReader, PdfWriter


def make_working_copy(src: str, dst: str, password: str | None = None) -> bool:
    """Copy src to dst. Encrypted PDFs are decrypted into the copy. Returns True if decrypted."""
    try:
        reader = PdfReader(src)
        encrypted = reader.is_encrypted
    except Exception:
        shutil.copyfile(src, dst)
        return False
    if not encrypted:
        shutil.copyfile(src, dst)
        return False
    if not reader.decrypt(password or ""):
        raise ValueError("Could not decrypt the PDF.")
    writer = PdfWriter(clone_from=reader)
    with open(dst, "wb") as f:
        writer.write(f)
    return True


def save_copy(src: str, dst: str):
    """Write src to dst via a temp file, so a failed write never damages an existing dst."""
    tmp = dst + ".tmp"
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass