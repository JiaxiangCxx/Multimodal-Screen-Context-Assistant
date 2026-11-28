
"""Local-only consent dialog for ScreenSense AI analysis."""

from pathlib import Path
import hashlib
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QLabel,
    QRadioButton,
    QPlainTextEdit,
    QPushButton,
    QHBoxLayout,
    QScrollArea,
    QMessageBox,
)


class AIConsentDialog(QDialog):
    """Review evidence before approving a future AI request."""

    def __init__(self, screenshot_path, ocr_text, parent=None):
        super().__init__(parent)

        self.screenshot_path = Path(screenshot_path)
        self.approved_evidence = None

        try:
            self.screenshot_bytes = self.screenshot_path.read_bytes()
        except OSError:
            self.screenshot_bytes = None

        self.setWindowTitle("ScreenSense - AI Analysis Consent")
        self.resize(850, 700)

        layout = QVBoxLayout(self)

        heading = QLabel("Review Evidence Before AI Analysis")
        heading.setStyleSheet("font-size: 20px; font-weight: bold;")
        layout.addWidget(heading)

        warning = QLabel(
            "Nothing will be uploaded until you explicitly approve. "
            "Review the screenshot and OCR text for sensitive information."
        )
        warning.setWordWrap(True)
        layout.addWidget(warning)

        self.screenshot_option = QRadioButton("Screenshot + OCR")
        self.ocr_only_option = QRadioButton("OCR only")

        self.ocr_only_option.setChecked(True)

        layout.addWidget(self.screenshot_option)
        layout.addWidget(self.ocr_only_option)

        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(200)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.preview)
        layout.addWidget(scroll)

        self.ocr_editor = QPlainTextEdit()
        self.ocr_editor.setPlainText(ocr_text)
        self.ocr_editor.setPlaceholderText(
            "Review and remove sensitive information from OCR text."
        )

        layout.addWidget(QLabel("OCR text (editable):"))
        layout.addWidget(self.ocr_editor)

        buttons = QHBoxLayout()

        cancel_button = QPushButton("Cancel")
        approve_button = QPushButton("Approve Selected Evidence")

        cancel_button.clicked.connect(self.reject)
        approve_button.clicked.connect(self.approve)

        buttons.addWidget(cancel_button)
        buttons.addWidget(approve_button)

        layout.addLayout(buttons)

        self.screenshot_option.toggled.connect(self.update_preview)

        self.update_preview()

    def update_preview(self):
        if self.screenshot_option.isChecked():
            pixmap = QPixmap()
            if self.screenshot_bytes is not None:
                pixmap.loadFromData(self.screenshot_bytes, "PNG")

            if pixmap.isNull():
                self.preview.setText("Screenshot unavailable")
            else:
                self.preview.setPixmap(
                    pixmap.scaled(
                        760,
                        350,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        else:
            self.preview.clear()
            self.preview.setText("OCR-only mode: Screenshot will not be sent.")

    def approve(self):
        include_screenshot = self.screenshot_option.isChecked()
        reviewed_ocr = self.ocr_editor.toPlainText().strip()

        # Initialize for both OCR-only and screenshot modes.
        screenshot_sha256 = None

        if not include_screenshot and not reviewed_ocr:
            QMessageBox.warning(
                self,
                "No evidence selected",
                "OCR-only analysis requires some text.\n\n"
                "Please keep relevant OCR text or cancel the request."
            )
            return

        if include_screenshot:
            if self.screenshot_bytes is None:
                QMessageBox.warning(
                    self,
                    "Missing screenshot",
                    "The selected screenshot is unavailable."
                )
                return

            confirmation = QMessageBox.question(
                self,
                "Confirm screenshot",
                "Have you checked the screenshot for passwords, "
                "API keys, personal information, and other sensitive data?\n\n"
                "This version does not redact screenshot pixels. "
                "Choose OCR-only if the screenshot contains sensitive information.",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )

            if confirmation != QMessageBox.StandardButton.Yes:
                return

            screenshot_sha256 = hashlib.sha256(
                self.screenshot_bytes
            ).hexdigest()

        self.approved_evidence = {
            "mode": (
                "screenshot_and_ocr"
                if include_screenshot
                else "ocr_only"
            ),
            "screenshot_path": (
                str(self.screenshot_path)
                if include_screenshot
                else None
            ),
            "ocr_text": reviewed_ocr,
            "screenshot_sha256": screenshot_sha256,
            "screenshot_bytes": (
                self.screenshot_bytes
                if include_screenshot
                else None
            ),
        }

        self.accept()
