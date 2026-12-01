import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap


def resource_path(relative_path):
    root = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, relative_path)


def application_icon():
    return QIcon(resource_path(os.path.join("assets", "pdf-studio.ico")))


def application_logo(size=32):
    pixmap = QPixmap(resource_path(os.path.join("assets", "pdf-studio.png")))
    if pixmap.isNull():
        return QPixmap()
    return pixmap.scaled(
        size, size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
