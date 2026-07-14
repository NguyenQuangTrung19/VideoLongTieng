"""
Result Card Widget — a finished-video row shown after a run completes.

Displays the output file name + size and quick actions to play the video
or reveal it in the file explorer. Used on the Dub page to collect the
videos produced during the session below the (now-cleared) upload zone.
"""

import os
from PyQt6.QtWidgets import QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices

from gui.styles.theme import Colors, Fonts, Sizes


class ResultCard(QFrame):
    """A single completed-output row: name, size, and open/reveal actions.

    Works for both a finished video file and a batch output folder
    (``is_folder=True`` reveals the folder and hides the play button).
    """

    def __init__(self, path: str, is_folder: bool = False, parent=None):
        super().__init__(parent)
        self._path = path
        self._is_folder = is_folder
        self._setup_ui()

    def _setup_ui(self):
        self.setStyleSheet(f"""
            ResultCard {{
                background-color: {Colors.ACCENT_LIGHT};
                border: 1px solid {Colors.ACCENT_GLOW};
                border-radius: {Sizes.BORDER_RADIUS_SM}px;
            }}
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)

        icon = QLabel("📁" if self._is_folder else "🎬")
        icon.setStyleSheet("font-size: 22px; background: transparent; border: none;")
        icon.setFixedWidth(30)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)

        # Name + sub-info column
        info = QVBoxLayout()
        info.setSpacing(2)

        name = os.path.basename(self._path.rstrip("/\\")) or self._path
        name_label = QLabel(name)
        name_label.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: {Fonts.SIZE_MD}px; "
            f"font-weight: 600; background: transparent; border: none;"
        )
        info.addWidget(name_label)

        sub = self._subtitle_text()
        sub_label = QLabel(sub)
        sub_label.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_XS}px; "
            f"background: transparent; border: none;"
        )
        info.addWidget(sub_label)

        layout.addLayout(info, stretch=1)

        if not self._is_folder:
            play_btn = QPushButton("▶  Mở video")
            play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            play_btn.setFixedHeight(32)
            play_btn.setStyleSheet(self._action_style(primary=True))
            play_btn.clicked.connect(self._open_file)
            layout.addWidget(play_btn)

        folder_btn = QPushButton("📂  Thư mục")
        folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        folder_btn.setFixedHeight(32)
        folder_btn.setStyleSheet(self._action_style(primary=False))
        folder_btn.clicked.connect(self._open_folder)
        layout.addWidget(folder_btn)

    def _subtitle_text(self) -> str:
        try:
            if self._is_folder:
                return self._path
            size_mb = os.path.getsize(self._path) / (1024 * 1024)
            return f"✅ Hoàn tất  ·  {size_mb:.1f} MB"
        except OSError:
            return "✅ Hoàn tất"

    def _action_style(self, primary: bool) -> str:
        if primary:
            return f"""
                QPushButton {{
                    background: {Colors.ACCENT_PRIMARY}; color: white;
                    border: none; font-weight: 600; font-size: {Fonts.SIZE_SM}px;
                    border-radius: {Sizes.BORDER_RADIUS_XS}px; padding: 0 16px;
                }}
                QPushButton:hover {{ background: {Colors.ACCENT_SECONDARY}; }}
            """
        return f"""
            QPushButton {{
                background: {Colors.BG_CARD}; color: {Colors.TEXT_SECONDARY};
                border: 1px solid {Colors.BORDER}; font-size: {Fonts.SIZE_SM}px;
                border-radius: {Sizes.BORDER_RADIUS_XS}px; padding: 0 14px;
            }}
            QPushButton:hover {{
                color: {Colors.ACCENT_PRIMARY}; border-color: {Colors.ACCENT_PRIMARY};
            }}
        """

    def _open_file(self):
        if os.path.exists(self._path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(self._path)))

    def _open_folder(self):
        folder = self._path if self._is_folder else os.path.dirname(os.path.abspath(self._path))
        if os.path.isdir(folder):
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
