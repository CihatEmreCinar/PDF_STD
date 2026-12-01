import os

from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QSpinBox, QSplitter, QStackedWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from app.dialogs import MergeDialog
from app import theme
from app.theme import theme_changed_signal
from core.convert_jobs import ConvertJob

_TOOLS = (
    ("PDF birleştir", "merge"),
    ("PDF sıkıştır", "compress"),
    ("PDF parola aç / koy", "security"),
    ("Görüntü → PDF", "images_to_pdf"),
    ("PDF → görüntü", "pdf_to_images"),
    ("Office / metin → PDF", "office_to_pdf"),
    ("PDF → Word", "pdf_to_docx"),
    ("PDF → Excel", "pdf_to_xlsx"),
    ("PDF → PowerPoint", "pdf_to_pptx"),
    ("PDF → Metin / HTML / Markdown", "pdf_text"),
    ("PDF yardımcı araçları", "utility"),
    ("Toplu dönüştürme", "batch"),
)

_OFFICE_SUFFIXES = {".doc", ".docx", ".odt", ".rtf", ".html", ".htm", ".txt",
                    ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp"}
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}


class ConverterHub(QDialog):
    """Local batch conversion front-end. All document processing runs in ConvertJob."""

    def __init__(self, main_window=None, parent=None):
        super().__init__(parent or main_window)
        self.main_window = main_window
        self.settings = QSettings("PDFStudio", "PDFStudio")
        self.files = []
        self._merge_entries = None
        self._job = None
        self._job_result = None
        self._close_after_job = False
        self._last_output_dir = self.settings.value("converter/last_folder", "")
        self.setWindowTitle("Converter Hub")
        self.resize(1060, 720)
        self.setMinimumSize(820, 560)
        self.setAcceptDrops(True)
        self._build_ui()
        self._set_tool(0)
        theme_changed_signal().connect(lambda _name: self._apply_styles())

    def _build_ui(self):
        root = QVBoxLayout(self)
        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        left.setObjectName("converterToolPane")
        left.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(10, 10, 10, 10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Araç ara")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_tools)
        left_layout.addWidget(self.search)
        self.tool_list = QListWidget()
        self.tool_list.setObjectName("converterToolList")
        self.tool_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        for label, key in _TOOLS:
            self.tool_list.addItem(label)
            self.tool_list.item(self.tool_list.count() - 1).setData(Qt.ItemDataRole.UserRole, key)
        self.tool_list.currentRowChanged.connect(self._set_tool)
        left_layout.addWidget(self.tool_list, 1)

        right = QWidget()
        right.setObjectName("converterFormPane")
        right.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(12, 10, 12, 10)
        self.title = QLabel()
        self.title.setObjectName("converterTitle")
        right_layout.addWidget(self.title)
        self.forms = QStackedWidget()
        for key in [entry[1] for entry in _TOOLS]:
            self.forms.addWidget(self._build_form(key))
        right_layout.addWidget(self.forms, 1)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([250, 760])
        root.addWidget(split, 2)

        bottom = QWidget()
        bottom.setObjectName("converterJobsPane")
        bottom.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bottom_layout = QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(10, 10, 10, 10)
        file_actions = QHBoxLayout()
        self.add_files_button = QPushButton("Dosya ekle")
        self.add_folder_button = QPushButton("Klasör ekle")
        self.remove_button = QPushButton("Seçilenleri kaldır")
        self.current_button = QPushButton("Mevcut belgeyi kullan")
        self.configure_merge_button = QPushButton("Birleştirme ayarları")
        for button, callback in (
            (self.add_files_button, self._add_files),
            (self.add_folder_button, self._add_folder),
            (self.remove_button, self._remove_files),
            (self.current_button, self._add_current_document),
            (self.configure_merge_button, self._configure_merge),
        ):
            button.clicked.connect(callback)
            file_actions.addWidget(button)
        file_actions.addStretch(1)
        bottom_layout.addLayout(file_actions)

        self.file_table = QTableWidget(0, 4)
        self.file_table.setHorizontalHeaderLabels(["Girdi", "Tür", "Durum", "Çıktı / ayrıntı"])
        self.file_table.setDragDropMode(QTableWidget.DragDropMode.InternalMove)
        self.file_table.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.file_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.file_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.file_table.horizontalHeader().setStretchLastSection(True)
        self.file_table.setMinimumHeight(145)
        bottom_layout.addWidget(self.file_table)

        output_row = QHBoxLayout()
        output_row.addWidget(QLabel("Çıktı klasörü"))
        self.output_dir = QLineEdit(self._last_output_dir)
        self.output_dir.setPlaceholderText("Girdi klasörü varsayılan kullanılır")
        output_row.addWidget(self.output_dir, 1)
        self.output_button = QPushButton("Gözat…")
        self.output_button.clicked.connect(self._choose_output)
        output_row.addWidget(self.output_button)
        bottom_layout.addLayout(output_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        bottom_layout.addWidget(self.progress)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("İşlem günlüğü")
        self.log.setMaximumBlockCount(1000)
        self.log.setMaximumHeight(105)
        bottom_layout.addWidget(self.log)

        actions = QHBoxLayout()
        self.capabilities_button = QPushButton("Bağımlılık durumu")
        self.capabilities_button.clicked.connect(self._show_capabilities)
        self.open_folder_button = QPushButton("Klasörü aç")
        self.open_folder_button.clicked.connect(self._open_output_folder)
        self.open_folder_button.setEnabled(False)
        self.cancel_button = QPushButton("İptal")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self._cancel)
        self.run_button = QPushButton("Dönüştür")
        self.run_button.setObjectName("primaryAction")
        self.run_button.clicked.connect(self._run)
        self.close_button = QPushButton("Kapat")
        self.close_button.clicked.connect(self.close)
        for button in (self.capabilities_button, self.open_folder_button, self.cancel_button):
            actions.addWidget(button)
        actions.addStretch(1)
        actions.addWidget(self.close_button)
        actions.addWidget(self.run_button)
        bottom_layout.addLayout(actions)
        root.addWidget(bottom, 2)
        self._apply_styles()

    def _build_form(self, key):
        page = QWidget()
        layout = QFormLayout(page)
        layout.setContentsMargins(4, 12, 4, 4)
        layout.setSpacing(10)

        if key == "merge":
            self.merge_note = QLabel("PDF'leri sırala, her dosya için sayfa aralığı ve bilinen parolayı ayarla.")
            self.merge_bookmarks = QCheckBox("Her girdi için dosya adıyla yer imi ekle")
            self.merge_bookmarks.setChecked(True)
            self.merge_setup = QPushButton("Dosya sırası / aralık / parola ayarla…")
            self.merge_setup.clicked.connect(self._configure_merge)
            layout.addRow(self.merge_note)
            layout.addRow(self.merge_bookmarks)
            layout.addRow(self.merge_setup)
        elif key == "compress":
            self.quality = self._combo("Yüksek kalite", "Orta kalite", "Düşük kalite")
            self.target_mb = QLineEdit()
            self.target_mb.setPlaceholderText("İsteğe bağlı, ör. 2.5")
            self.compress_password = self._password()
            layout.addRow("Kalite", self.quality)
            layout.addRow("Hedef boyut (MB)", self.target_mb)
            layout.addRow("PDF parolası", self.compress_password)
        elif key == "security":
            self.security_mode = self._combo("Parolayı aç (bilinen parola)", "Parola koy")
            self.security_password = self._password()
            self.security_source_password = self._password()
            self.owner_password = self._password()
            self.owner_password.setPlaceholderText("Boşsa kullanıcı parolası")
            self.allow_print = QCheckBox("Yazdırmaya izin ver")
            self.allow_print.setChecked(True)
            self.allow_copy = QCheckBox("Metin ve görüntü kopyalamaya izin ver")
            self.allow_copy.setChecked(True)
            layout.addRow("İşlem", self.security_mode)
            layout.addRow("Girdi / kullanıcı parolası", self.security_password)
            layout.addRow("Mevcut PDF parolası (isteğe bağlı)", self.security_source_password)
            layout.addRow("Sahip parolası", self.owner_password)
            layout.addRow(self.allow_print)
            layout.addRow(self.allow_copy)
        elif key == "images_to_pdf":
            self.image_license_note = QLabel("img2pdf varsa uygun JPEG/PNG dosyalarını kayıpsız gömer (LGPL-3.0).")
            self.image_page_size = self._combo("A4", "Letter", "Orijinal boyut", "Görüntü boyutu")
            self.image_margin = self._spin(0, 100, 10)
            self.image_fit = self._combo("Fit", "Fill")
            layout.addRow("Sayfa boyutu", self.image_page_size)
            layout.addRow("Kenar boşluğu (mm)", self.image_margin)
            layout.addRow("Görüntü yerleşimi", self.image_fit)
            layout.addRow(self.image_license_note)
        elif key == "pdf_to_images":
            self.image_format = self._combo("PNG", "JPEG", "WEBP", "TIFF")
            self.image_dpi = self._combo("72", "150", "300", "600")
            self.image_range = QLineEdit()
            self.image_range.setPlaceholderText("Tümü veya 1-3,7")
            self.image_zip = QCheckBox("Tek ZIP dosyası oluştur")
            self.image_extract = QCheckBox("PDF içindeki gömülü resimleri ayıkla (sayfa render'ı değil)")
            self.image_white = QCheckBox("Şeffaf olmayan beyaz arka plan")
            self.image_white.setChecked(True)
            self.image_password = self._password()
            layout.addRow("Biçim", self.image_format)
            layout.addRow("Çözünürlük (DPI)", self.image_dpi)
            layout.addRow("Sayfa aralığı", self.image_range)
            layout.addRow(self.image_zip)
            layout.addRow(self.image_extract)
            layout.addRow(self.image_white)
            layout.addRow("PDF parolası", self.image_password)
        elif key == "office_to_pdf":
            self.office_timeout = self._spin(10, 1800, 300)
            layout.addRow(QLabel("LibreOffice önceliklidir. DOCX için Microsoft Word docx2pdf yedeği kullanılabilir."))
            layout.addRow("Zaman aşımı (sn)", self.office_timeout)
        elif key == "pdf_to_docx":
            self.docx_password = self._password()
            layout.addRow(QLabel(
                "pdf2docx, PyMuPDF bağımlılığı nedeniyle AGPL-3.0 lisanslıdır; dağıtımdan önce lisansı inceleyin. "
                "Taranmış PDF için önce OCR uygulayın."))
            layout.addRow("PDF parolası", self.docx_password)
        elif key == "pdf_to_xlsx":
            self.xlsx_password = self._password()
            layout.addRow(QLabel("Tabloları pdfplumber ile algılar; her tablo ayrı çalışma sayfasına yazılır."))
            layout.addRow("PDF parolası", self.xlsx_password)
        elif key == "pdf_to_pptx":
            self.pptx_password = self._password()
            self.pptx_dpi = self._combo("72", "150", "300", "600")
            self.pptx_dpi.setCurrentText("150")
            layout.addRow(QLabel("Her PDF sayfası, özgün oranı korunarak bir slayda yerleştirilir."))
            layout.addRow("PDF parolası", self.pptx_password)
            layout.addRow("DPI", self.pptx_dpi)
        elif key == "pdf_text":
            self.text_format = self._combo("TXT", "HTML", "Markdown")
            self.text_range = QLineEdit()
            self.text_range.setPlaceholderText("Tümü veya 1-3,7")
            self.text_password = self._password()
            layout.addRow("Biçim", self.text_format)
            layout.addRow("Sayfa aralığı", self.text_range)
            layout.addRow("PDF parolası", self.text_password)
        elif key == "utility":
            self.utility = self._combo("Grayscale", "Sanitize", "Remove blank pages", "N-up", "PDF/A")
            self.utility_password = self._password()
            self.utility_dpi = self._combo("72", "150", "300", "600")
            self.utility_nup = self._combo("2", "4")
            self.utility_timeout = self._spin(10, 1800, 600)
            self.pdfa_note = QLabel(
                "PDF/A için OCRmyPDF gerekir. Ghostscript AGPL veya ticari lisans koşullarını ayrıca inceleyin.")
            layout.addRow("İşlem", self.utility)
            layout.addRow("PDF parolası", self.utility_password)
            layout.addRow("Grayscale DPI", self.utility_dpi)
            layout.addRow("N-up sayfa / yaprak", self.utility_nup)
            layout.addRow("PDF/A zaman aşımı (sn)", self.utility_timeout)
            layout.addRow(self.pdfa_note)
        else:
            self.batch_action = self._combo(
                "Office / metin → PDF", "PDF → görüntü", "PDF → Word", "PDF → Excel",
                "PDF → PowerPoint", "PDF → Metin", "PDF sıkıştır", "PDF yardımcı araçları")
            self.batch_password = self._password()
            self.batch_range = QLineEdit()
            self.batch_range.setPlaceholderText("Tümü veya 1-3,7")
            self.batch_note = QLabel("Dosyalar sırayla işlenir; bir dosyanın hatası diğerlerini durdurmaz.")
            layout.addRow("Toplu işlem", self.batch_action)
            layout.addRow("PDF parolası", self.batch_password)
            layout.addRow("Sayfa aralığı", self.batch_range)
            layout.addRow(self.batch_note)
        return page

    @staticmethod
    def _combo(*items):
        combo = QComboBox()
        combo.addItems(items)
        return combo

    @staticmethod
    def _spin(minimum, maximum, value):
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        return spin

    @staticmethod
    def _password():
        field = QLineEdit()
        field.setEchoMode(QLineEdit.EchoMode.Password)
        return field

    def _apply_styles(self):
        palette = theme.theme_tokens()
        self.setStyleSheet(f"""
            QDialog {{ background: {palette['SURFACE']}; color: {palette['TEXT']}; }}
            QWidget#converterToolPane, QWidget#converterFormPane, QWidget#converterJobsPane {{
                background: {palette['SURFACE']}; border: 1px solid {palette['BORDER']};
                border-radius: 7px;
            }}
            QListWidget, QTableWidget, QPlainTextEdit {{
                background: {palette['SURFACE_2']}; color: {palette['TEXT']}; border: 1px solid {palette['BORDER']};
                selection-background-color: {palette['NEON_AZURE']}; selection-color: {palette['ACCENT_TEXT']};
            }}
            QHeaderView::section {{ background: {palette['SURFACE']}; color: {palette['TEXT_SECONDARY']}; padding: 5px;
                border: 1px solid {palette['BORDER']}; }}
            QLabel {{ color: {palette['TEXT_SECONDARY']}; }}
            QLabel#converterTitle {{ color: {palette['TEXT']}; font-size: 16px; font-weight: 600; }}
            QListWidget#converterToolList::item {{
                background: {palette['SURFACE_2']}; border: 1px solid {palette['BORDER']};
                border-radius: 5px; margin: 3px; padding: 8px;
            }}
            QListWidget#converterToolList::item:selected {{
                background: {palette['ACCENT_SUBTLE']}; border: 1px solid {palette['NEON_AZURE']};
                color: {palette['TEXT']};
            }}
            QProgressBar {{ background: {palette['SURFACE_2']}; color: {palette['TEXT']};
                border: 1px solid {palette['BORDER']};
                text-align: center; }}
            QProgressBar::chunk {{ background: {palette['NEON_AZURE']}; }}
            QPushButton#primaryAction {{ background: {palette['NEON_AZURE']};
                color: {palette['ACCENT_TEXT']}; font-weight: 600; }}
        """)

    def _set_tool(self, index):
        if index < 0:
            return
        item = self.tool_list.item(index)
        key = item.data(Qt.ItemDataRole.UserRole)
        self.operation = key
        self.title.setText(item.text())
        self.forms.setCurrentIndex(index)
        self.configure_merge_button.setVisible(key == "merge")
        self._merge_entries = None if key == "merge" else self._merge_entries
        self._update_run_state()

    def _filter_tools(self, query):
        needle = query.strip().casefold()
        visible = []
        for row in range(self.tool_list.count()):
            item = self.tool_list.item(row)
            item.setHidden(needle not in item.text().casefold())
            if not item.isHidden():
                visible.append(row)
        if visible and (self.tool_list.currentRow() not in visible):
            self.tool_list.setCurrentRow(visible[0])

    def _extensions_for_tool(self):
        key = self.operation
        if key == "images_to_pdf":
            return _IMAGE_SUFFIXES
        if key == "office_to_pdf":
            return _OFFICE_SUFFIXES
        if key == "merge" or key in ("compress", "security", "pdf_to_images", "pdf_to_docx",
                                     "pdf_to_xlsx", "pdf_to_pptx", "pdf_text", "utility"):
            return {".pdf"}
        if key == "batch":
            text = self.batch_action.currentText()
            if text == "Office / metin → PDF":
                return _OFFICE_SUFFIXES
            if text == "PDF sıkıştır":
                return {".pdf"}
            return {".pdf"}
        return set()

    def _add_files(self):
        folder = self._initial_folder()
        files, _ = QFileDialog.getOpenFileNames(self, "Dönüştürülecek dosyaları seç", folder,
                                                "Tüm dosyalar (*)")
        self._add_paths(files)

    def _add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Toplu işlem klasörü", self._initial_folder())
        if not folder:
            return
        extensions = self._extensions_for_tool()
        paths = []
        for current, _dirs, names in os.walk(folder):
            for name in names:
                if not extensions or os.path.splitext(name)[1].lower() in extensions:
                    paths.append(os.path.join(current, name))
        self._add_paths(sorted(paths, key=str.casefold))

    def _add_paths(self, paths):
        known = {os.path.normcase(path) for path in self.files}
        extensions = self._extensions_for_tool()
        for path in paths:
            if not os.path.isfile(path):
                continue
            if extensions and os.path.splitext(path)[1].lower() not in extensions:
                continue
            if os.path.normcase(path) in known:
                continue
            known.add(os.path.normcase(path))
            self.files.append(path)
            row = self.file_table.rowCount()
            self.file_table.insertRow(row)
            name = QTableWidgetItem(os.path.basename(path))
            name.setToolTip(path)
            name.setData(Qt.ItemDataRole.UserRole, path)
            self.file_table.setItem(row, 0, name)
            self.file_table.setItem(row, 1, QTableWidgetItem(os.path.splitext(path)[1].upper()))
            self.file_table.setItem(row, 2, QTableWidgetItem("Bekliyor"))
            self.file_table.setItem(row, 3, QTableWidgetItem(""))
            if not self.output_dir.text().strip():
                self.output_dir.setText(os.path.dirname(path))
        if paths:
            self.settings.setValue("converter/last_folder", os.path.dirname(paths[0]))
        self._update_run_state()

    def _remove_files(self):
        selected = sorted({item.row() for item in self.file_table.selectedItems()}, reverse=True)
        for row in selected:
            item = self.file_table.item(row, 0)
            path = item.data(Qt.ItemDataRole.UserRole)
            self.files = [existing for existing in self.files
                          if os.path.normcase(existing) != os.path.normcase(path)]
            self.file_table.removeRow(row)
        self._merge_entries = None
        self._update_run_state()

    def _add_current_document(self):
        window = self.main_window
        if not window or not window.renderer:
            QMessageBox.information(self, "Converter Hub", "Önce PDF Studio'da bir belge açın.")
            return
        path = window.hist[window.hi] if window.hist and window.hi >= 0 else window.path
        if path:
            self._add_paths([path])

    def _configure_merge(self):
        paths = self._ordered_paths()
        if len(paths) < 2:
            QMessageBox.information(self, "PDF birleştir", "Önce en az iki PDF ekleyin.")
            return
        dialog = MergeDialog(self, paths)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._merge_entries = dialog.entries()
        self._set_file_order([entry["path"] for entry in self._merge_entries])
        self._log(f"Birleştirme ayarları: {len(self._merge_entries)} girdi, sayfa aralıkları doğrulandı.")

    def _ordered_paths(self):
        return [self.file_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
                for row in range(self.file_table.rowCount())]

    def _set_file_order(self, paths):
        old_status = {self.file_table.item(row, 0).data(Qt.ItemDataRole.UserRole):
                      (self.file_table.item(row, 2).text(), self.file_table.item(row, 3).text())
                      for row in range(self.file_table.rowCount())}
        self.file_table.setRowCount(0)
        self.files = []
        self._add_paths(paths)
        for row in range(self.file_table.rowCount()):
            path = self.file_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            if path in old_status:
                self.file_table.item(row, 2).setText(old_status[path][0])
                self.file_table.item(row, 3).setText(old_status[path][1])

    def _choose_output(self):
        folder = QFileDialog.getExistingDirectory(self, "Çıktı klasörü", self._initial_folder())
        if folder:
            self.output_dir.setText(folder)
            self.settings.setValue("converter/last_folder", folder)

    def _initial_folder(self):
        if self.output_dir.text().strip() and os.path.isdir(self.output_dir.text().strip()):
            return self.output_dir.text().strip()
        return self.settings.value("converter/last_folder", "")

    def _options(self):
        if self.operation == "merge":
            if self._merge_entries is None:
                return None
            return {"entries": self._merge_entries, "bookmarks": self.merge_bookmarks.isChecked()}
        if self.operation == "compress":
            target = self.target_mb.text().strip()
            try:
                target_mb = float(target) if target else None
            except ValueError:
                raise ValueError("Hedef boyut geçerli bir MB sayısı olmalı.")
            return {"quality": ("high", "medium", "low")[self.quality.currentIndex()],
                    "target_mb": target_mb, "password": self.compress_password.text()}
        if self.operation == "security":
            mode = "Unlock" if self.security_mode.currentIndex() == 0 else "Protect"
            password = self.security_password.text()
            if not password:
                raise ValueError("PDF parolası boş olamaz.")
            if mode == "Protect" and len(password) < 1:
                raise ValueError("Kullanıcı parolası boş olamaz.")
            return {"mode": mode, "password": password, "user_password": password,
                    "owner_password": self.owner_password.text(),
                    "source_password": self.security_source_password.text(),
                    "allow_print": self.allow_print.isChecked(), "allow_copy": self.allow_copy.isChecked()}
        if self.operation == "images_to_pdf":
            return {"page_size": self.image_page_size.currentText(), "margin_mm": self.image_margin.value(),
                    "fit_mode": self.image_fit.currentText()}
        if self.operation == "pdf_to_images":
            return {"format": self.image_format.currentText(), "dpi": int(self.image_dpi.currentText()),
                    "page_range": self.image_range.text(), "zip_output": self.image_zip.isChecked(),
                    "extract_embedded": self.image_extract.isChecked(),
                    "white_background": self.image_white.isChecked(), "password": self.image_password.text()}
        if self.operation == "office_to_pdf":
            return {"timeout": self.office_timeout.value()}
        if self.operation == "pdf_to_xlsx":
            return {"password": self.xlsx_password.text()}
        if self.operation == "pdf_to_docx":
            return {"password": self.docx_password.text()}
        if self.operation == "pdf_to_pptx":
            return {"password": self.pptx_password.text(), "dpi": int(self.pptx_dpi.currentText())}
        if self.operation == "pdf_text":
            return {"format": self.text_format.currentText(), "page_range": self.text_range.text(),
                    "password": self.text_password.text()}
        if self.operation == "utility":
            action = self.utility.currentText()
            return {"utility": action, "password": self.utility_password.text(),
                    "dpi": int(self.utility_dpi.currentText()), "n_up": int(self.utility_nup.currentText()),
                    "timeout": self.utility_timeout.value()}
        action_map = {"Office / metin → PDF": "office_to_pdf", "PDF → görüntü": "pdf_to_images",
                      "PDF → Word": "pdf_to_docx", "PDF → Excel": "pdf_to_xlsx",
                      "PDF → PowerPoint": "pdf_to_pptx", "PDF → Metin": "pdf_text",
                      "PDF sıkıştır": "compress", "PDF yardımcı araçları": "utility"}
        selected = action_map[self.batch_action.currentText()]
        defaults = {"password": self.batch_password.text(), "page_range": self.batch_range.text(),
                    "quality": "medium", "format": "PNG", "dpi": 150, "utility": "Grayscale",
                    "n_up": 2, "timeout": 300, "zip_output": True, "white_background": True,
                    "target_mb": None, "extract_embedded": False}
        if selected == "pdf_text":
            defaults["format"] = "TXT"
        return {"batch_operation": selected, **defaults}

    def _run(self):
        if self._job and self._job.isRunning():
            return
        paths = self._ordered_paths()
        if not paths:
            QMessageBox.information(self, "Converter Hub", "Önce dosya ekleyin.")
            return
        if self.operation == "merge":
            if len(paths) < 2:
                QMessageBox.warning(self, "PDF birleştir", "En az iki PDF ekleyin.")
                return
            if self._merge_entries is None:
                self._configure_merge()
                if self._merge_entries is None:
                    return
                paths = self._ordered_paths()
            saved = {os.path.normcase(entry["path"]): entry for entry in self._merge_entries}
            self._merge_entries = [
                saved.get(os.path.normcase(path), {"path": path, "range": "", "password": ""})
                for path in paths
            ]
            paths = [entry["path"] for entry in self._merge_entries]
        try:
            options = self._options()
        except ValueError as exc:
            QMessageBox.warning(self, "Ayarlar", str(exc))
            return
        if options is None:
            return
        output_dir = self.output_dir.text().strip() or (os.path.dirname(paths[0]) if paths else "")
        if not output_dir:
            QMessageBox.warning(self, "Çıktı klasörü", "Çıktı klasörünü seçin.")
            return
        try:
            os.makedirs(output_dir, exist_ok=True)
        except OSError as exc:
            QMessageBox.critical(self, "Çıktı klasörü", str(exc))
            return
        self.output_dir.setText(output_dir)
        self.settings.setValue("converter/last_folder", output_dir)
        if self.operation == "merge":
            tasks = [{"operation": "merge", "inputs": paths, "options": options, "output_dir": output_dir}]
        elif self.operation == "images_to_pdf":
            tasks = [{"operation": "images_to_pdf", "inputs": paths, "options": options,
                      "output_dir": output_dir}]
        elif self.operation == "batch":
            tasks = [{"operation": "batch", "inputs": [path], "options": options, "output_dir": output_dir}
                     for path in paths]
        else:
            tasks = [{"operation": self.operation, "inputs": [path], "options": options,
                      "output_dir": output_dir} for path in paths]
        self._task_rows = ([list(range(len(paths)))] if self.operation in ("merge", "images_to_pdf")
                           else [[index] for index in range(len(paths))])
        self._reset_status()
        self.progress.setRange(0, max(1, len(tasks) * 100))
        self.progress.setValue(0)
        self._job_result = None
        self._job = ConvertJob(tasks, self)
        self._job.item_status.connect(self._on_item_status)
        self._job.progress.connect(self._on_item_progress)
        self._job.completed.connect(self._on_completed)
        self._job.finished.connect(self._on_job_finished)
        self.run_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self._set_inputs_enabled(False)
        self._log(f"İş başladı: {len(tasks)} görev, çıktı: {output_dir}")
        self._job.start()

    def _reset_status(self):
        for row in range(self.file_table.rowCount()):
            self.file_table.item(row, 2).setText("Bekliyor")
            self.file_table.item(row, 3).setText("")

    def _on_item_status(self, index, state, message):
        for row in self._task_rows[index] if index < len(self._task_rows) else ():
            if row < self.file_table.rowCount():
                self.file_table.item(row, 2).setText({"Running": "Çalışıyor", "Done": "Bitti",
                                                      "Error": "Hata", "Cancelled": "İptal"}[state])
                self.file_table.item(row, 3).setText(message.replace("\n", " | "))
                self.file_table.item(row, 3).setToolTip(message)
        self._log(f"{state}: {message}" if message else state)
        if state in ("Done", "Error", "Cancelled"):
            self.progress.setValue(max(self.progress.value(), (index + 1) * 100))

    def _on_item_progress(self, index, done, count):
        value = index * 100 + int(100 * done / max(1, count))
        self.progress.setValue(max(self.progress.value(), value))

    def _on_completed(self, result):
        self._job_result = result
        ok, bad = len(result["succeeded"]), len(result["failed"])
        self._log(f"Özet: {ok} başarılı, {bad} hatalı" +
                  (", iptal edildi." if result["cancelled"] else "."))
        for item in result["failed"]:
            self._log(f"HATA: {', '.join(os.path.basename(p) for p in item['inputs'])}: {item['error']}")
        self.open_folder_button.setEnabled(bool(result["outputs"]))
        if result["cancelled"]:
            self._log("İptal edilen mevcut dosyanın tamamlanmamış çıktıları temizlendi.")

    def _on_job_finished(self):
        self.cancel_button.setEnabled(False)
        self._set_inputs_enabled(True)
        self._job = None
        self._update_run_state()
        if self._close_after_job:
            self._close_after_job = False
            self.close()

    def _set_inputs_enabled(self, enabled):
        self.forms.setEnabled(enabled)
        for widget in (self.tool_list, self.search, self.add_files_button, self.add_folder_button,
                       self.remove_button, self.current_button, self.configure_merge_button,
                       self.file_table, self.output_dir, self.output_button, self.run_button):
            widget.setEnabled(enabled)

    def _cancel(self):
        if self._job and self._job.isRunning():
            self._job.cancel()
            self.cancel_button.setEnabled(False)
            self._log("İptal istendi; geçerli dosya güvenle durduruluyor…")

    def _show_capabilities(self):
        from core.capabilities import report_text

        QMessageBox.information(self, "Bağımlılık durumu", report_text())

    def _open_output_folder(self):
        folder = self.output_dir.text().strip()
        if folder and os.path.isdir(folder):
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def _log(self, message):
        self.log.appendPlainText(message)

    def _update_run_state(self):
        if hasattr(self, "run_button"):
            self.run_button.setEnabled(bool(self.files) and not (self._job and self._job.isRunning()))

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        self._add_paths([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()])
        event.acceptProposedAction()

    def closeEvent(self, event):
        if self._job and self._job.isRunning():
            self._close_after_job = True
            self._cancel()
            event.ignore()
            return
        super().closeEvent(event)
