"""Last answers, stored only on this computer (images are not saved)."""
import json
import os
import tempfile
from pathlib import Path

from PySide6 import QtCore

LIMIT = 50


def _valid_item(entry):
    """Return a normalized history item, or None for a malformed entry."""
    if not isinstance(entry, dict):
        return None
    question = entry.get("question")
    answer = entry.get("answer")
    mode = entry.get("mode", "explain")
    question_type = entry.get("type", "")
    if not isinstance(question, str) or not isinstance(answer, str):
        return None
    if not isinstance(mode, str) or not isinstance(question_type, str):
        return None
    return {"question": question, "answer": answer, "mode": mode,
            "type": question_type}


class History:
    def __init__(self, path: Path | None = None):
        base = QtCore.QStandardPaths.writableLocation(
            QtCore.QStandardPaths.StandardLocation.GenericDataLocation)
        self.path = path or Path(base) / "StudyHelper" / "history.json"
        self.items = self._load()

    def _load(self):
        """Read saved items, skipping anything with a wrong shape."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        items = []
        for entry in data:
            item = _valid_item(entry)
            if item is not None:
                items.append(item)
        return items[:LIMIT]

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
        """Write atomically (temp file in the same folder + os.replace)."""
        temp_path = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_path = tempfile.mkstemp(
                dir=str(self.path.parent), prefix=".history-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.items, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, self.path)
            temp_path = None
        except OSError:
            pass  # history is optional; never break answering
        finally:
            if temp_path is not None:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass
