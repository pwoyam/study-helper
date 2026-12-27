import signal
import sys
import threading

from PySide6 import QtCore, QtGui, QtWidgets

import agent
from answer_window import AnswerWindow
import keystore
from capture import ScreenCapture
from gemini_client import GeminiClient, GeminiError
from history import History


def _tray_icon():
    pixmap = QtGui.QPixmap(64, 64)
    pixmap.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(QtGui.QColor("#0a6fe0"))
    painter.drawRoundedRect(4, 4, 56, 56, 14, 14)
    painter.setPen(QtGui.QColor("#ffffff"))
    font = painter.font()
    font.setPixelSize(38)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "?")
    painter.end()
    return QtGui.QIcon(pixmap)


class StudyHelper(QtCore.QObject):
    answered = QtCore.Signal(str, str)  # (text, mode)
    failed = QtCore.Signal(str)

    def __init__(self, client=None, capture=None):
        super().__init__()
        self.window = AnswerWindow()
        self.history = History()
        self._last = {}
        self._last_type = None
        self._context = []  # (question, answer) pairs for follow-ups
        self._thread_image = None  # image that started the current thread
        self._pending_question = ""
        self._pending_has_image = False
        self._pending_restore = ""
        self._failed_attempt = None
        self._client = client
        self._capture = capture or ScreenCapture(parent=self)
        self._mode = "explain"
        self.busy = False
        self._capturing = False
        self._capture_loading_shown = False
        self._hotkey = None
        self._tray = None

        self.window.text_submitted.connect(self.ask_text)
        self.window.capture_requested.connect(self.start_capture)
        self.window.key_saved.connect(self.use_key)
        self.window.simplify_requested.connect(self.simplify)
        self.window.new_question_requested.connect(self.new_question)
        self.window.retry_requested.connect(self.retry_failed)
        self.window.history_requested.connect(
            lambda: self.window.show_history(self.history))
        self._capture.captured.connect(self._on_captured)
        self._capture.cancelled.connect(self._on_cancelled)
        self._capture.failed.connect(self._on_capture_failed)
        if hasattr(self._capture, "selection_made"):
            self._capture.selection_made.connect(self._on_selection_made)
        self.answered.connect(self._on_answer)
        self.failed.connect(self._on_failed)

    def start(self):
        self._place_window()
        self._setup_tray()
        try:
            from hotkeys import HOTKEY_LABEL, register_hotkey

            self._hotkey = register_hotkey(self.start_capture)
            self.window.set_status(f"میانبر سراسری: {HOTKEY_LABEL}")
        except Exception:
            self.window.set_status("میانبر سراسری در دسترس نیست؛ از دکمه استفاده کنید")
        if self._client is None:
            key = keystore.load_key()
            if key:
                try:
                    self._client = GeminiClient(key)
                except GeminiError as exc:
                    self.window.set_error(str(exc))
                except Exception:
                    self.window.set_error(
                        "اتصال به Gemini برقرار نشد\n"
                        "پروکسی/VPN یا اینترنت دستگاه را بررسی کنید و "
                        "برنامه را دوباره باز کنید.")
            else:
                self.window.show_settings()
        self.show_window()

    def _setup_tray(self):
        if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QtWidgets.QSystemTrayIcon(_tray_icon(), self)
        tray.setToolTip("Study Helper")
        menu = QtWidgets.QMenu()
        menu.addAction("نمایش", self.show_window)
        menu.addAction("انتخاب سؤال از صفحه", self.start_capture)
        menu.addSeparator()
        menu.addAction("خروج", QtWidgets.QApplication.quit)
        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: self.show_window()
            if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger
            else None)
        tray.show()
        self._tray = tray

    def use_key(self, key):
        saved = keystore.save_key(key)
        try:
            self._client = GeminiClient(key)
        except GeminiError as exc:
            self.window.show_main()
            self.window.set_error(str(exc), retryable=False)
            return
        self.window.show_main()
        self.window.set_status(
            "کلید ذخیره شد" if saved else "کلید ذخیره نشد؛ فقط تا بستن برنامه فعال است")

    def _place_window(self):
        geo = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        width, height = self.window.width(), self.window.height()
        x = max(geo.left() + 8, geo.right() - width - 16)
        y = min(geo.top() + 40, max(geo.top() + 8,
                                    geo.bottom() - height - 8))
        self.window.move(x, y)

    def show_window(self):
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def on_app_state(self, state):
        # Clicking the Dock icon reopens a closed window (macOS).
        if state == QtCore.Qt.ApplicationState.ApplicationActive and not self._capturing:
            if not self.window.isVisible():
                self.show_window()

    def new_question(self):
        self._context = []
        self._last = {}
        self._thread_image = None
        self._failed_attempt = None

    def start_capture(self):
        if self.busy:
            return
        if self._client is None:
            self.window.show_settings()
            self.show_window()
            return
        self.window.show_main()
        self._mode = self.window.mode
        self._set_busy(True)
        self._capturing = True
        self.window.hide()
        self._capture_loading_shown = False
        # Give the OS time to remove our window from the screen.
        QtCore.QTimer.singleShot(200, self._capture.start)

    def ask_text(self, question, mode):
        if self.busy or self._client is None:
            return
        self._set_busy(True)
        self._ask(mode, text=question, restore_text=question)

    def retry_failed(self):
        """Re-send the last failed ask (button on the error card)."""
        if self.busy or self._client is None or not self._failed_attempt:
            return
        self._set_busy(True)
        self._ask(**self._failed_attempt)

    def simplify(self):
        if self.busy or not self._last:
            return
        self._set_busy(True)
        question = dict(self._last)
        question["text"] = (question.get("text", "") +
                            "\n\nExplain much more simply, for a beginner.").strip()
        self._ask("steps", question.get("text", ""),
                  question.get("image_png"), question_type=self._last_type,
                  display_question=(self._last.get("text") or "سؤال از تصویر"),
                  restore_text="", keep_last=True)

    def _set_busy(self, busy):
        self.busy = busy
        self.window.set_busy(busy)

    def _ask(self, mode, text=None, image_png=None, context=None,
             question_type=None, display_question=None, restore_text=None,
             keep_last=False):
        text = text or ""
        # Follow-ups keep the image that started the thread.
        image_png = image_png or self._thread_image
        question_type = question_type or agent.detect_question_type(text)
        self.window.set_loading(question_type)
        if not keep_last:
            # simplify() keeps the original question as _last so repeated
            # «ساده‌تر بگو» never stacks the suffix.
            self._last = {"text": text, "image_png": image_png}
        self._last_type = question_type
        self._pending_question = (display_question or text
                                  or "سؤال از تصویر")
        # Separate from image_png: a text follow-up to an image thread is not
        # itself an image question (history title / type fallback).
        self._pending_has_image = bool(image_png and not text)
        self._pending_restore = text if restore_text is None else restore_text
        context = list(self._context if context is None else context)
        self._failed_attempt = {
            "mode": mode, "text": text, "image_png": image_png,
            "context": context, "question_type": question_type,
            "display_question": display_question,
            "restore_text": self._pending_restore, "keep_last": keep_last,
        }

        def work():
            try:
                answer = self._client.ask(
                    mode=mode, text=text, image_png=image_png, context=context)
                self.answered.emit(answer, mode)
            except GeminiError as exc:
                self.failed.emit(str(exc))
            except Exception:  # never leave the UI stuck in loading
                self.failed.emit(
                    "خطای غیرمنتظره‌ای پیش آمد\nدوباره تلاش کنید.")

        threading.Thread(target=work, daemon=True).start()

    @QtCore.Slot()
    def _on_selection_made(self):
        """The overlay is hidden; show the loading state right away.

        PNG encoding and the Gemini request both run off the UI thread, so the
        spinner stays responsive while the capture finishes.
        """
        self._capture_loading_shown = True
        self.show_window()
        self.window.show_main()
        self.window.set_loading("unknown")

    @QtCore.Slot(bytes)
    def _on_captured(self, image):
        self._capturing = False
        self._capture_loading_shown = False
        self.show_window()
        # A fresh capture starts a new question thread.
        self.new_question()
        self._thread_image = image
        self.window.set_follow_up(False)
        self.window.set_capture_preview(image)
        self._ask(self._mode, image_png=image, restore_text="")

    @QtCore.Slot()
    def _on_cancelled(self):
        self._capturing = False
        self._set_busy(False)
        if self._capture_loading_shown:
            # A valid selection vanished before its PNG could be encoded
            # (e.g. save failure): fall back to the empty card, not a stuck
            # spinner.
            self._capture_loading_shown = False
            self.window.show_main()
            self.window.card_stack.setCurrentIndex(0)
            self.window.clear_capture_preview()
            self.window.set_follow_up(False)
        self.show_window()

    @QtCore.Slot(str)
    def _on_capture_failed(self, message):
        self._on_cancelled()
        self.window.set_error(message)

    @QtCore.Slot(str, str)
    def _on_answer(self, text, mode):
        self._set_busy(False)
        self._failed_attempt = None
        clean, reported = agent.split_type_tag(text)
        question_type = reported or self._last_type or agent.detect_question_type(
            "" if self._pending_has_image else self._pending_question)
        self._last_type = question_type
        self.window.set_answer(clean, mode, question_type=question_type)
        self.history.add(self._pending_question, clean,
                         agent.normalize_mode(mode), question_type)
        self._context = [*self._context,
                         (self._pending_question, clean)][-agent.MAX_CONTEXT_TURNS:]
        self.window.set_follow_up(True)

    @QtCore.Slot(str)
    def _on_failed(self, message):
        self._set_busy(False)
        self.window.set_error(message, retryable=self._failed_attempt is not None)
        # Keep the old thread usable and give the question back for a retry.
        self.window.set_follow_up(bool(self._context))
        if self._pending_restore:
            self.window.input.setPlainText(self._pending_restore)
            self.window.input.setFocus()


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C quits
    if sys.platform.startswith("win"):
        # Own taskbar group/icon identity on Windows.
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "com.pwoyam.studyhelper")
        except Exception:
            pass
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("Study Helper")
    app.setOrganizationName("pwoyam")
    app.setWindowIcon(_tray_icon())
    app.setQuitOnLastWindowClosed(False)

    helper = StudyHelper()
    app.applicationStateChanged.connect(helper.on_app_state)
    helper.start()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
