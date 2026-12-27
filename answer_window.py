"""Compact answer window, styled after zzodrive's Apple-like design tokens.

Glass pills, 18-24px radii, system blue (#0a6fe0), clean typography,
light/dark following the OS. Same compact size class as v1 (400x580).
"""
import sys

from PySide6 import QtCore, QtGui, QtWidgets

from hotkeys import HOTKEY_LABEL

Qt = QtCore.Qt
# Style tokens adapted from zzodrive (web/static/css/style.css).
LIGHT = dict(bg="#f2f2f4", card="#ffffff", glass="#f4f2f2", pill="#ffffff",
             ink="#1d1d1f", muted="#6c6c70", line="rgba(0,0,0,0.09)",
             accent="#0a6fe0", accent_dark="#0a63d1", on="#ffffff",
             soft="#e3eefb", sel="#e8e8ea")
DARK = dict(bg="#1e1e1f", card="#2c2c2e", glass="#242426", pill="#3a3a3c",
            ink="#f5f5f7", muted="#a9a9ae", line="rgba(255,255,255,0.12)",
            accent="#4ea1ff", accent_dark="#0a63d1", on="#ffffff",
            soft="#14304d", sel="#3a3a3c")
STYLE = """
QWidget {{ background: {bg}; color: {ink}; font-size: 14px; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: 17px; font-weight: 700; }}
QLabel#muted {{ color: {muted}; font-size: 12px; }}
QFrame#card {{ background: {card}; border: 1px solid {line};
    border-radius: 18px; }}
QTextBrowser {{ background: {card}; border: 1px solid {line};
    border-radius: 18px; padding: 12px; selection-background-color: {accent}; }}
QPlainTextEdit, QLineEdit {{ background: {card}; border: 1px solid {line};
    border-radius: 14px; padding: 8px 12px; }}
QPlainTextEdit:focus, QLineEdit:focus {{ border: 1.5px solid {accent}; }}
QPushButton {{ background: {pill}; border: 1px solid {line};
    border-radius: 16px; padding: 7px 14px; min-height: 20px; }}
QPushButton:hover {{ background: {sel}; }}
QPushButton:focus {{ border: 1.5px solid {accent}; }}
QPushButton#primary {{ background: {accent_dark}; color: {on}; border: none;
    font-weight: 600; padding: 9px 20px; }}
QPushButton#primary:hover {{ background: {accent}; }}
QPushButton#capture {{ background: {soft}; border: 2px dashed {accent};
    border-radius: 18px; padding: 16px; font-size: 15px; font-weight: 600;
    color: {accent}; }}
QPushButton#capture:hover {{ background: {sel}; }}
QFrame#segmented {{ background: {glass}; border: 1px solid {line};
    border-radius: 22px; }}
QPushButton#segment {{ background: transparent; border: none;
    border-radius: 18px; padding: 7px 6px; font-size: 13px; color: {muted}; }}
QPushButton#segment:checked {{ background: {pill}; color: {ink};
    font-weight: 600; border: 1px solid {line}; }}
QPushButton:disabled {{ color: {muted}; }}
QProgressBar {{ border: none; background: {sel}; max-height: 3px;
    border-radius: 2px; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 2px; }}
QListWidget {{ background: {card}; border: 1px solid {line};
    border-radius: 18px; padding: 6px; }}
QListWidget::item {{ padding: 8px 10px; border-radius: 10px; }}
QListWidget::item:hover {{ background: {sel}; }}
QScrollBar:vertical {{ background: transparent; width: 8px; }}
QScrollBar::handle:vertical {{ background: {muted}; border-radius: 4px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
"""
EMPTY = "\u200fدور سؤال کادر بکشید، یا آن را پایین بنویسید"
MODES = (("answer", "فقط جواب"), ("explain", "جواب + توضیح"),
         ("steps", "قدم‌به‌قدم"))


