"""Last answers, stored only on this computer (images are not saved)."""
import json
from pathlib import Path

from PySide6 import QtCore

LIMIT = 50


class History:
    def __init__(self, path: Path | None = None):
        base = QtCore.QStandardPaths.writableLocation(
            QtCore.QStandardPaths.StandardLocation.GenericDataLocation)
        self.path = path or Path(base) / "StudyHelper" / "history.json"
        try:
            self.items = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.items = []

    def add(self, question: str, answer: str, mode: str,
            question_type: str = ""):
        item = {"question": question, "answer": answer, "mode": mode,
                "type": question_type}
        self.items = [item, *self.items][:LIMIT]
        self._save()

    def clear(self):
        self.items = []
        self._save()

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(self.items, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass  # history is optional; never break answering
