import os
import sys

os.environ["FLUENT_BLUE_QT_BINDING"] = "PySide6"

from PySide6.QtWidgets import QApplication

from app.brand import application_icon
from app.find_window import FindWindow
from app.theme import configure_theme


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("PDF Studio")
    app.setWindowIcon(application_icon())
    app.setStyle("Fusion")
    configure_theme(app)
    win = FindWindow()
    win.show()
    if len(sys.argv) > 1:
        win.open_path(sys.argv[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
