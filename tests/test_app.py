import json
import os
import sys
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from PySide6 import QtCore, QtGui, QtWidgets

from capture import ScreenCapture
from gemini_client import GeminiClient, GeminiError
from main import StudyHelper

QtCore.QStandardPaths.setTestModeEnabled(True)
APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def client_returning(status, body):
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(status, json=body)

    return GeminiClient("key", transport=httpx.MockTransport(handler)), requests


def reply(*parts, reason="STOP"):
    return {"candidates": [{"content": {"parts": list(parts)}, "finishReason": reason}]}


def wait_until(condition, timeout=5):
    end = time.time() + timeout
    while not condition() and time.time() < end:
        APP.processEvents()
        time.sleep(0.01)
    return condition()


class ClientTests(unittest.TestCase):
    def test_sends_image_and_skips_thoughts(self):
        client, sent = client_returning(
            200, reply({"text": "hmm", "thought": True}, {"text": "B"})
        )
        self.assertEqual(client.ask(image_png=b"png", mode="quick"), "B")
        self.assertIn("inline_data", sent[0]["contents"][0]["parts"][1])

    def test_truncated_answer_is_flagged(self):
        client, _ = client_returning(200, reply({"text": "x"}, reason="MAX_TOKENS"))
        self.assertIn("⚠️", client.ask(text="q"))

    def test_errors(self):
        for status, body in [(429, {}), (500, {}), (200, {}), (200, reply())]:
            client, _ = client_returning(status, body)
            with self.assertRaises(GeminiError):
                client.ask(text="q")


class AppTests(unittest.TestCase):
    def test_text_question_round_trip(self):
        client, sent = client_returning(200, reply({"text": "پاسخ"}))
        helper = StudyHelper(client=client)
        helper.window.input.setPlainText("سوال")
        helper.window.send_btn.click()
        self.assertTrue(helper.busy)
        helper.window.input.setPlainText("second")
        helper.window._on_send()
        self.assertEqual(helper.window.input.toPlainText(), "second")
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertEqual(helper.window.text.toPlainText(), "پاسخ")
        self.assertEqual(len(sent), 1)

    def test_persian_answer_is_right_to_left(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        helper.window.set_answer("**پاسخ** درست است.\n\nEnglish line")
        document = helper.window.text.document()
        self.assertEqual(
            document.firstBlock().textDirection(), QtCore.Qt.LayoutDirection.RightToLeft
        )
        self.assertEqual(
            document.lastBlock().textDirection(), QtCore.Qt.LayoutDirection.LeftToRight
        )

    def test_enter_sends_selected_mode(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        got = []
        helper.window.text_submitted.disconnect()
        helper.window.text_submitted.connect(lambda t, m: got.append(m))
        helper.window.short_btn.click()
        helper.window.input.setPlainText("q")
        QtWidgets.QApplication.sendEvent(helper.window.input, QtGui.QKeyEvent(
            QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_Return,
            QtCore.Qt.KeyboardModifier.NoModifier,
        ))
        self.assertEqual(got, ["quick"])


class CaptureTests(unittest.TestCase):
    def run_capture(self, script):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder) / "fake"
            program.write_text(f"#!/bin/sh\n{script}\n")
            program.chmod(0o755)
            capture, events = ScreenCapture(str(program)), []
            capture.captured.connect(lambda b: events.append(("ok", bytes(b))))
            capture.cancelled.connect(lambda: events.append(("cancel",)))
            capture.failed.connect(lambda m: events.append(("fail",)))
            capture.start()
            self.assertTrue(wait_until(lambda: events))
            return events

    def test_outcomes(self):
        self.assertEqual(self.run_capture('printf data > "$3"'), [("ok", b"data")])
        self.assertEqual(self.run_capture("exit 1"), [("cancel",)])
        self.assertEqual(self.run_capture("echo denied >&2; exit 1"), [("fail",)])


if __name__ == "__main__":
    unittest.main()