def _button(text, slot, name=""):
    button = QtWidgets.QPushButton(text)
    button.setObjectName(name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.clicked.connect(lambda *_: slot())
    return button


def _label(text, name="muted"):
    label = QtWidgets.QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    return label


def _auto_direction(editor):
    document = editor.document()
    option = document.defaultTextOption()
    option.setTextDirection(Qt.LayoutDirection.LayoutDirectionAuto)
    document.setDefaultTextOption(option)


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
        font.setFamilies(["SF Pro Text", "Segoe UI", "Vazirmatn",
                          "Helvetica Neue", "Arial"])
        self.setFont(font)
        self._apply_theme()
        hints = QtGui.QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(lambda *_: self._apply_theme())
        self.pages = QtWidgets.QStackedWidget()
        self.pages.addWidget(self._main_page())
        self.pages.addWidget(self._settings_page())
        self.pages.addWidget(self._history_page())
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addWidget(self.pages)

    def _apply_theme(self):
        scheme = QtGui.QGuiApplication.styleHints().colorScheme()
        self.setStyleSheet(STYLE.format(
            **(DARK if scheme == Qt.ColorScheme.Dark else LIGHT)))

    def _main_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header = QtWidgets.QHBoxLayout()
        header.addWidget(_label("Study Helper", "title"))
        header.addStretch()
        header.addWidget(_button("تاریخچه", self.history_requested.emit))
        header.addWidget(_button("تنظیمات", self.show_settings))
        layout.addLayout(header)

        self.capture_btn = _button(
            f"انتخاب سؤال از صفحه\n\u2066{HOTKEY_LABEL}\u2069",
            self.capture_requested.emit, "capture")
        layout.addWidget(self.capture_btn)

        # Segmented control: the three agent modes.
        segmented = QtWidgets.QFrame()
        segmented.setObjectName("segmented")
        seg_layout = QtWidgets.QHBoxLayout(segmented)
        seg_layout.setContentsMargins(4, 4, 4, 4)
        seg_layout.setSpacing(2)
        self.mode_buttons = {}
        group = QtWidgets.QButtonGroup(self)
        for mode, label in MODES:
            button = _button(label, lambda: None)
            button.setObjectName("segment")
            button.setCheckable(True)
            group.addButton(button)
            seg_layout.addWidget(button, 1)
            self.mode_buttons[mode] = button
        self.mode_buttons["explain"].setChecked(True)
        # v1 attribute names, kept for compatibility.
        self.short_btn = self.mode_buttons["answer"]
        self.full_btn = self.mode_buttons["explain"]
        layout.addWidget(segmented)

        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)

        self.text = QtWidgets.QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.setPlaceholderText(EMPTY)
        _auto_direction(self.text)
        layout.addWidget(self.text, 1)

        status = QtWidgets.QHBoxLayout()
        self.status = _label("")
        status.addWidget(self.status, 1)
        self.new_btn = _button("سؤال جدید", self._on_new_question)
        self.new_btn.hide()
        status.addWidget(self.new_btn)
        self.copy_btn = _button("کپی جواب", self._copy)
        self.copy_btn.hide()
        status.addWidget(self.copy_btn)
        self.simple_btn = _button("ساده‌تر بگو", self.simplify_requested.emit)
        self.simple_btn.hide()
        status.addWidget(self.simple_btn)
        layout.addLayout(status)

        row = QtWidgets.QHBoxLayout()
        self.input = QtWidgets.QPlainTextEdit()
        self.input.setPlaceholderText("\u200fسؤال را بنویسید و Enter بزنید")
        self.input.setFixedHeight(52)
        self.input.installEventFilter(self)
        _auto_direction(self.input)
        row.addWidget(self.input, 1)
        self.send_btn = _button("بپرس", self._on_send, "primary")
        row.addWidget(self.send_btn)
        layout.addLayout(row)
        return page

    def _settings_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(_label("اتصال به Gemini", "title"))
        layout.addWidget(_label(
            'کلید رایگان یا پولی خود را از <a href="https://aistudio.google.com/apikey">'
            "Google AI Studio</a> بگیرید و اینجا وارد کنید."))
        layout.itemAt(1).widget().setOpenExternalLinks(True)
        self.key_input = QtWidgets.QLineEdit()
        self.key_input.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText("API key")
        layout.addWidget(self.key_input)
        layout.addWidget(_button("ذخیره کلید", self._save_key, "primary"))
        store = "Keychain مک" if sys.platform == "darwin" else \
            "Credential Manager ویندوز"
        layout.addWidget(_label(
            f"کلید در {store} ذخیره می‌شود. تصویر و متن سؤال برای پاسخ "
            "به Google فرستاده می‌شوند؛ اطلاعات خصوصی را انتخاب نکنید."))
        layout.addStretch()
        layout.addWidget(_button("بازگشت", self.show_main))
        return page

    def _history_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(_label("تاریخچه", "title"))
        self.history_list = QtWidgets.QListWidget()
        self.history_list.itemClicked.connect(self._open_item)
        layout.addWidget(self.history_list, 1)
        self.clear_btn = _button("پاک کردن تاریخچه", self._confirm_clear)
        layout.addWidget(self.clear_btn)
        layout.addWidget(_button("بازگشت", self.show_main))
        return page

    def show_history(self, history):
        self._history = history
        self.clear_btn.setText("پاک کردن تاریخچه")
        self.history_list.clear()
        for item in history.items:
            row = QtWidgets.QListWidgetItem(item["question"][:60])
            row.setData(Qt.ItemDataRole.UserRole, item)
            self.history_list.addItem(row)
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
            "\u200fسؤال پیگیری درباره همین سؤال… (Enter)"
            if active else "\u200fسؤال را بنویسید و Enter بزنید")
        self.new_btn.setVisible(active)

    def _on_new_question(self):
        self.set_follow_up(False)
        self.text.clear()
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

    def set_loading(self):
        self.text.clear()
        self.copy_btn.hide()
        self.simple_btn.hide()
        self.progress.show()
        self.status.setText("در حال فکر کردن…")

    def set_answer(self, text, mode="explain"):
        self.progress.hide()
        self.status.setText("")
        if mode in ("answer", "quick"):
            self.text.setPlainText(text)
        else:
            self.text.setMarkdown(text)
        self.copy_btn.show()
        self.simple_btn.show()

    def set_error(self, message):
        self.progress.hide()
        self.copy_btn.hide()
        self.simple_btn.hide()
        self.status.setText("مشکلی پیش آمد")
        self.text.setPlainText(message)

    def _copy(self):
        QtWidgets.QApplication.clipboard().setText(self.text.toPlainText())
        self.status.setText("کپی شد")
