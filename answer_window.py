"""Compact answer window with a macOS-native visual identity.

Design language adapted from zzodrive (Apple-like): translucent-feeling
surfaces, hairline edges, system blue used sparingly, 10-14px radii,
refined type scale, light/dark following the OS. The segmented control,
capture card and icon/send buttons are custom-painted so they stay crisp
and correctly proportioned in RTL on both macOS and Windows.

Same compact size class as before (~400x580), no polling, no extra deps.
"""
import os
import re
import sys

from PySide6 import QtCore, QtGui, QtWidgets

from hotkeys import HOTKEY_LABEL

Qt = QtCore.Qt

# Tokens adapted from zzodrive's style.css (:root + dark scheme).
LIGHT = dict(
    bg="#f5f5f7", card="#ffffff", track="#e9e9ec", pill="#ffffff",
    ink="#1d1d1f", muted="#6e6e73", faint="#aeaeb2",
    line="rgba(0,0,0,0.08)", hover="rgba(0,0,0,0.05)",
    accent="#0a6fe0", accent_press="#0a63d1", on_accent="#ffffff",
    soft="#e9f2fd", soft_line="rgba(10,111,224,0.28)",
    kbd="#ffffff", danger="#d70015", danger_soft="#fdeeee",
    shadow="rgba(0,0,0,0.08)",
)
DARK = dict(
    bg="#262628", card="#343436", track="#1d1d1f", pill="#636366",
    ink="#f5f5f7", muted="#98989f", faint="#6c6c70",
    line="rgba(255,255,255,0.10)", hover="rgba(255,255,255,0.07)",
    accent="#409cff", accent_press="#0a84ff", on_accent="#ffffff",
    soft="#27384a", soft_line="rgba(64,156,255,0.35)",
    kbd="#3a3a3c", danger="#ff6961", danger_soft="#3d2a2a",
    shadow="rgba(0,0,0,0.35)",
)

STYLE = """
QWidget {{ background: {bg}; color: {ink}; font-size: 13.5px; }}
QLabel {{ background: transparent; }}
QLabel#page-title {{ font-size: 15px; font-weight: 600; }}
QLabel#brand {{ font-size: 14px; font-weight: 600; }}
QLabel#muted {{ color: {muted}; font-size: 12px; }}
QLabel#status {{ color: {muted}; font-size: 11.5px; }}
QLabel#empty-title {{ font-size: 14.5px; font-weight: 600; }}
QLabel#error-title {{ font-size: 14.5px; font-weight: 600; color: {danger}; }}
QFrame#card {{ background: {card}; border: 1px solid {line};
    border-radius: 14px; }}
QFrame#toolbar-pill {{ background: {card}; border: 1px solid {line};
    border-radius: 16px; }}
QTextBrowser {{ background: transparent; border: none; padding: 2px 4px;
    font-size: 14.5px; selection-background-color: {accent};
    selection-color: #ffffff; }}
QPlainTextEdit, QLineEdit {{ background: {card}; border: 1px solid {line};
    border-radius: 12px; padding: 10px 12px; font-size: 13.5px;
    selection-background-color: {accent}; selection-color: #ffffff; }}
QPlainTextEdit:focus, QLineEdit:focus {{ border: 1.5px solid {accent}; }}
QPushButton {{ background: {card}; border: 1px solid {line};
    border-radius: 10px; padding: 6px 14px; min-height: 24px;
    font-size: 13px; }}
QPushButton:hover {{ background: {hover}; }}
QPushButton:focus {{ border: 1.5px solid {accent}; }}
QPushButton#primary {{ background: {accent_press}; color: {on_accent};
    border: none; font-weight: 600; min-height: 30px; }}
QPushButton#primary:hover {{ background: {accent}; }}
QPushButton#ghost {{ background: {hover}; border: none; border-radius: 8px;
    padding: 4px 10px; min-height: 20px; font-size: 12px; color: {muted}; }}
QPushButton#ghost:hover {{ color: {ink}; }}
QPushButton#danger-ghost {{ background: transparent; border: none;
    color: {danger}; font-size: 12.5px; }}
QPushButton:disabled {{ color: {faint}; }}
QListWidget {{ background: {card}; border: 1px solid {line};
    border-radius: 14px; padding: 6px; outline: none; }}
QListWidget::item {{ padding: 9px 10px; border-radius: 9px; }}
QListWidget::item:hover {{ background: {hover}; }}
QListWidget::item:selected {{ background: {soft}; color: {ink}; }}
QScrollBar:vertical {{ background: transparent; width: 7px; margin: 4px 0; }}
QScrollBar::handle:vertical {{ background: {faint}; border-radius: 3px;
    min-height: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QToolTip {{ background: {card}; color: {ink}; border: 1px solid {line};
    border-radius: 8px; padding: 4px 8px; font-size: 12px; }}
"""

