import sys

import mss
from PIL import Image
from PySide6 import QtCore, QtGui, QtWidgets
from pynput import keyboard

from answer_window import AnswerWindow
from config import HOTKEY_DETAILED, HOTKEY_QUICK
from gemini_client import GeminiClient, GeminiError
from overlay import SelectionOverlay


class AskWorker(QtCore.QThread):
    answered = QtCore.Signal(str, str)  # (text, mode)
    failed = QtCore.Signal(str)

    def __init__(self, client, image=None, text="", mode="detailed"):
        super().__init__()
        self._client = client
        self._image = image
        self._text = text
        self._mode = mode

    def run(self):
        try:
            answer = self._client.ask(self._image, self._text, self._mode)
            self.answered.emit(answer, self._mode)
        except GeminiError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"خطای غیرمنتظره: {exc}")


class StudyHelper(QtCore.QObject):
    request_capture = QtCore.Signal(str)  # mode

    def __init__(self, app):
        super().__init__()
        self._app = app
        self._answer = AnswerWindow()
        self._client = None
        self._worker = None
        self._overlay = None
        self._listener = None
        self._current_mode = "detailed"

        self.request_capture.connect(self._trigger_on_main)

    def start(self):
        try:
            self._client = GeminiClient()
        except GeminiError as exc:
            self._answer.set_error(str(exc))
            self._show_window()
            return

        self._answer.text_submitted.connect(self._on_text_query)

        self._listener = keyboard.GlobalHotKeys({
            HOTKEY_DETAILED: lambda: self.request_capture.emit("detailed"),
            HOTKEY_QUICK: lambda: self.request_capture.emit("quick"),
        })
        self._listener.daemon = True
        self._listener.start()

        self._answer.status.setText("آماده ✅")
        self._show_window()

    def _show_window(self):
        screen = QtGui.QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        w = self._answer.width()
        h = self._answer.height()
        x = geo.x() + geo.width() - w - 16
        y = geo.y() + 40
        self._answer.move(x, y)
        self._answer.show()
        self._answer.raise_()

    @QtCore.Slot(str)
    def _trigger_on_main(self, mode):
        self._current_mode = mode
        self._answer.hide()
        QtCore.QTimer.singleShot(180, self._do_capture)

    def _do_capture(self):
        QtWidgets.QApplication.processEvents()

        screen = QtGui.QGuiApplication.primaryScreen()
        geo = screen.geometry()

        with mss.mss() as sct:
            mon = {
                "left": geo.x(),
                "top": geo.y(),
                "width": geo.width(),
                "height": geo.height(),
            }
            raw = sct.grab(mon)
            img = Image.frombytes("RGB", raw.size, raw.rgb)

        qimage = QtGui.QImage(
            img.tobytes(), img.width, img.height, 3 * img.width,
            QtGui.QImage.Format.Format_RGB888,
        )
        pixmap = QtGui.QPixmap.fromImage(qimage)

        self._overlay = SelectionOverlay(pixmap)
        self._overlay.selected.connect(
            lambda rect: self._on_region(rect, img, geo)
        )
        self._overlay.cancelled.connect(self._show_window)
        self._overlay.show()

    def _on_region(self, rect, full_img, geo):
        ratio = full_img.width / geo.width()
        crop = (
            int(rect.x() * ratio),
            int(rect.y() * ratio),
            int((rect.x() + rect.width()) * ratio),
            int((rect.y() + rect.height()) * ratio),
        )
        cropped = full_img.crop(crop)

        self._answer.set_loading(True)
        self._show_window()

        self._worker = AskWorker(
            self._client, image=cropped, mode=self._current_mode
        )
        self._worker.answered.connect(self._answer.set_answer)
        self._worker.failed.connect(self._answer.set_error)
        self._worker.start()

    @QtCore.Slot(str, str)
    def _on_text_query(self, question, mode):
        self._answer.set_loading(True)
        self._worker = AskWorker(self._client, text=question, mode=mode)
        self._worker.answered.connect(self._answer.set_answer)
        self._worker.failed.connect(self._answer.set_error)
        self._worker.start()


def main():
    app = QtWidgets.QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    helper = StudyHelper(app)
    helper.start()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
