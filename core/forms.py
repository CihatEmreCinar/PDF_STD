from pypdf import PdfReader, PdfWriter


def list_fields(path):
    """[(name, kind, value, extra)] kind: text | check (extra = on-state) | choice (extra = options)."""
    out = []
    for name, f in (PdfReader(path).get_fields() or {}).items():
        ft, v = f.get("/FT"), f.get("/V")
        flags = int(f.get("/Ff", 0) or 0)
        if ft == "/Tx":
            out.append((name, "text", "" if v is None else str(v), None))
        elif ft == "/Btn":
            if flags & (1 << 16):  # push button
                continue
            states = [str(s) for s in (f.get("/_States_") or [])]
            if flags & (1 << 15):  # radio group
                out.append((name, "choice", "" if v is None else str(v), states))
            else:
                on = next((s for s in states if s != "/Off"), "/Yes")
                out.append((name, "check", str(v) == on, on))
        elif ft == "/Ch":
            opts = []
            for o in f.get("/Opt") or []:
                opts.append(str(o[1] if isinstance(o, list) and len(o) > 1 else o))
            out.append((name, "choice", "" if v is None else str(v), opts))
    return out


def fill_fields(src, dst, values):
    w = PdfWriter(clone_from=PdfReader(src))
    for page in w.pages:
        w.update_page_form_field_values(page, values, auto_regenerate=False)
    try:
        w.set_need_appearances_writer(True)
    except Exception:
        pass
    with open(dst, "wb") as f:
        w.write(f)
