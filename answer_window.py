from PySide6 import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
LIGHT = dict(bg="#F5F7FA", card="#FFFFFF", ink="#1B2435", muted="#667085",
             line="#D9DFE8", accent="#0F766E", on="#FFFFFF", soft="#E3F1EF")
DARK = dict(bg="#171C26", card="#202734", ink="#E9EDF4", muted="#9AA5B8",
            line="#343E50", accent="#3FC1B0", on="#0C1F1C", soft="#1F3A3B")
STYLE = """
QWidget {{ background: {bg}; color: {ink}; font-size: 14px; }}
QLabel#title {{ font-size: 18px; font-weight: 700; }}
QLabel#muted {{ color: {muted}; font-size: 12px; }}
QTextBrowser, QPlainTextEdit, QLineEdit {{ background: {card};
    border: 1px solid {line}; border-radius: 12px; padding: 8px; }}
QPlainTextEdit:focus, QLineEdit:focus {{ border-color: {accent}; }}
QPushButton {{ background: {card}; border: 1px solid {line};
    border-radius: 10px; padding: 7px 14px; }}
QPushButton:focus {{ border-color: {accent}; }}
QPushButton#primary {{ background: {accent}; color: {on}; border: none; }}
QPushButton#capture {{ background: {soft}; border: 2px dashed {accent};
    border-radius: 14px; padding: 18px; font-size: 16px; font-weight: 600; }}
QPushButton:checked {{ background: {soft}; border-color: {accent}; }}
QPushButton:disabled {{ color: {muted}; background: {line}; }}
QProgressBar {{ border: none; background: {line}; max-height: 3px; }}
QProgressBar::chunk {{ background: {accent}; }}
"""
EMPTY = "\u200fدور سؤال کادر بکشید، یا آن را پایین بنویسید"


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

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Study Helper")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(400, 580)
        self.setMinimumSize(340, 460)
        scheme = QtGui.QGuiApplication.styleHints().colorScheme()
        self.setStyleSheet(STYLE.format(
            **(DARK if scheme == Qt.ColorScheme.Dark else LIGHT)))
        self.pages = QtWidgets.QStackedWidget()
        self.pages.addWidget(self._main_page())
        self.pages.addWidget(self._settings_page())
        self.pages.addWidget(self._history_page())
        QtWidgets.QVBoxLayout(self).addWidget(self.pages)

    def _main_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setSpacing(10)

        header = QtWidgets.QHBoxLayout()
        header.addWidget(_label("Study Helper", "title"))
        header.addStretch()
        header.addWidget(_button("تاریخچه", self.history_requested.emit))
        header.addWidget(_button("تنظیمات", self.show_settings))
        layout.addLayout(header)

        self.capture_btn = _button(
            "انتخاب سؤال از صفحه\n\u2066⌘ ⇧ 2\u2069", self.capture_requested.emit, "capture")
        layout.addWidget(self.capture_btn)

        modes = QtWidgets.QHBoxLayout()
        self.short_btn = _button("جواب کوتاه", lambda: None)
        self.full_btn = _button("توضیح کامل", lambda: None)
        group = QtWidgets.QButtonGroup(self)
        for button in (self.short_btn, self.full_btn):
            button.setCheckable(True)
            group.addButton(button)
            modes.addWidget(button)
        self.full_btn.setChecked(True)
        layout.addLayout(modes)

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
        self.input.setFixedHeight(56)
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
        layout.addWidget(_label(
            "کلید در Keychain مک ذخیره می‌شود. تصویر و متن سؤال برای پاسخ "
            "به Google فرستاده می‌شوند؛ اطلاعات خصوصی را انتخاب نکنید."))
        layout.addStretch()
        layout.addWidget(_button("بازگشت", self.show_main))
        return page

    def _history_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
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
        return "quick" if self.short_btn.isChecked() else "detailed"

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

    def set_answer(self, text, mode="detailed"):
        self.progress.hide()
        self.status.setText("")
        if mode == "quick":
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
