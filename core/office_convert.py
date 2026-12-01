import os
import shutil
import sys
import tempfile
import time

from PySide6.QtCore import QProcess, QProcessEnvironment, QUrl

from core.page_manager import unique_path

_OFFICE_SUFFIXES = {".doc", ".docx", ".odt", ".rtf", ".html", ".htm", ".txt",
                    ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp"}


def find_soffice():
    """Find LibreOffice in PATH or its standard Windows installation folders."""
    found = shutil.which("soffice") or shutil.which("soffice.exe")
    if found:
        return found
    for candidate in (
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def _validate_pdf(path):
    from pypdf import PdfReader

    reader = PdfReader(path, strict=True)
    if reader.is_encrypted or not reader.pages:
        raise ValueError("The office converter produced an invalid or empty PDF.")


def _run_process(program, arguments, cancel, timeout, description):
    process = QProcess()
    process.setProgram(program)
    process.setArguments(arguments)
    environment = QProcessEnvironment.systemEnvironment()
    environment.insert("PYTHONIOENCODING", "utf-8")
    process.setProcessEnvironment(environment)
    process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
    process.start()
    if not process.waitForStarted(15000):
        raise RuntimeError(f"Could not start {description}: {process.errorString()}")
    deadline = time.monotonic() + timeout
    output = bytearray()
    while process.state() != QProcess.ProcessState.NotRunning:
        if cancel and cancel.is_set():
            process.kill()
            process.waitForFinished(5000)
            raise InterruptedError("Cancelled")
        if time.monotonic() >= deadline:
            process.kill()
            process.waitForFinished(5000)
            raise TimeoutError(f"{description} exceeded the {timeout}-second time limit.")
        process.waitForFinished(100)
        output.extend(bytes(process.readAll()))
    output.extend(bytes(process.readAll()))
    code = process.exitCode()
    if process.exitStatus() != QProcess.ExitStatus.NormalExit or code != 0:
        message = output.decode("utf-8", "replace")[-3000:]
        raise RuntimeError(f"{description} failed (exit {code}).\n{message}")
    return output.decode("utf-8", "replace")


def office_to_pdf(src, dst, cancel=None, timeout=300):
    """Convert office files with isolated LibreOffice profile; use Word only for DOCX fallback."""
    suffix = os.path.splitext(src)[1].lower()
    if suffix not in _OFFICE_SUFFIXES:
        raise ValueError(f"Unsupported office file format: {suffix or '(no extension)'}")
    soffice = find_soffice()
    with tempfile.TemporaryDirectory(prefix="pdfstudio_office_") as folder:
        output_dir = os.path.join(folder, "output")
        profile_dir = os.path.join(folder, "profile")
        os.makedirs(output_dir)
        os.makedirs(profile_dir)
        target = os.path.join(output_dir, os.path.splitext(os.path.basename(src))[0] + ".pdf")
        if soffice:
            profile_url = QUrl.fromLocalFile(profile_dir).toString()
            args = ["--headless", f"-env:UserInstallation={profile_url}",
                    "--convert-to", "pdf", "--outdir", output_dir, src]
            _run_process(soffice, args, cancel, timeout, "LibreOffice")
        elif suffix == ".docx":
            try:
                import docx2pdf
            except ImportError:
                raise RuntimeError("LibreOffice was not found. Install LibreOffice, or install `docx2pdf` "
                                   "and Microsoft Word for DOCX conversion.") from None
            del docx2pdf
            script = ("import sys; from docx2pdf import convert; "
                      "convert(sys.argv[1], sys.argv[2])")
            _run_process(sys.executable, ["-c", script, src, target], cancel, timeout, "Microsoft Word")
        else:
            raise RuntimeError("LibreOffice was not found. Install LibreOffice to convert this file format.")
        if not os.path.isfile(target) or os.path.getsize(target) == 0:
            raise RuntimeError("The office converter did not create a PDF.")
        _validate_pdf(target)
        final = unique_path(dst)
        shutil.copyfile(target, final)
    return final
