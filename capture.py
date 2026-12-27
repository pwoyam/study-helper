"""Cross-platform region capture with a Qt overlay (macOS + Windows).

start() freezes every screen, dims it, and lets the user drag a rectangle
around the question. Esc or right-click cancels. The cropped region is
emitted as PNG bytes. No external tools, no polling: the overlay exists
only while selecting.
"""
import sys

from PySide6 import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
MIN_SIZE = 8  # ignore accidental clicks / tiny drags


def crop_png(pixmap: QtGui.QPixmap, rect: QtCore.QRect) -> bytes:
    """PNG bytes of `rect` (device pixels) cropped from `pixmap`."""
    rect = rect.intersected(pixmap.rect())
    if rect.width() < MIN_SIZE or rect.height() < MIN_SIZE:
        return b""
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    pixmap.copy(rect).save(buffer, "PNG")
    return bytes(buffer.data())


class _Overlay(QtWidgets.QWidget):
    """Fullscreen frozen screenshot with a drag-to-select rectangle."""

    def __init__(self, shots, on_done):
        # shots: list of (geometry in logical px, QPixmap at device px)
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self._shots = shots
        self._on_done = on_done
        self._origin = None
        self._rect = QtCore.QRect()
        bounds = QtCore.QRect()
        for geometry, _ in shots:
            bounds = bounds.united(geometry)
        self._bounds = bounds
        self.setGeometry(bounds)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)

    def show_overlay(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        for geometry, pixmap in self._shots:
            target = geometry.translated(-self._bounds.topLeft())
            painter.drawPixmap(target, pixmap)
        painter.fillRect(self.rect(), QtGui.QColor(0, 0, 0, 110))
        if not self._rect.isEmpty():
            # Punch the selection back to full brightness, zzodrive-blue edge.
            for geometry, pixmap in self._shots:
                target = geometry.translated(-self._bounds.topLeft())
                source = self._rect.intersected(target)
                if source.isEmpty():
                    continue
                scale_x = pixmap.width() / max(geometry.width(), 1)
                scale_y = pixmap.height() / max(geometry.height(), 1)
                src = QtCore.QRect(
                    int((source.x() - target.x()) * scale_x),
                    int((source.y() - target.y()) * scale_y),
                    int(source.width() * scale_x),
                    int(source.height() * scale_y))
                painter.drawPixmap(source, pixmap, src)
            pen = QtGui.QPen(QtGui.QColor("#0a6fe0"), 2)
            pen.setDashPattern([6, 4])
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(self._rect, 6, 6)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self._finish(b"")
        elif event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.position().toPoint()
            self._rect = QtCore.QRect(self._origin, self._origin)

    def mouseMoveEvent(self, event):
        if self._origin is not None:
            self._rect = QtCore.QRect(
                self._origin, event.position().toPoint()).normalized()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._origin is None:
            return
        rect = QtCore.QRect(
            self._origin, event.position().toPoint()).normalized()
        self._origin = None
        self._finish(self._crop(rect))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._finish(b"")

    def _crop(self, rect):
        """Crop across screens: composite the selected area at device px."""
        if rect.width() < MIN_SIZE or rect.height() < MIN_SIZE:
            return b""
        # Use the scale of the screen holding most of the selection.
        best, best_area = None, 0
        for geometry, pixmap in self._shots:
            target = geometry.translated(-self._bounds.topLeft())
            area = rect.intersected(target)
            if area.width() * area.height() > best_area:
                best, best_area = (geometry, pixmap), area.width() * area.height()
        if best is None:
            return b""
        geometry, pixmap = best
        scale = pixmap.width() / max(geometry.width(), 1)
        target = geometry.translated(-self._bounds.topLeft())
        device_rect = QtCore.QRect(
            int((rect.x() - target.x()) * scale),
            int((rect.y() - target.y()) * scale),
            int(rect.width() * scale), int(rect.height() * scale))
        return crop_png(pixmap, device_rect)

    def _finish(self, image):
        self.hide()
        self.deleteLater()
        self._on_done(image)


class ScreenCapture(QtCore.QObject):
    captured = QtCore.Signal(bytes)
    cancelled = QtCore.Signal()
    failed = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._overlay = None

    def start(self):
        app = QtWidgets.QApplication.instance()
        shots = []
        for screen in (app.screens() if app else []):
            pixmap = screen.grabWindow(0)
            if not pixmap.isNull():
                shots.append((screen.geometry(), pixmap))
        if not shots:
            hint = ("مجوز Screen Recording را در تنظیمات سیستم بررسی کنید."
                    if sys.platform == "darwin" else "دوباره تلاش کنید.")
            self.failed.emit(f"گرفتن تصویر از صفحه ناموفق بود. {hint}")
            return
        self._overlay = _Overlay(shots, self._on_done)
        self._overlay.show_overlay()

    def _on_done(self, image):
        self._overlay = None
        if image:
            self.captured.emit(image)
        else:
            self.cancelled.emit()
