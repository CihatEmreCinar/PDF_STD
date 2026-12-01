from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage

from utils.qt_utils import pil_to_qimage


class _Sig(QObject):
    done = Signal(object, QImage)


class _Job(QRunnable):
    def __init__(self, renderer, page, scale, dpr, tag, sig):
        super().__init__()
        self.r, self.page, self.scale, self.dpr, self.tag, self.sig = renderer, page, scale, dpr, tag, sig

    def run(self):
        try:
            if self.r.closed:
                return
            image = pil_to_qimage(self.r.render(self.page, self.scale))
            image.setDevicePixelRatio(self.dpr)
            self.sig.done.emit(self.tag, image)
        except Exception:
            self.sig.done.emit(self.tag, QImage())


class RenderPool(QObject):
    """Single background render thread; callbacks run on the GUI thread."""

    def __init__(self):
        super().__init__()
        self._pool = QThreadPool()
        self._pool.setMaxThreadCount(1)
        self._sig = _Sig()
        self._sig.done.connect(self._on_done)
        self._cbs = {}
        self._n = 0

    def request(self, renderer, page, scale, cb, dpr=1.0):
        self._n += 1
        self._cbs[self._n] = cb
        self._pool.start(_Job(renderer, page, scale * dpr, dpr, self._n, self._sig))

    def clear(self):
        self._pool.clear()
        self._cbs.clear()

    def _on_done(self, tag, img):
        cb = self._cbs.pop(tag, None)
        if cb:
            cb(img)