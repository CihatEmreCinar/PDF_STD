import io


def _require(module, package, feature):
    try:
        return __import__(module, fromlist=["*"])
    except ImportError:
        raise RuntimeError(f"{feature} requires {package}. Install it with `pip install {package}`.") from None


def pdf_to_xlsx(src, dst, password=None, cancel=None, progress=None):
    """Extract detected tables into separate worksheets; report a clear empty result."""
    pdfplumber = _require("pdfplumber", "pdfplumber", "PDF-to-Excel conversion")
    openpyxl = _require("openpyxl", "openpyxl", "PDF-to-Excel conversion")
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    found = 0
    with pdfplumber.open(src, password=password or "") as pdf:
        total = len(pdf.pages)
        for page_number, page in enumerate(pdf.pages, start=1):
            if cancel and cancel.is_set():
                raise InterruptedError("Cancelled")
            for table in page.extract_tables() or []:
                rows = [row for row in table if row and any(cell is not None for cell in row)]
                if not rows:
                    continue
                found += 1
                sheet = workbook.create_sheet(f"Page {page_number} Table {found}"[:31])
                for row in rows:
                    sheet.append([cell or "" for cell in row])
                sheet.freeze_panes = "A2"
            if progress:
                progress(page_number, total)
    if not found:
        raise ValueError("No tables were detected in this PDF. No workbook was created.")
    workbook.save(dst)
    check = openpyxl.load_workbook(dst, read_only=True)
    try:
        if not check.sheetnames:
            raise ValueError("The generated workbook contains no worksheets.")
    finally:
        check.close()
    return found


def pdf_to_pptx(src, dst, password=None, dpi=150, cancel=None, progress=None):
    """Create one page-sized slide per PDF page, preserving each page's aspect ratio."""
    from core.pdf_renderer import PdfRenderer

    pptx = _require("pptx", "python-pptx", "PDF-to-PowerPoint conversion")
    presentation = pptx.Presentation()
    renderer = PdfRenderer(src, password)
    try:
        if not len(renderer):
            raise ValueError("The PDF contains no pages.")
        first_w, first_h = renderer.page_size(0)
        slide_h = 9144000
        presentation.slide_height = slide_h
        presentation.slide_width = int(slide_h * first_w / first_h)
        blank = presentation.slide_layouts[6]
        total = len(renderer)
        for index in range(total):
            if cancel and cancel.is_set():
                raise InterruptedError("Cancelled")
            slide = presentation.slides.add_slide(blank)
            page_w, page_h = renderer.page_size(index)
            image = renderer.render(index, int(dpi) / 72).convert("RGB")
            buffer = io.BytesIO()
            image.save(buffer, "PNG")
            buffer.seek(0)
            slide_w, slide_h_actual = presentation.slide_width, presentation.slide_height
            scale = min(slide_w / page_w, slide_h_actual / page_h)
            width, height = int(page_w * scale), int(page_h * scale)
            left, top = (slide_w - width) // 2, (slide_h_actual - height) // 2
            slide.shapes.add_picture(buffer, left, top, width=width, height=height)
            if progress:
                progress(index + 1, total)
        presentation.save(dst)
    finally:
        renderer.close()
    verify = pptx.Presentation(dst)
    if len(verify.slides) != total:
        raise ValueError("The generated presentation failed validation.")
    return len(verify.slides)
