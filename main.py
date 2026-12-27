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
        self._context = []  # (question, answer) pairs for follow-ups
        self._pending_question = ""
        self._client = client
        self._capture = capture or ScreenCapture(parent=self)
        self._mode = "explain"
        self.busy = False
        self._capturing = False
        self._hotkey = None
        self._tray = None

        self.window.text_submitted.connect(self.ask_text)
        self.window.capture_requested.connect(self.start_capture)
        self.window.key_saved.connect(self.use_key)
        self.window.simplify_requested.connect(self.simplify)
        self.window.new_question_requested.connect(self.new_question)
        self.window.history_requested.connect(
            lambda: self.window.show_history(self.history))
        self._capture.captured.connect(self._on_captured)
        self._capture.cancelled.connect(self._on_cancelled)
        self._capture.failed.connect(self._on_capture_failed)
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
                self._client = GeminiClient(key)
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
        self._client = GeminiClient(key)
        self.window.show_main()
        saved = keystore.save_key(key)
        self.window.set_status(
            "کلید ذخیره شد" if saved else "کلید ذخیره نشد؛ فقط تا بستن برنامه فعال است")

    def _place_window(self):
        geo = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        self.window.move(geo.right() - self.window.width() - 16, geo.top() + 40)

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
        # Give the OS time to remove our window from the screen.
        QtCore.QTimer.singleShot(200, self._capture.start)

    def ask_text(self, question, mode):
        if self.busy or self._client is None:
            return
        self._set_busy(True)
        self._ask(mode, text=question)

    def simplify(self):
        if self.busy or not self._last:
            return
        self._set_busy(True)
        question = dict(self._last)
        question["text"] = (question.get("text", "") +
                            "\n\nExplain much more simply, for a beginner.").strip()
        last = self._last
        self._ask("steps", **question)
        self._last = last  # repeated clicks must not stack instructions

    def _set_busy(self, busy):
        self.busy = busy
        self.window.set_busy(busy)

    def _ask(self, mode, **question):
        self.window.set_loading()
        self._last = question
        self._pending_question = question.get("text") or "سؤال از تصویر"
        context = list(self._context)

        def work():
            try:
                answer = self._client.ask(mode=mode, context=context, **question)
                self.answered.emit(answer, mode)
            except GeminiError as exc:
                self.failed.emit(str(exc))
            except Exception:  # never leave the UI stuck in loading
                self.failed.emit(
                    "خطای غیرمنتظره‌ای پیش آمد\nدوباره تلاش کنید.")

        threading.Thread(target=work, daemon=True).start()

    @QtCore.Slot(bytes)
    def _on_captured(self, image):
        self._capturing = False
        self.show_window()
        # A fresh capture starts a new question thread.
        self.new_question()
        self.window.set_follow_up(False)
        self._ask(self._mode, image_png=image)

    @QtCore.Slot()
    def _on_cancelled(self):
        self._capturing = False
        self._set_busy(False)
        self.show_window()

    @QtCore.Slot(str)
    def _on_capture_failed(self, message):
        self._on_cancelled()
        self.window.set_error(message)

    @QtCore.Slot(str, str)
    def _on_answer(self, text, mode):
        self._set_busy(False)
        self.window.set_answer(text, mode)
        self.history.add(self._pending_question, text, agent.normalize_mode(mode))
        self._context = [*self._context,
                         (self._pending_question, text)][-agent.MAX_CONTEXT_TURNS:]
        self.window.set_follow_up(True)

    @QtCore.Slot(str)
    def _on_failed(self, message):
        self._set_busy(False)
        self.window.set_error(message)


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C quits
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("Study Helper")
    app.setOrganizationName("pwoyam")
    app.setQuitOnLastWindowClosed(False)

    helper = StudyHelper()
    app.applicationStateChanged.connect(helper.on_app_state)
    helper.start()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
