"""
Subtitle Page - Page for generating subtitles from video/audio files.
"""

import os
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTextEdit, QFileDialog, QFrame,
    QScrollArea, QMessageBox
)
from PyQt6.QtCore import Qt

from gui.styles.theme import Colors, Fonts, primary_button_style
from gui.widgets.drop_zone import DropZone
from gui.widgets.config_card import ConfigCard, create_combo


class SubtitlePage(QWidget):
    """
    Subtitle generation page.
    Supports SRT, VTT, and TXT output formats.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker = None
        self._output_path = None
        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self):
        """Build the page layout."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        # Page title
        title = QLabel("Tạo Phụ Đề")
        title.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: {Fonts.SIZE_XXL}px; "
            f"font-weight: 700; background: transparent; letter-spacing: -0.5px;"
        )
        layout.addWidget(title)

        subtitle = QLabel("Nhận dạng giọng nói và xuất phụ đề SRT/VTT/TXT")
        subtitle.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"background: transparent;"
        )
        layout.addWidget(subtitle)

        # Scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 8, 0)
        scroll_layout.setSpacing(16)

        # Drop zone
        self.drop_zone = DropZone()
        scroll_layout.addWidget(self.drop_zone)

        # Config card
        self.config_card = ConfigCard("⚙️ Cấu hình", "Thiết lập nhận dạng giọng nói")

        self.model_combo = create_combo(
            ["tiny", "base", "small", "medium", "large", "large-v2", "large-v3"],
            current=1
        )
        self.config_card.add_row("Model:", self.model_combo)

        self.lang_combo = create_combo(
            ["Tự động", "English (en)", "Japanese (ja)", "Korean (ko)",
             "Chinese (zh)", "French (fr)", "German (de)", "Spanish (es)",
             "Russian (ru)", "Vietnamese (vi)"],
            current=0
        )
        self.config_card.add_row("Ngôn ngữ:", self.lang_combo)

        self.format_combo = create_combo(["SRT", "VTT", "TXT"], current=0)
        self.config_card.add_row("Định dạng:", self.format_combo)

        scroll_layout.addWidget(self.config_card)

        # Output path
        output_layout = QHBoxLayout()
        output_label = QLabel("📂 Output:")
        output_label.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"background: transparent;"
        )
        self.output_btn = QPushButton("Chọn nơi lưu phụ đề...")
        self.output_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.output_btn.clicked.connect(self._browse_output)
        output_layout.addWidget(output_label)
        output_layout.addWidget(self.output_btn, stretch=1)
        scroll_layout.addLayout(output_layout)

        # Start button
        self.start_btn = QPushButton("📝  Tạo phụ đề")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.setFixedHeight(48)
        self.start_btn.setStyleSheet(primary_button_style())
        self.start_btn.setEnabled(False)
        scroll_layout.addWidget(self.start_btn)

        # Log console
        log_label = QLabel("📋 Log")
        log_label.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"font-weight: 600; background: transparent;"
        )
        scroll_layout.addWidget(log_label)

        self.log_console = QTextEdit()
        self.log_console.setReadOnly(True)
        self.log_console.setMinimumHeight(120)
        self.log_console.setMaximumHeight(200)
        self.log_console.setPlaceholderText("Log sẽ hiển thị ở đây...")
        scroll_layout.addWidget(self.log_console)

        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)
        layout.addWidget(scroll, stretch=1)

    def _connect_signals(self):
        self.drop_zone.file_selected.connect(self._on_file_selected)
        self.start_btn.clicked.connect(self._start_subtitle)

    def _on_file_selected(self, path: str):
        self.start_btn.setEnabled(True)
        ext = self.format_combo.currentText().lower()
        base = os.path.splitext(os.path.basename(path))[0]
        out_dir = os.path.join(os.path.dirname(path), "output")
        self._output_path = os.path.join(out_dir, f"{base}.{ext}")
        self.output_btn.setText(f"📂 {self._output_path}")

    def _browse_output(self):
        fmt = self.format_combo.currentText().lower()
        path, _ = QFileDialog.getSaveFileName(
            self, "Chọn nơi lưu phụ đề", self._output_path or "",
            f"Subtitle Files (*.{fmt});;All Files (*)"
        )
        if path:
            self._output_path = path
            self.output_btn.setText(f"📂 {path}")

    def _get_language_code(self):
        lang_map = {
            "Tự động": None, "English (en)": "en", "Japanese (ja)": "ja",
            "Korean (ko)": "ko", "Chinese (zh)": "zh", "French (fr)": "fr",
            "German (de)": "de", "Spanish (es)": "es", "Russian (ru)": "ru",
            "Vietnamese (vi)": "vi",
        }
        return lang_map.get(self.lang_combo.currentText())

    def _start_subtitle(self):
        if not self.drop_zone.file_path:
            return
        if not self._output_path:
            QMessageBox.warning(self, "Thiếu output", "Vui lòng chọn nơi lưu phụ đề.")
            return

        out_dir = os.path.dirname(self._output_path)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)

        config = {
            "input_path": self.drop_zone.file_path,
            "output_path": self._output_path,
            "model": self.model_combo.currentText(),
            "language": self._get_language_code(),
            "format": self.format_combo.currentText().lower(),
            "device": None,
        }

        self.start_btn.setEnabled(False)
        self.start_btn.setText("⏳ Đang xử lý...")
        self.log_console.clear()

        from gui.workers.pipeline_worker import SubtitleWorker
        self._worker = SubtitleWorker(config)
        self._worker.log_message.connect(self._on_log)
        self._worker.finished_signal.connect(self._on_finished)
        self._worker.error_signal.connect(self._on_error)
        self._worker.start()

    def _on_log(self, msg: str):
        self.log_console.append(msg)
        scrollbar = self.log_console.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _on_finished(self, path: str):
        self.start_btn.setEnabled(True)
        self.start_btn.setText("📝  Tạo phụ đề")
        QMessageBox.information(self, "Hoàn tất!", f"📝 Phụ đề đã lưu:\n{path}")

    def _on_error(self, error: str):
        self.start_btn.setEnabled(True)
        self.start_btn.setText("📝  Tạo phụ đề")
        self._on_log(f"❌ LỖI: {error}")
        QMessageBox.critical(self, "Lỗi", f"Đã xảy ra lỗi:\n{error[:500]}")
