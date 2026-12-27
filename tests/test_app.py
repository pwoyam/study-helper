import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from PySide6 import QtCore, QtGui, QtWidgets

from answer_window import DARK, LIGHT, AnswerWindow, _color
from capture import ScreenCapture, _Overlay, crop_png
from gemini_client import GeminiClient, GeminiError
from history import History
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


def tiny_png():
    pixmap = QtGui.QPixmap(48, 32)
    pixmap.fill(QtGui.QColor("#0a6fe0"))
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    return bytes(buffer.data())


class ClientTests(unittest.TestCase):
    def test_sends_image_and_skips_thoughts(self):
        client, sent = client_returning(
            200, reply({"text": "hmm", "thought": True}, {"text": "B"})
        )
        self.assertEqual(client.ask(image_png=b"png", mode="answer"), "B")
        self.assertIn("inline_data", sent[0]["contents"][0]["parts"][1])

    def test_truncated_answer_is_flagged(self):
        client, _ = client_returning(200, reply({"text": "x"}, reason="MAX_TOKENS"))
        self.assertIn("⚠️", client.ask(text="q"))

    def test_errors(self):
        for status, body in [(429, {}), (500, {}), (200, {}), (200, reply())]:
            client, _ = client_returning(status, body)
            with self.assertRaises(GeminiError):
                client.ask(text="q")

    def test_candidate_without_content_is_friendly_error(self):
        client, _ = client_returning(200, {"candidates": [{"finishReason": "SAFETY"}]})
        with self.assertRaises(GeminiError):
            client.ask(text="q")

    def test_http_errors_are_friendly_persian_without_raw_body(self):
        html = "<!DOCTYPE html><html><title>Error 403 (Forbidden)</title></html>"

        def handler(request):
            return httpx.Response(403, text=html,
                                  headers={"content-type": "text/html"})

        client = GeminiClient("key", transport=httpx.MockTransport(handler))
        with self.assertRaises(GeminiError) as caught:
            client.ask(text="q")
        message = str(caught.exception)
        self.assertNotIn("<", message)
        self.assertNotIn("DOCTYPE", message)
        self.assertIn("دسترسی کلید API رد شد", caught.exception.title)
        self.assertTrue(caught.exception.hint)

    def test_error_mapping_covers_common_statuses(self):
        for status in (400, 401, 403, 404, 429, 500, 503, 418):
            client, _ = client_returning(status, {"error": {"message": "x"}})
            with self.assertRaises(GeminiError) as caught:
                client.ask(text="q")
            self.assertTrue(caught.exception.title)
            self.assertNotIn("{", str(caught.exception))

    def test_network_error_hides_raw_exception(self):
        def handler(request):
            raise httpx.ConnectError("secret-host unreachable", request=request)

        client = GeminiClient("key", transport=httpx.MockTransport(handler))
        with self.assertRaises(GeminiError) as caught:
            client.ask(text="q")
        self.assertNotIn("secret-host", str(caught.exception))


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
        self.assertEqual(got, ["answer"])


    def test_follow_up_keeps_context_and_new_question_clears(self):
        client, sent = client_returning(200, reply({"text": "پاسخ اول"}))
        helper = StudyHelper(client=client)
        helper.ask_text("سؤال اول", "explain")
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertTrue(helper.window.new_btn.isVisibleTo(helper.window))
        helper.ask_text("چرا؟", "explain")
        self.assertTrue(wait_until(lambda: not helper.busy))
        contents = sent[1]["contents"]
        self.assertEqual(contents[0]["parts"][0]["text"], "سؤال اول")
        self.assertEqual(contents[1]["parts"][0]["text"], "پاسخ اول")
        helper.window._on_new_question()
        self.assertEqual(helper._context, [])
        helper.ask_text("سؤال تازه", "answer")
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertEqual(len(sent[2]["contents"]), 1)

    def test_steps_mode_button(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        helper.window.mode_buttons["steps"].click()
        self.assertEqual(helper.window.mode, "steps")

    def test_segmented_segments_are_equal_and_inside_track(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        window = helper.window
        window.resize(400, 580)
        window.show()
        APP.processEvents()
        widths = [b.width() for b in window.segmented.buttons]
        self.assertLessEqual(max(widths) - min(widths), 1)
        pill = window.segmented._pill
        self.assertGreaterEqual(pill.left(), 2)
        self.assertLessEqual(pill.right(), window.segmented.width() - 2)
        # RTL: first mode ("answer") sits at the right.
        self.assertGreater(window.mode_buttons["answer"].x(),
                           window.mode_buttons["steps"].x())
        window.hide()

    def test_error_state_shows_title_and_hint_not_raw_html(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        helper.window.set_error(
            "دسترسی کلید API رد شد\nدر Google AI Studio بررسی کنید.")
        self.assertEqual(helper.window.card_stack.currentIndex(), 2)
        self.assertEqual(helper.window.error_title.text(),
                         "دسترسی کلید API رد شد")
        self.assertIn("Google AI Studio", helper.window.error_hint.text())
        helper.window.set_error("(403) <!DOCTYPE html><html>boom</html>")
        self.assertNotIn("<", helper.window.error_title.text())

    def test_placeholder_has_no_bidi_mixing(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        self.assertNotIn("Enter", helper.window.input.placeholderText())
        helper.window.set_follow_up(True)
        self.assertNotIn("Enter", helper.window.input.placeholderText())

    def test_model_type_tag_sets_chip_and_is_hidden_in_answer(self):
        client, sent = client_returning(
            200, reply({"text": "2x\n\nچون توان پایین می‌آید.\n[[type: math]]"}))
        helper = StudyHelper(client=client)
        helper.ask_text("مشتق x² چیست؟", "explain")
        self.assertTrue(wait_until(lambda: not helper.busy))
        window = helper.window
        self.assertEqual(window.type_chip.text(), "ریاضی")
        self.assertFalse(window.type_chip.isHidden())
        self.assertNotIn("[[type", window.text.toPlainText())
        self.assertEqual(window.text.toPlainText().strip(),
                         "2x\nچون توان پایین می‌آید.")
        self.assertEqual(helper.history.items[0]["type"], "math")

    def test_question_type_detected_from_text_during_loading(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        window = helper.window
        window.set_loading("multiple_choice")
        self.assertEqual(window.type_chip.text(), "تستی")
        self.assertFalse(window.type_chip.isHidden())
        window.set_loading("unknown")
        self.assertTrue(window.type_chip.isHidden())

    def test_history_reopen_restores_type_chip(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        with tempfile.TemporaryDirectory() as folder:
            helper.history = History(Path(folder) / "h.json")
            helper.history.add("print(2+2)", "4", "answer", "code")
            helper.window.show_history(helper.history)
            row = helper.window.history_list.item(0)
            helper.window._open_item(row)
            self.assertEqual(helper.window.type_chip.text(), "کد")
            self.assertEqual(helper.window.card_stack.currentIndex(), 3)

    def test_copy_direct_answer_and_full_answer(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        window = helper.window
        window.set_answer("✅ پاسخ: گزینهٔ ب\n\nتوضیح کامل", "explain",
                          question_type="multiple_choice")
        window.copy_answer_btn.click()
        self.assertEqual(QtWidgets.QApplication.clipboard().text(),
                         "گزینهٔ ب")
        self.assertEqual(window.status.text(), "پاسخ کپی شد")
        window.copy_btn.click()
        self.assertEqual(QtWidgets.QApplication.clipboard().text(),
                         "✅ پاسخ: گزینهٔ ب\nتوضیح کامل")
        self.assertEqual(window.status.text(), "کپی شد")

    def test_error_hides_copy_buttons(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        window = helper.window
        window.set_answer("✅ پاسخ: ب", "explain", "multiple_choice")
        window.set_error("خطا\nدوباره تلاش کنید")
        self.assertTrue(window.copy_answer_btn.isHidden())
        self.assertTrue(window.copy_btn.isHidden())

    def test_capture_preview_chip_and_new_question_clears_it(self):
        client, sent = client_returning(200, reply({"text": "جواب تصویر"}))
        helper = StudyHelper(client=client)
        helper._on_captured(tiny_png())
        self.assertTrue(wait_until(lambda: not helper.busy))
        chip = helper.window.image_chip
        self.assertIsNotNone(chip._pixmap)
        self.assertFalse(chip.isHidden())
        self.assertIn("inline_data", sent[0]["contents"][-1]["parts"][1])
        helper.window._on_new_question()
        self.assertIsNone(chip._pixmap)
        self.assertTrue(chip.isHidden())
        helper.window.hide()

    def test_pin_toggle_controls_stays_on_top(self):
        window = AnswerWindow()
        self.assertTrue(window.is_pinned)
        self.assertTrue(window.windowFlags() & QtCore.Qt.WindowType.WindowStaysOnTopHint)
        window.pin_btn.click()
        self.assertFalse(window.is_pinned)
        self.assertFalse(window.windowFlags() & QtCore.Qt.WindowType.WindowStaysOnTopHint)
        window.pin_btn.click()
        self.assertTrue(window.is_pinned)
        self.assertTrue(window.windowFlags() & QtCore.Qt.WindowType.WindowStaysOnTopHint)

    def test_theme_tokens_switch_light_and_dark(self):
        window = AnswerWindow()
        window.set_theme("dark")
        self.assertEqual(window.tokens, DARK)
        window.set_theme("light")
        self.assertEqual(window.tokens, LIGHT)

    def test_color_parser_handles_css_rgba(self):
        color = _color("rgba(0,0,0,0.08)")
        self.assertTrue(color.isValid())
        self.assertEqual((color.red(), color.green(), color.blue()),
                         (0, 0, 0))
        self.assertEqual(color.alpha(), 20)
        self.assertEqual(_color("#0a6fe0").blue(), 224)

    def test_input_placeholder_is_right_aligned_and_spinner_is_coarse(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        option = helper.window.input.document().defaultTextOption()
        self.assertTrue(option.alignment() & QtCore.Qt.AlignmentFlag.AlignRight)
        self.assertGreaterEqual(helper.window.spinner._timer.interval(), 40)

    def test_input_direction_adapts_after_typing(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        helper.window.input.setPlainText("English question")
        APP.processEvents()
        option = helper.window.input.document().defaultTextOption()
        self.assertEqual(option.textDirection(),
                         QtCore.Qt.LayoutDirection.LayoutDirectionAuto)
        helper.window.input.clear()
        APP.processEvents()
        option = helper.window.input.document().defaultTextOption()
        self.assertEqual(option.textDirection(),
                         QtCore.Qt.LayoutDirection.RightToLeft)

    def test_simplify_keeps_original_question_and_repeats_cleanly(self):
        client, sent = client_returning(200, reply({"text": "جواب"}))
        helper = StudyHelper(client=client)
        helper.ask_text("سؤال اصلی", "explain")
        self.assertTrue(wait_until(lambda: not helper.busy))
        helper.simplify()
        self.assertTrue(wait_until(lambda: not helper.busy))
        helper.simplify()
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertIn("Explain much more simply",
                      sent[1]["contents"][-1]["parts"][0]["text"])
        self.assertEqual(sent[2]["contents"][-1]["parts"][0]["text"].count(
            "Explain much more simply"), 1)
        self.assertEqual(helper.history.items[0]["question"], "سؤال اصلی")
        self.assertEqual(helper.history.items[0]["mode"], "steps")




class CaptureTests(unittest.TestCase):
    def make_overlay(self, events):
        pixmap = QtGui.QPixmap(200, 100)
        pixmap.fill(QtGui.QColor("#0a6fe0"))
        return _Overlay([(QtCore.QRect(0, 0, 200, 100), pixmap)],
                        lambda image: events.append(image))

    def drag(self, overlay, start, end):
        for kind, point in ((QtCore.QEvent.Type.MouseButtonPress, start),
                            (QtCore.QEvent.Type.MouseMove, end),
                            (QtCore.QEvent.Type.MouseButtonRelease, end)):
            QtWidgets.QApplication.sendEvent(overlay, QtGui.QMouseEvent(
                kind, QtCore.QPointF(point), QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.KeyboardModifier.NoModifier))

    def test_drag_selects_region_as_png(self):
        events = []
        overlay = self.make_overlay(events)
        self.drag(overlay, QtCore.QPoint(10, 10), QtCore.QPoint(110, 60))
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0].startswith(b"\x89PNG"))

    def test_tiny_drag_and_escape_cancel(self):
        events = []
        overlay = self.make_overlay(events)
        self.drag(overlay, QtCore.QPoint(10, 10), QtCore.QPoint(12, 12))
        self.assertEqual(events, [b""])
        overlay = self.make_overlay(events)
        QtWidgets.QApplication.sendEvent(overlay, QtGui.QKeyEvent(
            QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_Escape,
            QtCore.Qt.KeyboardModifier.NoModifier))
        self.assertEqual(events, [b"", b""])

    def test_crop_png_bounds(self):
        pixmap = QtGui.QPixmap(50, 50)
        pixmap.fill(QtGui.QColor("red"))
        self.assertTrue(crop_png(pixmap, QtCore.QRect(0, 0, 20, 20)))
        self.assertEqual(crop_png(pixmap, QtCore.QRect(0, 0, 4, 4)), b"")


if __name__ == "__main__":
    unittest.main()
