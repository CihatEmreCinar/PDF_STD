import functools
import threading
import types

# PDFium is not thread-safe: every use goes through this single lock.
LOCK = threading.RLock()


def locked(fn):
    @functools.wraps(fn)
    def wrapper(*a, **k):
        with LOCK:
            return fn(*a, **k)
    return wrapper


def guard_module(mod):
    """Wrap every function defined in `mod` with the PDFium lock (idempotent)."""
    if getattr(mod, "_pdfium_guarded", False):
        return
    for name, obj in list(vars(mod).items()):
        if isinstance(obj, types.FunctionType) and obj.__module__ == mod.__name__:
            setattr(mod, name, locked(obj))
    mod._pdfium_guarded = True