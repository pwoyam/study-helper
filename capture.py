"""Region selection through the native macOS `screencapture` tool."""
import tempfile
from pathlib import Path

from PySide6 import QtCore

SCREENCAPTURE = "/usr/sbin/screencapture"


class ScreenCapture(QtCore.QObject):
    captured = QtCore.Signal(bytes)
    cancelled = QtCore.Signal()
    failed = QtCore.Signal(str)

    def __init__(self, program: str = SCREENCAPTURE, parent=None):
        super().__init__(parent)
        self._program = program
        self._process = None
        self._folder = None

    def start(self):
        self._folder = tempfile.TemporaryDirectory(prefix="study-helper-")
        self._path = Path(self._folder.name) / "region.png"
        self._process = QtCore.QProcess(self)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        # -i: interactive selection (Esc cancels), -x: no sound
        self._process.start(self._program, ["-i", "-x", str(self._path)])

    def _on_finished(self, *_):
        image = self._path.read_bytes() if self._path.exists() else b""
        stderr = bytes(self._process.readAllStandardError()).decode(errors="replace")
        self._cleanup()

        if image:
            self.captured.emit(image)
        elif stderr.strip():
            self.failed.emit(
                "گرفتن تصویر ناموفق بود. مجوز Screen Recording را برای Terminal "
                f"بررسی کنید.\n{stderr.strip()}"
            )
        else:
            self.cancelled.emit()

    def _on_error(self, error):
        # Other errors are followed by `finished`; a failed start is not.
        if error == QtCore.QProcess.ProcessError.FailedToStart:
            self._cleanup()
            self.failed.emit("ابزار screencapture اجرا نشد.")

    def _cleanup(self):
        if self._folder:
            self._folder.cleanup()
            self._folder = None
