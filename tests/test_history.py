import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from history import LIMIT, History


class HistoryTests(unittest.TestCase):
    def test_persists_newest_first_and_clears(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "h.json"
            history = History(path)
            for number in range(LIMIT + 2):
                history.add(str(number), "a", "quick")
            reloaded = History(path)
            self.assertEqual(len(reloaded.items), LIMIT)
            self.assertEqual(reloaded.items[0]["question"], str(LIMIT + 1))
            reloaded.clear()
            self.assertEqual(History(path).items, [])

    def test_question_type_is_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "h.json"
            history = History(path)
            history.add("2+2", "4", "explain", "math")
            self.assertEqual(History(path).items[0]["type"], "math")

    def test_malformed_entries_are_skipped_not_fatal(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "h.json"
            path.write_text(json.dumps([
                {"q": 1},
                "not a dict",
                {"question": "ok", "answer": "a", "mode": "explain",
                 "type": "math"},
                {"question": "no answer"},
                {"question": 3, "answer": "a", "mode": "explain"},
            ]), encoding="utf-8")
            history = History(path)
            self.assertEqual(len(history.items), 1)
            self.assertEqual(history.items[0]["question"], "ok")
            self.assertEqual(history.items[0]["type"], "math")

    def test_non_list_json_is_ignored(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "h.json"
            for payload in ({"question": "x"}, "text", 3, None):
                path.write_text(json.dumps(payload), encoding="utf-8")
                self.assertEqual(History(path).items, [])

    def test_save_is_atomic_and_leaves_no_temp_files(self):
        with tempfile.TemporaryDirectory() as folder:
            folder_path = Path(folder)
            path = folder_path / "h.json"
            history = History(path)
            history.add("q", "a", "explain", "math")
            self.assertEqual(
                sorted(entry.name for entry in folder_path.iterdir()),
                ["h.json"])
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved[0]["question"], "q")
