import sys

from PySide6 import QtCore, QtGui

app = QtGui.QGuiApplication([])
image = QtGui.QImage(1024, 1024, QtGui.QImage.Format.Format_ARGB32)
image.fill(QtCore.Qt.GlobalColor.transparent)
p = QtGui.QPainter(image)
p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
p.setPen(QtCore.Qt.PenStyle.NoPen)
p.setBrush(QtGui.QColor("#0F766E"))
p.drawRoundedRect(100, 100, 824, 824, 185, 185)
# The dashed selection frame used by the capture button.
pen = QtGui.QPen(QtGui.QColor("#FFFFFF"), 34)
pen.setDashPattern([3, 2])
p.setPen(pen)
p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
p.drawRoundedRect(250, 250, 524, 524, 60, 60)
font = QtGui.QFont()
font.setPixelSize(330)
font.setBold(True)
p.setFont(font)
p.drawText(image.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "?")
p.end()
sys.exit(0 if image.save(sys.argv[1]) else 1)
