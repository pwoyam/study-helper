from PySide6 import QtCore, QtWidgets


class AnswerWindow(QtWidgets.QWidget):
    text_submitted = QtCore.Signal(str, str)  # (text, mode)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Study Helper")
        self.resize(380, 500)
        self.setMinimumSize(320, 360)
        self.setWindowFlags(
            QtCore.Qt.WindowType.Window
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
        )
        self.setStyleSheet(
            """
            QWidget { background: #0f1115; color: #e6e6e6; }
            QTextBrowser, QTextEdit {
                background: #171a21;
                border: 1px solid #2a2f3a;
                border-radius: 10px;
                padding: 8px;
                font-size: 13px;
            }
            QTextEdit { padding: 6px; }
            QPushButton {
                background: #2563eb;
                color: white;
                border: none;
                border-radius: 7px;
                padding: 7px 12px;
                font-size: 12px;
            }
            QPushButton:hover { background: #1d4ed8; }
            QPushButton:disabled { background: #1c2029; color: #6b7280; }
            QPushButton#ghost { background: #2a2f3a; }
            QPushButton#ghost:hover { background: #3a4152; }
            QPushButton#ghost:disabled { background: #1c2029; color: #6b7280; }
            QLabel#status { color: #9aa4b2; font-size: 11px; }
            QLabel#hint { color: #6b7280; font-size: 10px; }
            """
        )
        self._build_ui()

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.status = QtWidgets.QLabel("در حال آماده‌سازی...")
        self.status.setObjectName("status")
        layout.addWidget(self.status)

        self.text = QtWidgets.QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self._auto_direction(self.text)
        layout.addWidget(self.text, 1)

        self.input = QtWidgets.QTextEdit()
        self.input.setPlaceholderText("سوال... (⌘↩ = تشریحی، ⌘⇧↩ = تستی)")
        self.input.setMaximumHeight(64)
        self.input.setAcceptRichText(False)
        self._auto_direction(self.input)
        self.input.installEventFilter(self)
        layout.addWidget(self.input)

        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setSpacing(6)
        self.detailed_btn = QtWidgets.QPushButton("تشریحی")
        self.detailed_btn.clicked.connect(lambda: self._on_send("detailed"))
        self.quick_btn = QtWidgets.QPushButton("تستی")
        self.quick_btn.setObjectName("ghost")
        self.quick_btn.clicked.connect(lambda: self._on_send("quick"))
        self.copy_btn = QtWidgets.QPushButton("کپی")
        self.copy_btn.setObjectName("ghost")
        self.copy_btn.clicked.connect(self._copy)
        btn_row.addWidget(self.detailed_btn)
        btn_row.addWidget(self.quick_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.copy_btn)
        layout.addLayout(btn_row)

        hint = QtWidgets.QLabel("⌃⌥P: تشریحی | ⌃⌥⇧P: تستی | کادر بالا: متن")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == QtCore.QEvent.Type.KeyPress:
            if event.key() in (
                QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter
            ):
                mods = event.modifiers()
                if mods & QtCore.Qt.KeyboardModifier.ControlModifier:
                    if mods & QtCore.Qt.KeyboardModifier.ShiftModifier:
                        self._on_send("quick")
                    else:
                        self._on_send("detailed")
                    return True
        return super().eventFilter(obj, event)

    @staticmethod
    def _auto_direction(editor):
        """Right-to-left for Persian paragraphs, left-to-right for English."""
        document = editor.document()
        option = document.defaultTextOption()
        option.setTextDirection(QtCore.Qt.LayoutDirection.LayoutDirectionAuto)
        document.setDefaultTextOption(option)

    def _on_send(self, mode):
        text = self.input.toPlainText().strip()
        # While busy, keep the typed question instead of dropping it.
        if text and self.detailed_btn.isEnabled():
            self.text_submitted.emit(text, mode)
            self.input.clear()

    def set_status(self, message: str):
        self.status.setText(message)

    def set_busy(self, busy: bool):
        self.detailed_btn.setEnabled(not busy)
        self.quick_btn.setEnabled(not busy)

    def set_loading(self):
        self.status.setText("در حال پرسیدن از Gemini...")
        self.text.clear()

    def set_answer(self, text: str, mode: str = "detailed"):
        self.status.setText("آماده")
        if mode == "quick":
            self.text.setPlainText(text)
        else:
            self.text.setMarkdown(text)

    def set_error(self, message: str):
        self.status.setText("خطا")
        self.text.setPlainText(message)

    def _copy(self):
        answer = self.text.toPlainText()
        if answer:
            QtWidgets.QApplication.clipboard().setText(answer)
            self.status.setText("کپی شد ✅")
