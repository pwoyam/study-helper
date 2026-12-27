import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from PySide6 import QtCore, QtGui, QtWidgets

import capture
from answer_window import DARK, LIGHT, AnswerWindow, _color
from capture import _Overlay, crop_png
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

    def test_location_not_supported_is_region_error_not_api_key(self):
        body = {"error": {
            "code": 400,
            "message": "User location is not supported for the API use.",
            "status": "FAILED_PRECONDITION",
        }}
        client, _ = client_returning(400, body)
        with self.assertRaises(GeminiError) as caught:
            client.ask(text="q")
        error = caught.exception
        self.assertNotIn("User location", str(error))
        self.assertNotIn("کلید API اشتباه", str(error))
        self.assertIn("منطقه", error.title + error.hint)

    def test_plain_400_still_points_to_the_api_key(self):
        body = {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                          "message": "API key not valid."}}
        client, _ = client_returning(400, body)
        with self.assertRaises(GeminiError) as caught:
            client.ask(text="q")
        self.assertIn("کلید API", str(caught.exception))

    def test_client_creation_with_socks5_proxy_does_not_crash(self):
        env = {"ALL_PROXY": "socks5://127.0.0.1:1080",
               "all_proxy": "socks5://127.0.0.1:1080"}
        with mock.patch.dict(os.environ, env):
            client = GeminiClient("key")
        client._http.close()

    def test_unsupported_socks_scheme_is_a_friendly_error(self):
        env = {"ALL_PROXY": "socks://127.0.0.1:1080",
               "all_proxy": "socks://127.0.0.1:1080"}
        with mock.patch.dict(os.environ, env):
            with self.assertRaises(GeminiError) as caught:
                GeminiClient("key")
        self.assertIn("پروکسی", str(caught.exception))

    def test_empty_answer_at_token_limit_mentions_the_limit(self):
        client, _ = client_returning(200, reply(reason="MAX_TOKENS"))
        with self.assertRaises(GeminiError) as caught:
            client.ask(text="q")
        self.assertIn("سقف طول", str(caught.exception))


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

    def test_follow_up_and_simplify_after_image_keep_inline_data(self):
        client, sent = client_returning(200, reply({"text": "ب"}))
        helper = StudyHelper(client=client)
        helper._on_captured(tiny_png())
        self.assertTrue(wait_until(
            lambda: len(sent) == 1
            and helper.window.card_stack.currentIndex() == 3))
        self.assertIn("inline_data", sent[0]["contents"][-1]["parts"][1])
        helper.ask_text("چرا؟", "explain")
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertTrue(any("inline_data" in part
                            for part in sent[1]["contents"][-1]["parts"]))
        # History title is the follow-up text, not the image placeholder.
        self.assertEqual(helper.history.items[0]["question"], "چرا؟")
        self.assertEqual(helper.history.items[1]["question"], "سؤال از تصویر")
        helper.simplify()
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertTrue(any("inline_data" in part
                            for part in sent[2]["contents"][-1]["parts"]))
        # Opening a history item starts a fresh thread: no image is attached.
        helper.window.show_history(helper.history)
        helper.window._open_item(helper.window.history_list.item(0))
        helper.ask_text("سؤال بعد از تاریخچه", "explain")
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertFalse(any("inline_data" in part
                             for part in sent[3]["contents"][-1]["parts"]))
        # «سؤال جدید» clears the thread image too.
        helper.window._on_new_question()
        helper.ask_text("سؤال متنی", "explain")
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertFalse(any("inline_data" in part
                             for part in sent[4]["contents"][-1]["parts"]))
        helper.window.hide()

    def test_markdown_keeps_math_html_and_dunders_intact(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        window = helper.window
        text = ("✅ پاسخ: 2*3*4 = 24\n\nتگ <div> چیست؟ و __init__\n\n"
                "```python\nprint(2*3)\n```")
        window.set_answer(text, "explain")
        shown = window.text.toPlainText()
        self.assertIn("2*3*4 = 24", shown)
        self.assertIn("<div>", shown)
        self.assertIn("__init__", shown)
        self.assertIn("print(2*3)", shown)
        window.copy_btn.click()
        copied = QtWidgets.QApplication.clipboard().text()
        self.assertIn("2*3*4 = 24", copied)
        self.assertIn("<div>", copied)
        self.assertIn("__init__", copied)
        # Intentional **bold** from the model still renders as bold text.
        window.set_answer("**پاسخ:** 4", "explain")
        plain = window.text.toPlainText()
        self.assertNotIn("**", plain)
        self.assertIn("پاسخ: 4", plain)

    def test_failed_follow_up_restores_new_button_input_and_retry(self):
        calls = []

        def handler(request):
            calls.append(json.loads(request.content))
            if len(calls) == 1:
                return httpx.Response(200, json=reply({"text": "جواب اول"}))
            if len(calls) == 2:
                return httpx.Response(500, json={"error": {"message": "x"}})
            return httpx.Response(200, json=reply({"text": "جواب دوم"}))

        client = GeminiClient("key", transport=httpx.MockTransport(handler))
        helper = StudyHelper(client=client)
        helper.ask_text("سؤال اول", "explain")
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertTrue(helper.window.new_btn.isVisibleTo(helper.window))
        helper.window.input.setPlainText("چرا؟")
        helper.window._on_send()
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertEqual(helper.window.card_stack.currentIndex(), 2)
        self.assertTrue(helper.window.new_btn.isVisibleTo(helper.window))
        self.assertEqual(helper.window.input.toPlainText(), "چرا؟")
        self.assertFalse(helper.window.retry_btn.isHidden())
        helper.window.retry_btn.click()
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertEqual(len(calls), 3)
        self.assertEqual(helper.window.card_stack.currentIndex(), 3)
        self.assertEqual(helper.window.text.toPlainText().strip(), "جواب دوم")

    def test_first_question_failure_offers_retry_and_restores_text(self):
        calls = []

        def handler(request):
            calls.append(1)
            if len(calls) == 1:
                return httpx.Response(503, json={"error": {"message": "busy"}})
            return httpx.Response(200, json=reply({"text": "جواب"}))

        client = GeminiClient("key", transport=httpx.MockTransport(handler))
        helper = StudyHelper(client=client)
        helper.ask_text("سؤال اول", "explain")
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertTrue(helper.window.new_btn.isHidden())
        self.assertEqual(helper.window.input.toPlainText(), "سؤال اول")
        self.assertFalse(helper.window.retry_btn.isHidden())
        helper.window.retry_btn.click()
        self.assertTrue(wait_until(lambda: not helper.busy))
        self.assertEqual(helper.window.card_stack.currentIndex(), 3)
        self.assertEqual(helper.window.text.toPlainText().strip(), "جواب")
        self.assertTrue(helper.window.new_btn.isVisibleTo(helper.window))

    def test_start_with_broken_proxy_shows_error_instead_of_crashing(self):
        helper = StudyHelper(client=None)
        helper._setup_tray = lambda: None
        env = {"ALL_PROXY": "socks://127.0.0.1:1080",
               "all_proxy": "socks://127.0.0.1:1080"}
        with mock.patch.dict(os.environ, env), \
                mock.patch("keystore.load_key", return_value="key"), \
                mock.patch("hotkeys.register_hotkey",
                           side_effect=ImportError):
            helper.start()
        self.assertIsNone(helper._client)
        self.assertEqual(helper.window.card_stack.currentIndex(), 2)
        self.assertIn("اتصال", helper.window.error_title.text())
        helper.window.hide()

    def test_selection_made_shows_loading_state_immediately(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        helper.window.hide()
        helper._capturing = True
        helper._set_busy(True)
        helper._on_selection_made()
        self.assertTrue(helper.window.isVisible())
        self.assertEqual(helper.window.card_stack.currentIndex(), 1)
        self.assertTrue(helper.busy)
        # Encode failure/cancel after selection must not leave a stuck spinner.
        helper._on_cancelled()
        self.assertEqual(helper.window.card_stack.currentIndex(), 0)
        self.assertFalse(helper.busy)
        helper.window.hide()

    def test_history_screen_ignores_malformed_saved_file(self):
        helper = StudyHelper(client=client_returning(200, {})[0])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "h.json"
            path.write_text(json.dumps([{"q": 1}]), encoding="utf-8")
            helper.history = History(path)
            helper.window.show_history(helper.history)
            self.assertEqual(helper.window.history_list.count(), 0)
            self.assertTrue(helper.window.history_empty.isVisibleTo(helper.window))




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
        self.assertTrue(wait_until(lambda: len(events) == 1))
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

    def test_crop_spans_two_screens(self):
        events = []
        left = QtGui.QPixmap(100, 100)
        left.fill(QtGui.QColor("#ff0000"))
        right = QtGui.QPixmap(100, 100)
        right.fill(QtGui.QColor("#0000ff"))
        overlay = _Overlay([
            (QtCore.QRect(0, 0, 100, 100), left),
            (QtCore.QRect(100, 0, 100, 100), right),
        ], lambda image: events.append(image))
        # 180px selection crossing the border between the two screens.
        self.drag(overlay, QtCore.QPoint(10, 10), QtCore.QPoint(189, 89))
        self.assertTrue(wait_until(lambda: len(events) == 1))
        image = QtGui.QImage()
        self.assertTrue(image.loadFromData(events[0], "PNG"))
        self.assertEqual((image.width(), image.height()), (180, 80))
        self.assertEqual(image.pixelColor(0, 0).name(), "#ff0000")
        self.assertEqual(image.pixelColor(179, 79).name(), "#0000ff")
        self.assertEqual(image.pixelColor(89, 40).name(), "#ff0000")
        self.assertEqual(image.pixelColor(90, 40).name(), "#0000ff")

    def test_release_hides_overlay_before_background_png_encode(self):
        events = []
        pixmap = QtGui.QPixmap(200, 100)
        pixmap.fill(QtGui.QColor("#0a6fe0"))
        overlay = _Overlay([(QtCore.QRect(0, 0, 200, 100), pixmap)],
                           lambda image: events.append(image))
        selected = []
        overlay.selection_made.connect(lambda: selected.append(1))
        overlay.show()
        APP.processEvents()
        self.assertTrue(overlay.isVisible())
        entered, release = threading.Event(), threading.Event()
        worker_threads = []
        real_encode = capture._encode_image

        def slow_encode(image):
            worker_threads.append(threading.get_ident())
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test gate timed out")
            return real_encode(image)

        with mock.patch.object(capture, "_encode_image", slow_encode):
            self.drag(overlay, QtCore.QPoint(10, 10), QtCore.QPoint(110, 60))
            self.assertTrue(entered.wait(2))
            # Overlay is gone and the event loop is free even though the PNG
            # encoder is still blocked in the worker thread.
            self.assertFalse(overlay.isVisible())
            self.assertEqual(selected, [1])
            self.assertFalse(events)
            APP.processEvents()
            self.assertFalse(events)
            self.assertNotEqual(worker_threads[0], threading.main_thread().ident)
            release.set()
            self.assertTrue(wait_until(lambda: len(events) == 1))
        self.assertTrue(events[0].startswith(b"\x89PNG"))

    def test_large_crops_capped_to_1600_and_small_untouched(self):
        big = QtGui.QPixmap(2400, 1200)
        big.fill(QtGui.QColor("#123456"))
        overlay = _Overlay([(QtCore.QRect(0, 0, 2400, 1200), big)],
                           lambda image: None)
        data = overlay._crop(QtCore.QRect(0, 0, 2400, 1200))
        image = QtGui.QImage()
        self.assertTrue(image.loadFromData(data, "PNG"))
        self.assertEqual((image.width(), image.height()), (1600, 800))

        # Retina 2x capture: 1600x800 logical selection is 3200x1600 device px.
        retina = QtGui.QPixmap(3200, 1600)
        retina.fill(QtGui.QColor("#654321"))
        overlay = _Overlay([(QtCore.QRect(0, 0, 1600, 800), retina)],
                           lambda image: None)
        data = overlay._crop(QtCore.QRect(0, 0, 1600, 800))
        image = QtGui.QImage()
        self.assertTrue(image.loadFromData(data, "PNG"))
        self.assertEqual((image.width(), image.height()), (1600, 800))

        # Direct _crop stays synchronous and small crops keep exact size.
        small = QtGui.QPixmap(180, 80)
        small.fill(QtGui.QColor("#0a6fe0"))
        overlay = _Overlay([(QtCore.QRect(0, 0, 180, 80), small)],
                           lambda image: None)
        data = overlay._crop(QtCore.QRect(0, 0, 180, 80))
        image = QtGui.QImage()
        self.assertTrue(image.loadFromData(data, "PNG"))
        self.assertEqual((image.width(), image.height()), (180, 80))

    def test_overlay_paints_selection_region(self):
        events = []
        pixmap = QtGui.QPixmap(200, 100)
        pixmap.fill(QtGui.QColor("#ff0000"))
        overlay = _Overlay([(QtCore.QRect(0, 0, 200, 100), pixmap)],
                           lambda image: events.append(image))
        overlay._set_rect(QtCore.QRect(10, 10, 50, 30))
        canvas = QtGui.QPixmap(200, 100)
        overlay.render(canvas)
        rendered = canvas.toImage()
        # Inside the selection stays full red; outside is dimmed.
        self.assertEqual(rendered.pixelColor(20, 20).red(), 255)
        self.assertLess(rendered.pixelColor(150, 60).red(), 255)


if __name__ == "__main__":
    unittest.main()