MODES = (("answer", "فقط جواب"), ("explain", "جواب + توضیح"),
         ("steps", "قدم‌به‌قدم"))
PLACEHOLDER = "سؤال را اینجا بنویسید…"
PLACEHOLDER_FOLLOW_UP = "سؤال پیگیری درباره همین جواب…"


def _color(value):
    return QtGui.QColor(value)


def _button(text, slot, name=""):
    button = QtWidgets.QPushButton(text)
    button.setObjectName(name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.clicked.connect(lambda *_: slot())
    return button


def _label(text, name="muted", align=None):
    label = QtWidgets.QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    if align is not None:
        label.setAlignment(align)
    return label


def _auto_direction(editor):
    document = editor.document()
    option = document.defaultTextOption()
    option.setTextDirection(Qt.LayoutDirection.LayoutDirectionAuto)
    document.setDefaultTextOption(option)


class _PaintedButton(QtWidgets.QAbstractButton):
    """Base for custom-painted buttons; carries the current theme tokens."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tokens = LIGHT
        self._hover = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_tokens(self, tokens):
        self.tokens = tokens
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def _painter(self):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.45)
        return painter


class IconButton(_PaintedButton):
    """28px ghost icon button (history clock / settings gear / back chevron)."""

    def __init__(self, kind, tooltip, slot, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setToolTip(tooltip)
        self.setFixedSize(28, 28)
        self.clicked.connect(lambda *_: slot())

    def paintEvent(self, _event):
        t = self.tokens
        p = self._painter()
        if self._hover or self.isDown():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_color(t["hover"]))
            p.drawEllipse(self.rect().adjusted(1, 1, -1, -1))
        pen = QtGui.QPen(_color(t["ink"] if self._hover else t["muted"]), 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        c = QtCore.QPointF(self.rect().center())
        if self.kind == "history":
            p.drawEllipse(c, 7.5, 7.5)
            p.drawLine(c, c + QtCore.QPointF(0, -4.2))
            p.drawLine(c, c + QtCore.QPointF(3.2, 1.6))
        elif self.kind == "settings":
            for i in range(8):
                angle = i * 45
                p.save()
                p.translate(c)
                p.rotate(angle)
                p.drawLine(QtCore.QPointF(0, -7.9), QtCore.QPointF(0, -5.9))
                p.restore()
            p.drawEllipse(c, 3.9, 3.9)
        elif self.kind == "back":  # chevron pointing right = back in RTL
            p.drawPolyline(QtGui.QPolygonF([
                c + QtCore.QPointF(-3.4, -6), c + QtCore.QPointF(3.4, 0),
                c + QtCore.QPointF(-3.4, 6)]))
        p.end()


class CaptureButton(_PaintedButton):
    """Compact capture card: crop icon, label, hotkey kbd chips."""

    def __init__(self, slot, parent=None):
        super().__init__(parent)
        self.setFixedHeight(58)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                           QtWidgets.QSizePolicy.Policy.Fixed)
        self.clicked.connect(lambda *_: slot())
        keys = [k for k in re.split(r"\s*\+\s*|\s+", HOTKEY_LABEL) if k]
        self.keys = keys

    def paintEvent(self, _event):
        t = self.tokens
        p = self._painter()
        rect = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        bg = _color(t["soft"])
        if self.isDown():
            bg = bg.darker(106)
        p.setBrush(bg)
        p.setPen(QtGui.QPen(_color(t["soft_line"]), 1))
        p.drawRoundedRect(rect, 14, 14)

        # Icon disc at the RTL start (right side).
        disc = QtCore.QRectF(rect.right() - 46, rect.center().y() - 17, 34, 34)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_color(t["accent_press"]))
        p.drawEllipse(disc)
        self._draw_crop(p, disc.center())

        # Title + subtitle, right aligned next to the disc.
        text_right = disc.left() - 12
        title_font = QtGui.QFont(self.font())
        title_font.setPixelSize(14)
        title_font.setWeight(QtGui.QFont.Weight.DemiBold)
        p.setFont(title_font)
        p.setPen(_color(t["ink"]))
        p.drawText(QtCore.QRectF(90, rect.top() + 9, text_right - 90, 20),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   "انتخاب سؤال از صفحه")
        sub_font = QtGui.QFont(self.font())
        sub_font.setPixelSize(11.5)
        p.setFont(sub_font)
        p.setPen(_color(t["muted"]))
        p.drawText(QtCore.QRectF(90, rect.top() + 30, text_right - 90, 18),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   "دور سؤال کادر بکشید تا پاسخ بگیرید")

        self._draw_kbd_chips(p, rect)
        p.end()

    def _draw_crop(self, p, c):
        pen = QtGui.QPen(QtGui.QColor("#ffffff"), 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        r, arm = 7.5, 4.5
        for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            corner = c + QtCore.QPointF(sx * r, sy * r)
            p.drawLine(corner, corner + QtCore.QPointF(-sx * arm, 0))
            p.drawLine(corner, corner + QtCore.QPointF(0, -sy * arm))

    def _draw_kbd_chips(self, p, rect):
        t = self.tokens
        font = QtGui.QFont(self.font())
        font.setPixelSize(11)
        font.setWeight(QtGui.QFont.Weight.Medium)
        p.setFont(font)
        metrics = QtGui.QFontMetricsF(font)
        widths = [max(22.0, metrics.horizontalAdvance(k) + 12) for k in self.keys]
        total = sum(widths) + 5 * (len(widths) - 1)
        x = rect.left() + 14
        y = rect.center().y() - 11
        for key, width in zip(self.keys, widths):
            chip = QtCore.QRectF(x, y, width, 22)
            p.setBrush(_color(t["kbd"]))
            p.setPen(QtGui.QPen(_color(t["line"]), 1))
            p.drawRoundedRect(chip, 6, 6)
            p.setPen(_color(t["muted"]))
            p.drawText(chip, Qt.AlignmentFlag.AlignCenter, key)
            x += width + 5


class _Segment(_PaintedButton):
    def __init__(self, label, parent=None):
        super().__init__(parent)
        self.setText(label)
        self.setCheckable(True)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                           QtWidgets.QSizePolicy.Policy.Expanding)
        self.setMinimumWidth(0)

    def paintEvent(self, _event):
        t = self.tokens
        p = self._painter()
        font = QtGui.QFont(self.font())
        font.setPixelSize(12.5)
        if self.isChecked():
            font.setWeight(QtGui.QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(_color(t["ink"] if self.isChecked() else t["muted"]))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class SegmentedControl(QtWidgets.QWidget):
    """macOS-style segmented control: equal segments, sliding selected pill.

    First segment sits at the RTL start (right). Pill stays fully inside
    the track with a 2px inset and animates between segments.
    """

    def __init__(self, labels, parent=None):
        super().__init__(parent)
        self.tokens = LIGHT
        self.setFixedHeight(32)
        self._pill = QtCore.QRectF()
        self._anim = QtCore.QPropertyAnimation(self, b"pillRect", self)
        self._anim.setDuration(190)
        self._anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(0)
        self.buttons = []
        group = QtWidgets.QButtonGroup(self)
        group.setExclusive(True)
        for label in labels:
            button = _Segment(label)
            group.addButton(button)
            layout.addWidget(button, 1)
            button.toggled.connect(self._on_toggled)
            self.buttons.append(button)
        self.buttons[0].setChecked(True)

    def set_tokens(self, tokens):
        self.tokens = tokens
        for button in self.buttons:
            button.set_tokens(tokens)
        self.update()

    def _checked(self):
        for button in self.buttons:
            if button.isChecked():
                return button
        return self.buttons[0]

    def _target_rect(self):
        button = self._checked()
        return QtCore.QRectF(button.geometry())

    def _on_toggled(self, checked):
        if checked and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._pill)
            self._anim.setEndValue(self._target_rect())
            self._anim.start()
        elif checked:
            self._pill = self._target_rect()
            self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._anim.state() != QtCore.QAbstractAnimation.State.Running:
            self._pill = self._target_rect()

    def showEvent(self, event):
        super().showEvent(event)
        self._pill = self._target_rect()

    @QtCore.Property(QtCore.QRectF)
    def pillRect(self):
        return self._pill

    @pillRect.setter
    def pillRect(self, rect):
        self._pill = rect
        self.update()

    def paintEvent(self, _event):
        t = self.tokens
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_color(t["track"]))
        p.drawRoundedRect(QtCore.QRectF(self.rect()), 10, 10)
        if not self._pill.isEmpty():
            shadow = QtGui.QColor(t["shadow"])
            p.setBrush(shadow)
            p.drawRoundedRect(self._pill.adjusted(0, 1, 0, 1), 8, 8)
            p.setBrush(_color(t["pill"]))
            p.setPen(QtGui.QPen(_color(t["line"]), 0.5))
            p.drawRoundedRect(self._pill.adjusted(0.25, 0.25, -0.25, -0.25),
                              8, 8)
        p.end()


class SendButton(_PaintedButton):
    """Circular accent send button with an up-arrow (chat-style)."""

    def __init__(self, slot, parent=None):
        super().__init__(parent)
        self.setFixedSize(38, 38)
        self.setToolTip("ارسال")
        self.clicked.connect(lambda *_: slot())

    def paintEvent(self, _event):
        t = self.tokens
        p = self._painter()
        p.setPen(Qt.PenStyle.NoPen)
        if not self.isEnabled():
            p.setBrush(_color(t["track"]))
        elif self.isDown() or self._hover:
            p.setBrush(_color(t["accent"]))
        else:
            p.setBrush(_color(t["accent_press"]))
        p.drawEllipse(self.rect().adjusted(1, 1, -1, -1))
        pen = QtGui.QPen(
            _color("#ffffff" if self.isEnabled() else t["faint"]), 2.1)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        c = QtCore.QPointF(self.rect().center())
        p.drawLine(c + QtCore.QPointF(0, 6), c + QtCore.QPointF(0, -6))
        p.drawPolyline(QtGui.QPolygonF([
            c + QtCore.QPointF(-4.6, -1.6), c + QtCore.QPointF(0, -6.4),
            c + QtCore.QPointF(4.6, -1.6)]))
        p.end()


class _Spinner(QtWidgets.QWidget):
    """Small rotating arc; timer runs only while visible."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tokens = LIGHT
        self.setFixedSize(26, 26)
        self._angle = 0
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def set_tokens(self, tokens):
        self.tokens = tokens
        self.update()

    def _tick(self):
        self._angle = (self._angle + 9) % 360
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, _event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        pen = QtGui.QPen(_color(self.tokens["accent"]), 2.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(self.rect().adjusted(3, 3, -3, -3),
                  -self._angle * 16, 100 * 16)
        p.end()


class _Badge(QtWidgets.QLabel):
    """Soft disc with a glyph, for empty/error states."""

    def __init__(self, glyph, danger=False, parent=None):
        super().__init__(glyph, parent)
        self.tokens = LIGHT
        self.danger = danger
        self.setFixedSize(52, 52)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = self.font()
        font.setPixelSize(30)
        font.setWeight(QtGui.QFont.Weight.DemiBold)
        self.setFont(font)

    def set_tokens(self, tokens):
        self.tokens = tokens
        self.update()

    def paintEvent(self, _event):
        t = self.tokens
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_color(t["danger_soft"] if self.danger else t["soft"]))
        p.drawEllipse(self.rect())
        p.setPen(_color(t["danger"] if self.danger else t["accent"]))
        p.setFont(self.font())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class _BrandMark(QtWidgets.QWidget):
    """26px accent rounded square with a white ؟ — the app mark."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tokens = LIGHT
        self.setFixedSize(26, 26)

    def set_tokens(self, tokens):
        self.tokens = tokens
        self.update()

    def paintEvent(self, _event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        gradient = QtGui.QLinearGradient(0, 0, 26, 26)
        gradient.setColorAt(0, _color("#2b8fe0"))
        gradient.setColorAt(1, _color("#0a63d1"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient)
        p.drawRoundedRect(QtCore.QRectF(self.rect()), 7, 7)
        font = QtGui.QFont(self.font())
        font.setPixelSize(16)
        font.setWeight(QtGui.QFont.Weight.Bold)
        p.setFont(font)
        p.setPen(QtGui.QColor("#ffffff"))
        p.drawText(self.rect().adjusted(0, -1, 0, 0),
                   Qt.AlignmentFlag.AlignCenter, "؟")
        p.end()


class AnswerWindow(QtWidgets.QWidget):
    text_submitted = QtCore.Signal(str, str)  # (text, mode)
    capture_requested = QtCore.Signal()
    key_saved = QtCore.Signal(str)
    simplify_requested = QtCore.Signal()
    history_requested = QtCore.Signal()
    new_question_requested = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Study Helper")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(400, 580)
        self.setMinimumSize(340, 460)
        font = self.font()
        font.setFamilies(["SF Pro Text", ".AppleSystemUIFont", "Segoe UI",
                          "Vazirmatn", "Noto Sans Arabic",
                          "Helvetica Neue", "Arial"])
        self.setFont(font)
        self._painted = []  # widgets that need theme tokens
        self.pages = QtWidgets.QStackedWidget()
        self.pages.addWidget(self._main_page())
        self.pages.addWidget(self._settings_page())
        self.pages.addWidget(self._history_page())
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.addWidget(self.pages)
        self._apply_theme()
        hints = QtGui.QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(lambda *_: self._apply_theme())

    # -- theme ------------------------------------------------------------
    def _apply_theme(self, scheme=None):
        forced = os.environ.get("STUDY_HELPER_THEME", "").lower()
        if scheme is None and forced in ("dark", "light"):
            scheme = (Qt.ColorScheme.Dark if forced == "dark"
                      else Qt.ColorScheme.Light)
        if scheme is None:
            scheme = QtGui.QGuiApplication.styleHints().colorScheme()
        self.tokens = DARK if scheme == Qt.ColorScheme.Dark else LIGHT
        self.setStyleSheet(STYLE.format(**self.tokens))
        for widget in self._painted:
            widget.set_tokens(self.tokens)

    def set_theme(self, name):
        """Force 'dark'/'light' (used by screenshot tooling)."""
        self._apply_theme(Qt.ColorScheme.Dark if name == "dark"
                          else Qt.ColorScheme.Light)

    def _register(self, widget):
        self._painted.append(widget)
        return widget

    # -- pages ------------------------------------------------------------
    def _main_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        header = QtWidgets.QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(self._register(_BrandMark()))
        header.addWidget(_label("دستیار امتحان", "brand"))
        header.addStretch()
        toolbar = QtWidgets.QFrame()
        toolbar.setObjectName("toolbar-pill")
        bar = QtWidgets.QHBoxLayout(toolbar)
        bar.setContentsMargins(3, 3, 3, 3)
        bar.setSpacing(2)
        bar.addWidget(self._register(
            IconButton("history", "تاریخچه", self.history_requested.emit)))
        bar.addWidget(self._register(
            IconButton("settings", "تنظیمات", self.show_settings)))
        header.addWidget(toolbar)
        layout.addLayout(header)

        self.capture_btn = self._register(
            CaptureButton(self.capture_requested.emit))
        layout.addWidget(self.capture_btn)

        self.segmented = self._register(
            SegmentedControl([label for _mode, label in MODES]))
        self.mode_buttons = {mode: button for (mode, _label), button
                             in zip(MODES, self.segmented.buttons)}
        self.mode_buttons["explain"].setChecked(True)
        # v1 attribute names, kept for compatibility.
        self.short_btn = self.mode_buttons["answer"]
        self.full_btn = self.mode_buttons["explain"]
        layout.addWidget(self.segmented)

        layout.addWidget(self._answer_card(), 1)

        actions = QtWidgets.QHBoxLayout()
        actions.setSpacing(6)
        self.new_btn = _button("سؤال جدید", self._on_new_question, "ghost")
        self.new_btn.hide()
        actions.addWidget(self.new_btn)
        self.copy_btn = _button("کپی جواب", self._copy, "ghost")
        self.copy_btn.hide()
        actions.addWidget(self.copy_btn)
        self.simple_btn = _button("ساده‌تر بگو",
                                  self.simplify_requested.emit, "ghost")
        self.simple_btn.hide()
        actions.addWidget(self.simple_btn)
        actions.addStretch()
        self.status = _label("", "status")
        self.status.setAlignment(Qt.AlignmentFlag.AlignLeft
                                 | Qt.AlignmentFlag.AlignVCenter)
        actions.addWidget(self.status)
        layout.addLayout(actions)

        row = QtWidgets.QHBoxLayout()
        row.setSpacing(10)
        self.input = QtWidgets.QPlainTextEdit()
        self.input.setPlaceholderText(PLACEHOLDER)
        self.input.setFixedHeight(44)
        self.input.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.input.installEventFilter(self)
        _auto_direction(self.input)
        row.addWidget(self.input, 1)
        self.send_btn = self._register(SendButton(self._on_send))
        row.addWidget(self.send_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(row)
        return page

    def _answer_card(self):
        card = QtWidgets.QFrame()
        card.setObjectName("card")
        stack = QtWidgets.QStackedLayout(card)
        stack.setContentsMargins(14, 12, 14, 12)

        empty = QtWidgets.QWidget()
        empty_layout = QtWidgets.QVBoxLayout(empty)
        empty_layout.setSpacing(8)
        empty_layout.addStretch(2)
        badge = self._register(_Badge("؟"))
        empty_layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addWidget(
            _label("سؤالی بپرسید", "empty-title",
                   Qt.AlignmentFlag.AlignHCenter))
        empty_layout.addWidget(_label(
            "دور سؤال روی صفحه کادر بکشید، یا آن را پایین بنویسید.\n"
            "جواب مستقیم اول می‌آید، توضیح بعد از آن.",
            "muted", Qt.AlignmentFlag.AlignHCenter))
        empty_layout.addStretch(3)
        stack.addWidget(empty)

        loading = QtWidgets.QWidget()
        loading_layout = QtWidgets.QVBoxLayout(loading)
        loading_layout.setSpacing(12)
        loading_layout.addStretch(2)
        self.spinner = self._register(_Spinner())
        loading_layout.addWidget(self.spinner, 0,
                                 Qt.AlignmentFlag.AlignHCenter)
        loading_layout.addWidget(_label(
            "در حال فکر کردن…", "muted", Qt.AlignmentFlag.AlignHCenter))
        loading_layout.addStretch(3)
        stack.addWidget(loading)

        error = QtWidgets.QWidget()
        error_layout = QtWidgets.QVBoxLayout(error)
        error_layout.setSpacing(8)
        error_layout.addStretch(2)
        error_layout.addWidget(self._register(_Badge("!", danger=True)), 0,
                               Qt.AlignmentFlag.AlignHCenter)
        self.error_title = _label("", "error-title",
                                  Qt.AlignmentFlag.AlignHCenter)
        error_layout.addWidget(self.error_title)
        self.error_hint = _label("", "muted", Qt.AlignmentFlag.AlignHCenter)
        error_layout.addWidget(self.error_hint)
        error_layout.addStretch(3)
        stack.addWidget(error)

        self.text = QtWidgets.QTextBrowser()
        self.text.setOpenExternalLinks(True)
        _auto_direction(self.text)
        stack.addWidget(self.text)

        self.card_stack = stack
        return card

    def _page_header(self, title):
        header = QtWidgets.QHBoxLayout()
        header.setSpacing(6)
        header.addWidget(self._register(
            IconButton("back", "بازگشت", self.show_main)))
        header.addWidget(_label(title, "page-title"))
        header.addStretch()
        return header

    def _settings_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addLayout(self._page_header("تنظیمات"))

        card = QtWidgets.QFrame()
        card.setObjectName("card")
        inner = QtWidgets.QVBoxLayout(card)
        inner.setContentsMargins(16, 16, 16, 16)
        inner.setSpacing(10)
        inner.addWidget(_label("اتصال به Gemini", "page-title"))
        intro = _label(
            'کلید خود را از <a href="https://aistudio.google.com/apikey">'
            "Google AI Studio</a> بگیرید و اینجا وارد کنید.")
        intro.setOpenExternalLinks(True)
        inner.addWidget(intro)
        self.key_input = QtWidgets.QLineEdit()
        self.key_input.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText("کلید API را اینجا بچسبانید")
        self.key_input.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.key_input.returnPressed.connect(self._save_key)
        inner.addWidget(self.key_input)
        inner.addWidget(_button("ذخیره کلید", self._save_key, "primary"))
        layout.addWidget(card)

        store = "Keychain مک" if sys.platform == "darwin" else \
            "Credential Manager ویندوز"
        layout.addWidget(_label(
            f"کلید در {store} ذخیره می‌شود و جایی فرستاده نمی‌شود. "
            "تصویر و متن سؤال برای پاسخ به Google می‌رود؛ "
            "اطلاعات خصوصی را انتخاب نکنید."))
        layout.addStretch()
        return page

    def _history_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addLayout(self._page_header("تاریخچه"))
        self.history_list = QtWidgets.QListWidget()
        self.history_list.itemClicked.connect(self._open_item)
        layout.addWidget(self.history_list, 1)
        self.history_empty = _label(
            "هنوز سؤالی نپرسیده‌اید.", "muted",
            Qt.AlignmentFlag.AlignHCenter)
        self.history_empty.hide()
        layout.addWidget(self.history_empty)
        self.clear_btn = _button("پاک کردن تاریخچه", self._confirm_clear,
                                 "danger-ghost")
        layout.addWidget(self.clear_btn)
        return page

    # -- behaviour ----------------------------------------------------------
    def show_history(self, history):
        self._history = history
        self.clear_btn.setText("پاک کردن تاریخچه")
        self.history_list.clear()
        for item in history.items:
            question = item["question"][:60]
            row = QtWidgets.QListWidgetItem(question)
            if question[:1].isascii() and question[:1].isalpha():
                # Isolate LTR text so it does not render reversed in RTL.
                row.setText("\u2066" + question + "\u2069")
                row.setTextAlignment(Qt.AlignmentFlag.AlignLeft
                                     | Qt.AlignmentFlag.AlignVCenter)
            row.setData(Qt.ItemDataRole.UserRole, item)
            self.history_list.addItem(row)
        empty = not history.items
        self.history_list.setVisible(not empty)
        self.history_empty.setVisible(empty)
        self.clear_btn.setVisible(not empty)
        self.pages.setCurrentIndex(2)

    def _open_item(self, row):
        item = row.data(Qt.ItemDataRole.UserRole)
        if self.send_btn.isEnabled():
            self.set_answer(item["answer"], item["mode"])
            # "Simpler" applies to the live question only.
            self.simple_btn.hide()
            self.new_btn.hide()
            self.show_main()

    def _confirm_clear(self):
        if self.clear_btn.text() == "مطمئنید؟ دوباره بزنید":
            self._history.clear()
            self.show_history(self._history)
        else:
            self.clear_btn.setText("مطمئنید؟ دوباره بزنید")

    def show_settings(self):
        self.pages.setCurrentIndex(1)

    def show_main(self):
        self.pages.setCurrentIndex(0)

    @property
    def mode(self):
        for mode, button in self.mode_buttons.items():
            if button.isChecked():
                return mode
        return "explain"

    def set_follow_up(self, active):
        """After an answer, the input becomes a follow-up box."""
        self.input.setPlaceholderText(
            PLACEHOLDER_FOLLOW_UP if active else PLACEHOLDER)
        self.new_btn.setVisible(active)

    def _on_new_question(self):
        self.set_follow_up(False)
        self.text.clear()
        self.card_stack.setCurrentIndex(0)
        self.copy_btn.hide()
        self.simple_btn.hide()
        self.status.setText("")
        self.new_question_requested.emit()
        self.input.setFocus()

    def eventFilter(self, obj, event):
        if (obj is self.input and event.type() == QtCore.QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self._on_send()
            return True
        return super().eventFilter(obj, event)

    def _on_send(self):
        text = self.input.toPlainText().strip()
        if text and self.send_btn.isEnabled():
            self.text_submitted.emit(text, self.mode)
            self.input.clear()

    def _save_key(self):
        key = self.key_input.text().strip()
        if key:
            self.key_input.clear()
            self.key_saved.emit(key)

    def set_status(self, message):
        self.status.setText(message)

    def set_busy(self, busy):
        self.send_btn.setEnabled(not busy)
        self.capture_btn.setEnabled(not busy)
        for button in (self.new_btn, self.copy_btn, self.simple_btn):
            button.setEnabled(not busy)

    def set_loading(self):
        self.text.clear()
        self.copy_btn.hide()
        self.simple_btn.hide()
        self.card_stack.setCurrentIndex(1)
        self.status.setText("")

    def set_answer(self, text, mode="explain"):
        self.status.setText("")
        if mode in ("answer", "quick"):
            self.text.setPlainText(text)
        else:
            self.text.setMarkdown(text)
        self._polish_document()
        self.card_stack.setCurrentIndex(3)
        self.copy_btn.show()
        self.simple_btn.show()

    def _polish_document(self):
        """Comfortable line height for mixed RTL/LTR answers."""
        document = self.text.document()
        cursor = QtGui.QTextCursor(document)
        cursor.select(QtGui.QTextCursor.SelectionType.Document)
        block = QtGui.QTextBlockFormat()
        block.setLineHeight(150, QtGui.QTextBlockFormat.LineHeightTypes
                            .ProportionalHeight.value)
        block.setBottomMargin(6)
        cursor.mergeBlockFormat(block)
        cursor.clearSelection()
        cursor.setPosition(0)
        self.text.setTextCursor(cursor)

    def set_error(self, message):
        self.copy_btn.hide()
        self.simple_btn.hide()
        self.status.setText("")
        title, hint, _ = _friendly_error(message)
        self.error_title.setText(title)
        self.error_hint.setText(hint)
        self.card_stack.setCurrentIndex(2)

    def _copy(self):
        QtWidgets.QApplication.clipboard().setText(self.text.toPlainText())
        self.status.setText("کپی شد")


def _friendly_error(message):
    """Split 'title\\nhint'; defensively strip any raw HTML/JSON dump."""
    lines = []
    for line in str(message).splitlines():
        line = re.sub(r"<[^>]+>", " ", line).strip()
        if line and not line.startswith(("{", "}", "[", "]")):
            lines.append(re.sub(r"\s+", " ", line))
    if not lines:
        return "مشکلی پیش آمد", "دوباره تلاش کنید.", ""
    title = lines[0][:90]
    hint = " ".join(lines[1:])[:220]
    return title, hint, ""
