def pdf_to_docx(src, dst):
    try:
        from pdf2docx import Converter
    except ImportError:
        raise RuntimeError("pdf2docx is not installed.\n\n    pip install pdf2docx\n\n"
                           "Note: it depends on PyMuPDF (AGPL-3.0).") from None
    cv = Converter(src)
    try:
        cv.convert(dst)
    finally:
        cv.close()