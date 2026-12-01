from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QVBoxLayout


class PropertiesDialog(QDialog):
    def __init__(self, info, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Document Properties")
        self.resize(480, 340)
        form = QFormLayout()
        self.title, self.author = QLineEdit(info["title"]), QLineEdit(info["author"])
        self.subject, self.keywords = QLineEdit(info["subject"]), QLineEdit(info["keywords"])
        form.addRow("Title", self.title)
        form.addRow("Author", self.author)
        form.addRow("Subject", self.subject)
        form.addRow("Keywords", self.keywords)
        size = info["size"]
        form.addRow("Pages", QLabel(str(info["pages"])))
        form.addRow("PDF version", QLabel(info["pdf_version"]))
        form.addRow("Size", QLabel(f"{size / 1024:.0f} KB" if size < 1048576 else f"{size / 1048576:.2f} MB"))
        form.addRow("Created with", QLabel(info["creator"] or "-"))
        form.addRow("Producer", QLabel(info["producer"] or "-"))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(bb)

    def values(self):
        return {"title": self.title.text(), "author": self.author.text(),
                "subject": self.subject.text(), "keywords": self.keywords.text()}