import os
import sys

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt
from PySide6.QtWidgets import (QApplication, QFileDialog, QInputDialog, QLineEdit, QMessageBox,
                               QProgressDialog)

from app.dialogs_ext import AnnotDialog, FormDialog, ReportDialog
from core import annotations as an
from core import capabilities, compare, forms, ocr_engine, security
from core.docx_export import pdf_to_docx


def _norm(p):
    return os.path.normcase(os.path.abspath(p))


class ExtActions:
    """Stage 4 actions built on ready-made libraries. Mixed into MainWindow."""

    def open_converter_hub(self):
        from app.converter_hub import ConverterHub

        dialog = ConverterHub(self)
        dialog.exec()

    def _pick_save(self, title, default, flt, ext):
        dst, _ = QFileDialog.getSaveFileName(self, title, default, flt)
        if not dst:
            return None
        if not dst.lower().endswith(ext):
            dst += ext
        if self.path and _norm(dst) == _norm(self.path):
            QMessageBox.warning(self, title, "Choose a file different from the original.")
            return None
        return dst

    def _base(self):
        return os.path.splitext(os.path.basename(self.path or "document"))[0]

    def _dir(self):
        return os.path.dirname(self.path or "")

    def _password_twice(self, title):
        pw, ok = QInputDialog.getText(self, title, "Password:", QLineEdit.EchoMode.Password)
        if not ok or not pw:
            return None
        pw2, ok = QInputDialog.getText(self, title, "Repeat password:", QLineEdit.EchoMode.Password)
        if not ok:
            return None
        if pw != pw2:
            QMessageBox.warning(self, title, "Passwords do not match.")
            return None
        return pw

    # ---------------- OCR (OCRmyPDF + Tesseract) ----------------
    def ocr_document(self):
        if not self.renderer:
            return
        prob = ocr_engine.problems()
        if prob:
            QMessageBox.warning(self, "OCR is not ready", "\n\n".join(prob))
            return
        n = len(self.renderer)
        blank = sum(1 for i in range(n) if len(self.renderer.text(i).strip()) < 10)
        info = (f"{blank} of {n} pages have no text layer (scanned)." if blank
                else "All pages already contain text.")
        names = ["Turkish + English", "Turkish", "English"]
        codes = ["tur+eng", "tur", "eng"]
        choice, ok = QInputDialog.getItem(self, "OCR", f"{info}\n\nLanguage:", names, 0, False)
        if not ok:
            return
        lang = codes[names.index(choice)]
        missing = set(lang.split("+")) - ocr_engine.languages()
        if missing:
            QMessageBox.warning(self, "OCR language data missing", ocr_engine.missing_language_help(missing))
            return
        modes = ["Only pages without text", "Force OCR on all pages (rasterizes existing text)"]
        mode, ok = QInputDialog.getItem(self, "OCR", "Mode:", modes, 0, False)
        if not ok:
            return
        dst = self._next_path()
        args = ocr_engine.build_args(self.hist[self.hi], dst, lang, force=modes.index(mode) == 1)
        self._run_ocr(args, dst)

    def _run_ocr(self, args, dst):
        proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PATH", ocr_engine.extended_path(env.value("PATH")))
        env.insert("PYTHONIOENCODING", "utf-8")
        proc.setProcessEnvironment(env)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        log = []
        proc.readyRead.connect(lambda: log.append(bytes(proc.readAll()).decode("utf-8", "replace")))

        dlg = QProgressDialog("Running OCR… this can take a while.", "Cancel", 0, 0, self)
        dlg.setWindowTitle("OCR")
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        state = {"cancelled": False}

        def cancel():
            state["cancelled"] = True
            proc.kill()

        dlg.canceled.connect(cancel)

        def finish():
            try:
                dlg.canceled.disconnect(cancel)
            except Exception:
                pass
            dlg.close()

        def done(code, _status):
            finish()
            tail = "".join(log)[-1500:]
            if state["cancelled"]:
                self._discard(dst)
                self.statusBar().showMessage("OCR cancelled", 4000)
            elif code == 0 and os.path.exists(dst):
                if self._commit(dst, "OCR complete - text is now searchable"):
                    return
            else:
                self._discard(dst)
                QMessageBox.critical(self, "OCR failed", f"Exit code {code}\n\n{tail}")

        def failed(err):
            if err == QProcess.ProcessError.FailedToStart:
                finish()
                self._discard(dst)
                QMessageBox.critical(self, "OCR failed", "Could not start Python/OCRmyPDF.")

        proc.finished.connect(done)
        proc.errorOccurred.connect(failed)
        self._ocr_proc = proc
        self._ocr_dlg = dlg
        proc.start(sys.executable, args)

    # ---------------- security ----------------
    def protect_document(self):
        pw = self._password_twice("Protect PDF")
        if not pw:
            return
        dst = self._pick_save("Save protected PDF", os.path.join(self._dir(), self._base() + "_protected.pdf"),
                              "PDF files (*.pdf)", ".pdf")
        if not dst:
            return
        try:
            security.protect(self.hist[self.hi], dst, pw)
        except Exception as e:
            QMessageBox.critical(self, "Protect failed", str(e))
            return
        self.statusBar().showMessage(f"Protected copy saved (AES-256): {dst}", 6000)

    def unlock_copy(self):
        if not self._decrypted:
            QMessageBox.information(self, "Remove password", "This document was not password-protected.")
            return
        self.save_as()

    def create_certificate(self):
        name, ok = QInputDialog.getText(self, "Create certificate", "Certificate owner name:")
        if not ok or not name.strip():
            return
        pw = self._password_twice("Certificate password")
        if not pw:
            return
        dst, _ = QFileDialog.getSaveFileName(self, "Save certificate", "signing-cert.pfx",
                                             "PKCS#12 (*.pfx *.p12)")
        if not dst:
            return
        try:
            security.create_self_signed_pfx(dst, name.strip(), pw)
        except Exception as e:
            QMessageBox.critical(self, "Certificate failed", str(e))
            return
        self.statusBar().showMessage(f"Self-signed certificate saved: {dst}", 6000)

    def sign_document(self):
        if not security.pyhanko_available():
            QMessageBox.warning(self, "Sign", "pyHanko is not installed.\n\n    pip install pyHanko")
            return
        pfx, _ = QFileDialog.getOpenFileName(self, "Certificate (.pfx / .p12)", "",
                                             "Certificates (*.pfx *.p12)")
        if not pfx:
            return
        pw, ok = QInputDialog.getText(self, "Sign", "Certificate password:", QLineEdit.EchoMode.Password)
        if not ok:
            return
        reason, ok = QInputDialog.getText(self, "Sign", "Reason (optional):")
        if not ok:
            return
        dst = self._pick_save("Save signed PDF", os.path.join(self._dir(), self._base() + "_signed.pdf"),
                              "PDF files (*.pdf)", ".pdf")
        if not dst:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            security.sign_pdf(self.hist[self.hi], dst, pfx, pw, reason)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Sign failed", str(e))
            return
        QApplication.restoreOverrideCursor()
        self._offer_open(dst, "Document signed. Any later edit invalidates the signature.")

    def verify_signatures(self):
        if not security.pyhanko_available():
            QMessageBox.warning(self, "Verify", "pyHanko is not installed.\n\n    pip install pyHanko")
            return
        f, _ = QFileDialog.getOpenFileName(self, "PDF to verify", self._dir(), "PDF files (*.pdf)")
        if not f:
            return
        try:
            text = security.verify_signatures(f)
        except Exception as e:
            QMessageBox.critical(self, "Verify failed", str(e))
            return
        ReportDialog("Signature verification", f"{f}\n\n{text}", self).exec()

    # ---------------- forms / annotations ----------------
    def fill_form(self):
        try:
            fl = forms.list_fields(self.hist[self.hi])
        except Exception as e:
            QMessageBox.critical(self, "Form", str(e))
            return
        if not fl:
            QMessageBox.information(self, "Fill Form", "This document has no fillable form fields.")
            return
        dlg = FormDialog(fl, self)
        if dlg.exec():
            self._apply(forms.fill_fields, dlg.values(), label="Form filled")

    def manage_annotations(self):
        try:
            items = an.list_annots(self.hist[self.hi])
        except Exception as e:
            QMessageBox.critical(self, "Annotations", str(e))
            return
        if not items:
            QMessageBox.information(self, "Annotations",
                                    "No annotation objects found.\n(Highlights, shapes, text and stamps added "
                                    "with the overlay tools are page content; use Undo to remove them.)")
            return
        dlg = AnnotDialog(items, self)
        if dlg.exec() and dlg.selected():
            sel = dlg.selected()
            self._apply(an.remove_annots, sel, label=f"Removed {len(sel)} annotation(s)")

    # ---------------- compare / convert / status ----------------
    def compare_documents(self):
        other, _ = QFileDialog.getOpenFileName(self, "Compare with…", self._dir(), "PDF files (*.pdf)")
        if not other:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            text = compare.compare_pdfs(self.hist[self.hi], other)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Compare failed", str(e))
            return
        QApplication.restoreOverrideCursor()
        ReportDialog("Document comparison", text, self).exec()

    def export_docx(self):
        dst = self._pick_save("Save Word document", os.path.join(self._dir(), self._base() + ".docx"),
                              "Word documents (*.docx)", ".docx")
        if not dst:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            pdf_to_docx(self.hist[self.hi], dst)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "DOCX export failed", str(e))
            return
        QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(f"Saved: {dst}", 6000)

    def show_tool_status(self):
        ReportDialog("Tool library status", capabilities.report_text(), self).exec()