from PySide6.QtGui import QImage, QPixmap


def pil_to_qimage(img) -> QImage:
    img = img.convert("RGBA")
    w, h = img.size
    return QImage(img.tobytes("raw", "RGBA"), w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()


def pil_to_pixmap(img) -> QPixmap:
    return QPixmap.fromImage(pil_to_qimage(img))