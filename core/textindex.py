import re
import threading

_TURKISH_I = str.maketrans({"İ": "i", "I": "i", "ı": "i"})


def fold(text: str) -> str:
    """Fold case and Turkish i variants without changing character offsets."""
    translated = text.translate(_TURKISH_I)
    return "".join(lowered if len(lowered := char.lower()) == 1 else char for char in translated)


class TextIndex:
    """Per-document text cache. Search does not access the PDF after indexing."""

    def __init__(self, renderer):
        self.r = renderer
        self.raw = None
        self.folded = None
        self._lock = threading.Lock()

    @property
    def ready(self) -> bool:
        return self.raw is not None

    def build(self):
        with self._lock:
            if self.raw is not None:
                return
            raw = []
            for i in range(len(self.r)):
                if self.r.closed:
                    return
                try:
                    raw.append(self.r.text(i))
                except Exception as exc:
                    raise RuntimeError(f"Failed to index page {i + 1}: {exc}") from exc
            if self.r.closed:
                return
            self.folded = [fold(page) for page in raw]
            self.raw = raw

    @staticmethod
    def _word_char(char):
        return char.isalnum() or char == "_"

    @classmethod
    def _word_ok(cls, text, pos, size):
        before = pos == 0 or not cls._word_char(text[pos - 1])
        after = pos + size >= len(text) or not cls._word_char(text[pos + size])
        return before and after

    def find(self, term, match_case=False, whole_word=False, regex=False, limit=20000):
        """Return (page, start, length) matches in reading order."""
        if not self.ready or not term:
            return []

        pages = self.raw if match_case else self.folded
        flags = 0 if match_case else re.IGNORECASE
        if regex:
            pattern = re.compile(term, flags)
            results = []
            for page_index, text in enumerate(pages):
                for match in pattern.finditer(text):
                    if match.end() == match.start():
                        continue
                    if whole_word and not self._word_ok(text, match.start(), match.end() - match.start()):
                        continue
                    results.append((page_index, match.start(), match.end() - match.start()))
                    if len(results) >= limit:
                        return results
            return results

        needle = term if match_case else fold(term)
        if not needle:
            return []
        size = len(needle)
        results = []
        for page_index, text in enumerate(pages):
            pos = text.find(needle)
            while pos != -1:
                if not whole_word or self._word_ok(text, pos, size):
                    results.append((page_index, pos, size))
                    if len(results) >= limit:
                        return results
                pos = text.find(needle, pos + size)
        return results
