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
