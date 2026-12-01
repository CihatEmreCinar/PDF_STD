import os
import shutil
import tempfile
import threading

from PySide6.QtCore import QThread, Signal

from core.page_manager import unique_path


_OFFICE_EXTENSIONS = {".doc", ".docx", ".odt", ".rtf", ".html", ".htm", ".txt",
                      ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp"}


def _output_path(source, output_dir, suffix, extension):
    base = os.path.splitext(os.path.basename(source))[0]
    return unique_path(os.path.join(output_dir, f"{base}_{suffix}{extension}"))


def _verify_pdf(path, password=None):
    from pypdf import PdfReader

    reader = PdfReader(path, strict=True)
    if reader.is_encrypted:
        if not password or not reader.decrypt(password):
            raise ValueError("PDF output validation failed: encrypted or incorrect password.")
    if not reader.pages:
        raise ValueError("PDF output validation failed: no pages.")


def _snapshot_inputs(paths, folder):
    os.makedirs(folder, exist_ok=True)
    snapshots = []
    for index, path in enumerate(paths):
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Input file not found: {path}")
        target = os.path.join(folder, os.path.basename(path))
        if os.path.exists(target):
            target = os.path.join(folder, f"{index}_{os.path.basename(path)}")
        shutil.copy2(path, target)
        snapshots.append(target)
    return snapshots


def _cleanup_new_files(output_dir, previous_files):
    if not os.path.isdir(output_dir):
        return
    for name in set(os.listdir(output_dir)) - previous_files:
        path = os.path.join(output_dir, name)
        if os.path.isfile(path):
            os.remove(path)


def _convert(operation, sources, output_dir, options, cancel, progress):
    from core import compressor, converter, page_manager, pdf_tools, security
    os.makedirs(output_dir, exist_ok=True)
    if operation == "merge":
        entries = options.get("entries") or [{"path": p, "range": "", "password": ""} for p in sources]
        if len(entries) != len(sources):
            raise ValueError("Merge file settings no longer match the selected inputs.")
        destination = unique_path(os.path.join(output_dir, "merged.pdf"))
        result = page_manager.merge_pdfs(
            sources, destination, [entry.get("range", "") for entry in entries],
            [entry.get("password", "") for entry in entries], options.get("bookmarks", True),
            cancel, progress, [os.path.basename(entry.get("path", source))
                               for entry, source in zip(entries, sources)])
        _verify_pdf(result)
        return [result]

    if len(sources) != 1 and operation not in ("images_to_pdf",):
        raise ValueError("This conversion expects one input file per batch item.")
    source = sources[0] if sources else ""
    extension = os.path.splitext(source)[1].lower()
    password = options.get("password", "")

    if operation == "compress":
        destination = _output_path(source, output_dir, "compressed", ".pdf")
        details = compressor.compress_pdf(
            source, destination, options.get("quality", "medium"), options.get("target_mb"),
            password, cancel, progress)
        _verify_pdf(destination)
        return [destination], details
    if operation == "security":
        mode = options.get("mode", "Unlock")
        name = "unlocked" if mode == "Unlock" else "protected"
        destination = _output_path(source, output_dir, name, ".pdf")
        if mode == "Unlock":
            security.unlock_copy(source, destination, password)
        else:
            security.protect(source, destination, options.get("user_password", ""),
                             options.get("owner_password", ""), options.get("allow_print", True),
                             options.get("allow_copy", True), options.get("source_password", ""))
        _verify_pdf(destination)
        return [destination]
    if operation == "images_to_pdf":
        from core.convert_images import images_to_pdf

        destination = unique_path(os.path.join(
            output_dir, os.path.splitext(os.path.basename(sources[0]))[0] + "_images.pdf"))
        images_to_pdf(sources, destination, options.get("page_size", "A4"),
                      options.get("margin_mm", 10), options.get("fit_mode", "Fit"), cancel, progress)
        _verify_pdf(destination)
        return [destination]
    if operation == "pdf_to_images":
        from core.convert_images import extract_embedded_images, pdf_to_images

        if options.get("extract_embedded"):
            return extract_embedded_images(source, output_dir, options.get("zip_output", False),
                                           cancel, progress, password)
        return pdf_to_images(source, output_dir, options.get("format", "PNG"),
                             options.get("dpi", 150), options.get("page_range", ""),
                             options.get("zip_output", False), options.get("white_background", True),
                             cancel, progress, password)
    if operation == "office_to_pdf":
        from core.office_convert import office_to_pdf

        destination = _output_path(source, output_dir, "converted", ".pdf")
        return [office_to_pdf(source, destination, cancel, options.get("timeout", 300))]
    if operation == "pdf_to_docx":
        from core.docx_export import pdf_to_docx
        from pypdf import PdfReader

        destination = _output_path(source, output_dir, "converted", ".docx")
        input_path = source
        if password and PdfReader(source).is_encrypted:
            with tempfile.TemporaryDirectory(prefix="pdfstudio_docx_") as folder:
                input_path = os.path.join(folder, "unlocked.pdf")
                security.unlock_copy(source, input_path, password)
                _check_searchable(input_path)
                pdf_to_docx(input_path, destination)
        else:
            _check_searchable(source)
            pdf_to_docx(source, destination)
        if not os.path.isfile(destination) or not os.path.getsize(destination):
            raise ValueError("The DOCX converter did not create an output file.")
        return [destination]
    if operation == "pdf_to_xlsx":
        from core.convert_tables import pdf_to_xlsx

        destination = _output_path(source, output_dir, "tables", ".xlsx")
        count = pdf_to_xlsx(source, destination, password, cancel, progress)
        return [destination], {"tables": count}
    if operation == "pdf_to_pptx":
        from core.convert_tables import pdf_to_pptx

        destination = _output_path(source, output_dir, "slides", ".pptx")
        count = pdf_to_pptx(source, destination, password, options.get("dpi", 150), cancel, progress)
        return [destination], {"slides": count}
    if operation == "pdf_text":
        fmt = options.get("format", "TXT")
        extensions = {"TXT": ".txt", "HTML": ".html", "Markdown": ".md"}
        destination = _output_path(source, output_dir, "text", extensions[fmt])
        chars = converter.extract_document(source, destination, fmt, options.get("page_range", ""),
                                           password, cancel, progress)
        if not chars:
            raise ValueError("No searchable text was found. Run OCR first for scanned pages.")
        return [destination], {"characters": chars}
    if operation == "utility":
        action = options.get("utility", "Grayscale")
        suffix = {"Grayscale": "grayscale", "Sanitize": "sanitized",
                  "Remove blank pages": "no_blank_pages", "N-up": "nup", "PDF/A": "pdfa"}[action]
        destination = _output_path(source, output_dir, suffix, ".pdf")
        if action == "Grayscale":
            pdf_tools.to_grayscale(source, destination, options.get("dpi", 150), password, cancel, progress)
        elif action == "Sanitize":
            pdf_tools.sanitize(source, destination, password)
        elif action == "Remove blank pages":
            count = pdf_tools.remove_blank_pages(source, destination, password, cancel, progress)
            return [destination], {"removed_pages": count}
        elif action == "N-up":
            pdf_tools.n_up(source, destination, options.get("n_up", 2), password, cancel, progress)
        else:
            pdf_tools.to_pdfa(source, destination, cancel, options.get("timeout", 600))
        _verify_pdf(destination)
        return [destination]
    if operation == "batch":
        batch_operation = options.get("batch_operation", "")
        sub_options = dict(options)
        sub_options.pop("batch_operation", None)
        if batch_operation == "office_to_pdf" and extension not in _OFFICE_EXTENSIONS:
            raise ValueError("Batch input must be an office document supported by LibreOffice.")
        if batch_operation in ("pdf_to_images", "pdf_to_docx", "pdf_to_xlsx",
                               "pdf_to_pptx", "pdf_text", "utility", "compress", "security"):
            return _convert(batch_operation, [source], output_dir, sub_options, cancel, progress)
        raise ValueError("Select a supported batch conversion.")
    raise ValueError(f"Unsupported conversion: {operation}")


def _check_searchable(path):
    from core.pdf_renderer import PdfRenderer

    renderer = PdfRenderer(path)
    try:
        characters = sum(len(renderer.text(index).strip()) for index in range(len(renderer)))
    finally:
        renderer.close()
    if characters < 10:
        raise ValueError("This PDF appears to be scanned and has no searchable text. Run OCR first.")


class ConvertJob(QThread):
    """Sequential per-file conversion worker with cancellation and result signals."""

    item_status = Signal(int, str, str)
    progress = Signal(int, int, int)
    completed = Signal(object)

    def __init__(self, tasks, parent=None):
        super().__init__(parent)
        self.tasks = list(tasks)
        self._cancel_event = threading.Event()
        self._outputs = []

    def cancel(self):
        self._cancel_event.set()

    def is_cancelled(self):
        return self._cancel_event.is_set()

    def run(self):
        succeeded, failed, cancelled = [], [], False
        with tempfile.TemporaryDirectory(prefix="pdfstudio_batch_") as folder:
            total = len(self.tasks)
            next_index = 0
            for index, task in enumerate(self.tasks):
                if self._cancel_event.is_set():
                    cancelled = True
                    self.item_status.emit(index, "Cancelled", "Cancelled before processing.")
                    next_index = index + 1
                    break
                self.item_status.emit(index, "Running", "")
                output_dir = task["output_dir"]
                previous_files = set()
                try:
                    os.makedirs(output_dir, exist_ok=True)
                    previous_files = set(os.listdir(output_dir))
                    snapshots = _snapshot_inputs(task["inputs"], os.path.join(folder, str(index)))
                    result = _convert(
                        task["operation"], snapshots, task["output_dir"], task["options"],
                        self._cancel_event,
                        lambda done, count, i=index: self.progress.emit(i, done, count))
                    if self._cancel_event.is_set():
                        raise InterruptedError("Cancelled")
                    if isinstance(result, tuple):
                        paths, details = result
                    else:
                        paths, details = result, {}
                    self._outputs.extend(paths)
                    detail = "; ".join(f"{key}: {value}" for key, value in details.items())
                    message = "\n".join(paths)
                    if detail:
                        message += ("\n" if message else "") + detail
                    succeeded.append({"inputs": task["inputs"], "outputs": paths, "details": details})
                    self.item_status.emit(index, "Done", message)
                except InterruptedError:
                    _cleanup_new_files(output_dir, previous_files)
                    cancelled = True
                    self.item_status.emit(index, "Cancelled", "Cancelled; incomplete output removed.")
                    break
                except Exception as exc:
                    _cleanup_new_files(output_dir, previous_files)
                    failed.append({"inputs": task["inputs"], "error": str(exc)})
                    self.item_status.emit(index, "Error", str(exc))
                finally:
                    self.progress.emit(index, 1, 1)
                    next_index = index + 1
            for index in range(next_index, total):
                if cancelled:
                    self.item_status.emit(index, "Cancelled", "Not started.")
        self.completed.emit({"succeeded": succeeded, "failed": failed,
                             "cancelled": cancelled, "outputs": list(self._outputs)})
