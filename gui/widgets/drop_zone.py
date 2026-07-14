"""
Drop Zone Widget - Drag & drop area for video/audio files.
iOS-inspired: frosted card, gentle animations, clean states.
"""

import os
from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFileDialog
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QDragEnterEvent, QDropEvent

from gui.styles.theme import Colors, Sizes


class DropZone(QFrame):
    """
    Drag & drop zone for video/audio files.
    Supports click-to-browse and drag-from-explorer.

    Signals:
        file_selected(str): Emitted when a valid file is selected.
    """

    file_selected = pyqtSignal(str)

    SUPPORTED_EXTENSIONS = {
        '.mp4', '.mp3', '.wav', '.m4a', '.flac',
        '.ogg', '.webm', '.avi', '.mkv', '.mov'
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._file_path = None
        self._is_hovering = False
        # Thư mục mở sẵn khi bấm chọn file — được nhớ giữa các phiên.
        self.start_dir = ""
        self.setAcceptDrops(True)
        self.setMinimumHeight(160)
        self.setMaximumHeight(200)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._setup_ui()
        self._apply_default_style()

    def _setup_ui(self):
        """Build the internal UI layout."""
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(8)
        layout.setContentsMargins(24, 20, 24, 20)

        # Film icon — large, centered
        self.icon_label = QLabel("🎬")
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setStyleSheet(
            "font-size: 36px; background: transparent; border: none;"
        )

        # Main instruction text
        self.text_label = QLabel("Kéo thả video vào đây")
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text_label.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: 15px; font-weight: 600; "
            f"background: transparent; border: none;"
        )

        # Sub text — supported formats
        self.sub_label = QLabel("hoặc nhấn để chọn file  ·  MP4, MKV, AVI, MP3, WAV")
        self.sub_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sub_label.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: 12px; "
            f"background: transparent; border: none;"
        )

        # File info label (hidden by default)
        self.file_info_label = QLabel("")
        self.file_info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.file_info_label.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: 12px; "
            f"background: transparent; border: none;"
        )
        self.file_info_label.hide()

        # Clear button (hidden by default)
        self.clear_btn = QPushButton("Xóa file")
        self.clear_btn.setFixedWidth(90)
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self.clear_file)
        self.clear_btn.hide()
        self.clear_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                color: {Colors.TEXT_SECONDARY};
                border: 1px solid {Colors.BORDER};
                border-radius: {Sizes.BORDER_RADIUS_XS}px;
                padding: 5px 14px;
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                color: {Colors.ERROR};
                border-color: {Colors.ERROR};
            }}
        """)

        layout.addStretch()
        layout.addWidget(self.icon_label)
        layout.addWidget(self.text_label)
        layout.addWidget(self.sub_label)
        layout.addWidget(self.file_info_label)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        btn_layout.addWidget(self.clear_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        layout.addStretch()

    def _apply_default_style(self):
        """Apply the default dashed-border style — subtle invitation."""
        self.setStyleSheet(f"""
            DropZone {{
                background-color: {Colors.BG_CARD};
                border: 2px dashed rgba(139, 148, 158, 0.2);
                border-radius: {Sizes.BORDER_RADIUS}px;
            }}
        """)

    def _apply_hover_style(self):
        """Apply the drag-hover highlighted style — glowing accent."""
        self.setStyleSheet(f"""
            DropZone {{
                background-color: {Colors.ACCENT_LIGHT};
                border: 2px dashed {Colors.ACCENT_PRIMARY};
                border-radius: {Sizes.BORDER_RADIUS}px;
            }}
        """)

    def _apply_file_loaded_style(self):
        """Apply the file-loaded style — confirmed green."""
        self.setStyleSheet(f"""
            DropZone {{
                background-color: rgba(45, 164, 78, 0.06);
                border: 1.5px solid rgba(45, 164, 78, 0.35);
                border-radius: {Sizes.BORDER_RADIUS}px;
            }}
        """)

    # ---- Public API ----

    @property
    def file_path(self) -> str:
        """Return the currently selected file path, or None."""
        return self._file_path

    def set_file(self, path: str):
        """
        Set the selected file and update the UI.

        Args:
            path: Absolute path to the video/audio file.
        """
        if not path or not os.path.isfile(path):
            return

        ext = os.path.splitext(path)[1].lower()
        if ext not in self.SUPPORTED_EXTENSIONS:
            return

        self._file_path = path
        filename = os.path.basename(path)
        size_mb = os.path.getsize(path) / (1024 * 1024)

        self.icon_label.setText("✅")
        self.text_label.setText(filename)
        self.text_label.setStyleSheet(
            f"color: {Colors.SUCCESS}; font-size: 15px; font-weight: 600; "
            f"background: transparent; border: none;"
        )
        self.sub_label.hide()
        self.file_info_label.setText(f"{size_mb:.1f} MB  ·  {ext.upper().lstrip('.')}")
        self.file_info_label.show()
        self.clear_btn.show()
        self._apply_file_loaded_style()

        self.file_selected.emit(path)

    def clear_file(self):
        """Clear the current file selection and reset UI."""
        self._file_path = None
        self.icon_label.setText("🎬")
        self.text_label.setText("Kéo thả video vào đây")
        self.text_label.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: 15px; font-weight: 600; "
            f"background: transparent; border: none;"
        )
        self.sub_label.show()
        self.file_info_label.hide()
        self.clear_btn.hide()
        self._apply_default_style()

    def set_enabled_state(self, enabled: bool):
        """Enable or disable the drop zone during processing."""
        self.setAcceptDrops(enabled)
        if enabled:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ForbiddenCursor)

    # ---- Event Handlers ----

    def mousePressEvent(self, event):
        """Open file browser on click when no file is loaded."""
        if self._file_path is None:
            self._browse_file()

    def _browse_file(self):
        """Open a native file dialog to select video/audio."""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Chọn file video/audio",
            self.start_dir or "",
            "Video/Audio (*.mp4 *.mp3 *.wav *.m4a *.flac *.ogg *.webm *.avi *.mkv *.mov);;"
            "All Files (*)"
        )
        if file_path:
            self.set_file(file_path)

    def dragEnterEvent(self, event: QDragEnterEvent):
        """Accept drag if the file has a supported extension."""
        if event.mimeData().hasUrls():
            url = event.mimeData().urls()[0]
            if url.isLocalFile():
                ext = os.path.splitext(url.toLocalFile())[1].lower()
                if ext in self.SUPPORTED_EXTENSIONS:
                    event.acceptProposedAction()
                    self._is_hovering = True
                    self._apply_hover_style()
                    return
        event.ignore()

    def dragLeaveEvent(self, event):
        """Reset style when drag leaves the zone."""
        self._is_hovering = False
        if self._file_path:
            self._apply_file_loaded_style()
        else:
            self._apply_default_style()

    def dropEvent(self, event: QDropEvent):
        """Handle file drop."""
        self._is_hovering = False
        if event.mimeData().hasUrls():
            url = event.mimeData().urls()[0]
            if url.isLocalFile():
                self.set_file(url.toLocalFile())
