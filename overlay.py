from PySide6 import QtCore, QtGui, QtWidgets


class SelectionOverlay(QtWidgets.QWidget):
    selected = QtCore.Signal(QtCore.QRect)
    cancelled = QtCore.Signal()

    def __init__(self, screenshot: QtGui.QPixmap):
        super().__init__(None, QtCore.Qt.WindowType.FramelessWindowHint)
        self.setAttribute(
            QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True
        )
        self.setWindowState(QtCore.Qt.WindowState.WindowFullScreen)
        self.setCursor(QtCore.Qt.CursorShape.CrossCursor)

        self._screenshot = screenshot
        self._start = None
        self._selection = QtCore.QRect()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.drawPixmap(self.rect(), self._screenshot)
        painter.fillRect(self.rect(), QtGui.QColor(0, 0, 0, 120))

        if not self._selection.isEmpty():
            painter.setCompositionMode(
                QtGui.QPainter.CompositionMode.CompositionMode_Clear
            )
            painter.fillRect(self._selection, QtCore.Qt.GlobalColor.transparent)
            painter.setCompositionMode(
                QtGui.QPainter.CompositionMode.CompositionMode_SourceOver
            )
            pen = QtGui.QPen(QtGui.QColor(0, 180, 255), 2)
            painter.setPen(pen)
            painter.drawRect(self._selection)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._start = event.position().toPoint()
            self._selection = QtCore.QRect()
            self.update()

    def mouseMoveEvent(self, event):
        if self._start is not None:
            self._selection = QtCore.QRect(
                self._start, event.position().toPoint()
            ).normalized()
            self.update()

    def mouseReleaseEvent(self, event):
        if (
            self._start is not None
            and event.button() == QtCore.Qt.MouseButton.LeftButton
        ):
            rect = QtCore.QRect(
                self._start, event.position().toPoint()
            ).normalized()
            self._start = None
            self.close()
            if rect.width() > 8 and rect.height() > 8:
                self.selected.emit(rect)
            else:
                self.cancelled.emit()

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self.close()
            self.cancelled.emit()
