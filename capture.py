"""Cross-platform region capture with a Qt overlay (macOS + Windows).

start() freezes every screen, dims it, and lets the user drag a rectangle
around the question. Esc or right-click cancels. The cropped region is
emitted as PNG bytes. No external tools, no polling: the overlay exists
only while selecting.
"""
import sys
import threading

from PySide6 import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
MIN_SIZE = 8  # ignore accidental clicks / tiny drags
OVERLAY_PAD = 8  # repaint margin around the selection (pen + rounded corner)
MAX_CAPTURE_SIDE = 1600  # cap Retina crops before PNG encoding / upload


def _encode_image(image: QtGui.QImage) -> bytes:
    """Scale oversized crop and encode PNG. Safe off the GUI thread."""
    if image.isNull():
        return b""
    if max(image.width(), image.height()) > MAX_CAPTURE_SIDE:
        image = image.scaled(
            MAX_CAPTURE_SIDE, MAX_CAPTURE_SIDE,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def crop_png(pixmap: QtGui.QPixmap, rect: QtCore.QRect) -> bytes:
    """PNG bytes of `rect` (device pixels) cropped from `pixmap`."""
    rect = rect.intersected(pixmap.rect())
    if rect.width() < MIN_SIZE or rect.height() < MIN_SIZE:
        return b""
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    pixmap.copy(rect).save(buffer, "PNG")
    return bytes(buffer.data())


def has_screen_recording_permission() -> bool:
    """macOS: is Screen Recording allowed? Never prompts.

    Returns True off macOS or if the check itself fails, so capture is only
    blocked on a confirmed denial (grabWindow otherwise returns blank
    windows with no error).
    """
    if sys.platform != "darwin":
        return True
    try:
        import ctypes

        core_graphics = ctypes.CDLL(
            "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        check = core_graphics.CGPreflightScreenCaptureAccess
        check.argtypes = []
        check.restype = ctypes.c_bool
        return bool(check())
    except Exception:
        return True


class _Overlay(QtWidgets.QWidget):
    """Fullscreen frozen screenshot with a drag-to-select rectangle."""

    # Delivered from the background PNG-encode thread; queued onto the GUI
    # thread so the callback always runs where widgets live.
    encoded = QtCore.Signal(bytes)
    # Emitted on the GUI thread right after the overlay is hidden, before the
    # worker thread finishes PNG encoding, so the app can show its spinner.
    selection_made = QtCore.Signal()

    def __init__(self, shots, on_done):
        # shots: list of (geometry in logical px, QPixmap at device px)
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self._shots = shots
        self._on_done = on_done
        self._origin = None
        self._rect = QtCore.QRect()
        self._closing = False
        self.encoded.connect(self._on_encoded,
                             Qt.ConnectionType.QueuedConnection)
        bounds = QtCore.QRect()
        for geometry, _ in shots:
            bounds = bounds.united(geometry)
        self._bounds = bounds
        self.setGeometry(bounds)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        # Every pixel is painted (frozen screens + dim): skip Qt's background
        # erase pass.
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def show_overlay(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    @staticmethod
    def _source_rect(geometry, pixmap, visible, target):
        scale_x = pixmap.width() / max(geometry.width(), 1)
        scale_y = pixmap.height() / max(geometry.height(), 1)
        return QtCore.QRectF(
            (visible.x() - target.x()) * scale_x,
            (visible.y() - target.y()) * scale_y,
            visible.width() * scale_x,
            visible.height() * scale_y)

    def paintEvent(self, event):
        region = event.rect()
        painter = QtGui.QPainter(self)
        # Draw only the exposed part of each frozen screen: on Retina/multi-
        # screen setups a full redraw per mouse-move was the lag hotspot.
        for geometry, pixmap in self._shots:
            target = geometry.translated(-self._bounds.topLeft())
            visible = target.intersected(region)
            if visible.isEmpty():
                continue
            painter.drawPixmap(
                QtCore.QRectF(visible), pixmap,
                self._source_rect(geometry, pixmap, visible, target))
        painter.fillRect(region, QtGui.QColor(0, 0, 0, 110))
        if not self._rect.isEmpty():
            # Punch the selection back to full brightness, zzodrive-blue edge.
            for geometry, pixmap in self._shots:
                target = geometry.translated(-self._bounds.topLeft())
                source = self._rect.intersected(target)
                if source.isEmpty():
                    continue
                painter.drawPixmap(
                    QtCore.QRectF(source), pixmap,
                    self._source_rect(geometry, pixmap, source, target))
            pen = QtGui.QPen(QtGui.QColor("#0a6fe0"), 2)
            pen.setDashPattern([6, 4])
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(self._rect, 6, 6)
        painter.end()

    def _set_rect(self, rect):
        old = self._rect
        self._rect = rect
        dirty = rect.adjusted(-OVERLAY_PAD, -OVERLAY_PAD,
                              OVERLAY_PAD, OVERLAY_PAD)
        if not old.isEmpty():
            dirty = dirty.united(old.adjusted(
                -OVERLAY_PAD, -OVERLAY_PAD, OVERLAY_PAD, OVERLAY_PAD))
        self.update(dirty)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self._finish(b"")
        elif event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.position().toPoint()
            self._set_rect(QtCore.QRect(self._origin, self._origin))

    def mouseMoveEvent(self, event):
        if self._origin is not None:
            self._set_rect(QtCore.QRect(
                self._origin, event.position().toPoint()).normalized())

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._origin is None:
            return
        rect = QtCore.QRect(
            self._origin, event.position().toPoint()).normalized()
        self._origin = None
        if rect.width() < MIN_SIZE or rect.height() < MIN_SIZE:
            self._finish(b"")
            return
        # Unfreeze the screen first: compose the QImage (fast), drop the
        # frozen screen pixmaps, then encode PNG in a worker thread. Doing
        # PNG encode synchronously here blocked the UI thread for seconds on
        # Retina screens while the frozen overlay stayed visible.
        self.hide()
        image = self._compose(rect)
        self._shots = []
        if image is None:
            self._finish(b"")
            return
        threading.Thread(
            target=self._encode_in_background, args=(image,),
            name="capture-encode", daemon=True).start()
        self.selection_made.emit()

    def _encode_in_background(self, image):
        try:
            data = _encode_image(image)
        except Exception:
            data = b""
        try:
            self.encoded.emit(data)
        except RuntimeError:
            pass  # overlay was destroyed while the app was quitting

    @QtCore.Slot(bytes)
    def _on_encoded(self, image):
        if self._closing:
            return
        self._finish(image)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._finish(b"")

    def _crop(self, rect):
        """Crop across screens and return PNG bytes (synchronous helper)."""
        image = self._compose(rect)
        if image is None:
            return b""
        return _encode_image(image)

    def _compose(self, rect):
        """Composite the selected area at device px into a QImage."""
        if rect.width() < MIN_SIZE or rect.height() < MIN_SIZE:
            return None
        # Use the scale of the screen holding most of the selection.
        scale, best_area = 1.0, 0
        for geometry, pixmap in self._shots:
            target = geometry.translated(-self._bounds.topLeft())
            area = rect.intersected(target)
            if area.width() * area.height() > best_area:
                best_area = area.width() * area.height()
                scale = pixmap.width() / max(geometry.width(), 1)
        if best_area <= 0:
            return None
        width = max(1, round(rect.width() * scale))
        height = max(1, round(rect.height() * scale))
        image = QtGui.QImage(width, height,
                             QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(image)
        for geometry, pixmap in self._shots:
            target = geometry.translated(-self._bounds.topLeft())
            source = rect.intersected(target)
            if source.isEmpty():
                continue
            scale_x = pixmap.width() / max(geometry.width(), 1)
            scale_y = pixmap.height() / max(geometry.height(), 1)
            src = QtCore.QRectF(
                (source.x() - target.x()) * scale_x,
                (source.y() - target.y()) * scale_y,
                source.width() * scale_x,
                source.height() * scale_y).toRect().intersected(pixmap.rect())
            if src.isEmpty():
                continue
            dst = QtCore.QRect(
                round((source.x() - rect.x()) * scale),
                round((source.y() - rect.y()) * scale),
                round(source.width() * scale),
                round(source.height() * scale))
            painter.drawPixmap(dst, pixmap, src)
        painter.end()
        if image.width() < MIN_SIZE or image.height() < MIN_SIZE:
            return None
        return image

    def _finish(self, image):
        if self._closing:
            return
        self._closing = True
        self.hide()
        self._shots = []
        self.deleteLater()
        self._on_done(image)


class ScreenCapture(QtCore.QObject):
    captured = QtCore.Signal(bytes)
    cancelled = QtCore.Signal()
    failed = QtCore.Signal(str)
    selection_made = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._overlay = None

    def start(self):
        if not has_screen_recording_permission():
            self.failed.emit(
                "اجازهٔ ضبط صفحه داده نشده است\n"
                "در تنظیمات سیستم > حریم خصوصی و امنیت > ضبط صفحه، "
                "Study Helper را روشن کنید و برنامه را دوباره باز کنید.")
            return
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
        self._overlay.selection_made.connect(self.selection_made)
        self._overlay.show_overlay()

    def _on_done(self, image):
        self._overlay = None
        if image:
            self.captured.emit(image)
        else:
            self.cancelled.emit()
