"""
Main Window - Primary application window with sidebar navigation.
iOS-inspired design: clean sidebar, smooth navigation, refined spacing.
"""

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QStackedWidget, QFrame,
    QGraphicsDropShadowEffect
)
from PyQt6.QtCore import Qt, QSize, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QColor

from gui.styles.theme import Colors, Fonts, Sizes, sidebar_button_style
from gui.pages.dub_page import DubPage
from gui.pages.subtitle_page import SubtitlePage
from gui.pages.settings_page import SettingsPage
from gui.pages.history_page import HistoryPage


class SidebarButton(QPushButton):
    """Custom sidebar navigation button with icon and text."""

    def __init__(self, icon: str, text: str, parent=None):
        super().__init__(f"  {icon}   {text}", parent)
        self.setFixedHeight(48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(sidebar_button_style(active=False))

    def set_active(self, active: bool):
        """Update the button's visual state."""
        self.setStyleSheet(sidebar_button_style(active=active))


class MainWindow(QMainWindow):
    """
    Main application window with sidebar navigation and page stack.

    Layout:
        ┌──────────┬─────────────────────────────┐
        │          │                             │
        │ SIDEBAR  │      PAGE CONTENT           │
        │          │      (QStackedWidget)       │
        │          │                             │
        └──────────┴─────────────────────────────┘
    """

    PAGE_DUB = 0
    PAGE_SUBTITLE = 1
    PAGE_SETTINGS = 2
    PAGE_HISTORY = 3

    def __init__(self):
        super().__init__()
        self._current_page = 0
        self._setup_window()
        self._setup_ui()
        self._navigate_to(self.PAGE_DUB)

    def _setup_window(self):
        """Configure window properties."""
        self.setWindowTitle("VideoLongTieng — Lồng Tiếng Video")
        self.setMinimumSize(QSize(Sizes.WINDOW_MIN_WIDTH, Sizes.WINDOW_MIN_HEIGHT))
        self.resize(1300, 820)

        # Center on screen
        screen = self.screen().geometry()
        x = (screen.width() - 1300) // 2
        y = (screen.height() - 820) // 2
        self.move(x, y)

    def _setup_ui(self):
        """Build the main window layout."""
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ===== SIDEBAR =====
        sidebar = QFrame()
        sidebar.setFixedWidth(Sizes.SIDEBAR_WIDTH)
        sidebar.setStyleSheet(f"""
            QFrame {{
                background-color: {Colors.SIDEBAR_BG};
                border-right: 1px solid {Colors.BORDER};
            }}
        """)

        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)

        # Logo section — clean wordmark
        logo_frame = QFrame()
        logo_frame.setFixedHeight(76)
        logo_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {Colors.SIDEBAR_BG};
                border: none;
                border-bottom: 1px solid {Colors.BORDER};
            }}
        """)
        logo_layout = QVBoxLayout(logo_frame)
        logo_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_layout.setSpacing(2)

        logo_label = QLabel("VideoLongTieng")
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_label.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: {Fonts.SIZE_LG}px; "
            f"font-weight: 700; background: transparent; border: none; "
            f"letter-spacing: -0.3px;"
        )
        logo_layout.addWidget(logo_label)

        version_label = QLabel("v2.0 Desktop")
        version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version_label.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_XS}px; "
            f"background: transparent; border: none;"
        )
        logo_layout.addWidget(version_label)

        sidebar_layout.addWidget(logo_frame)
        sidebar_layout.addSpacing(16)

        # Navigation section label
        nav_label = QLabel("ĐIỀU HƯỚNG")
        nav_label.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: 10px; "
            f"font-weight: 700; padding-left: 24px; background: transparent; "
            f"border: none; letter-spacing: 1.5px;"
        )
        sidebar_layout.addWidget(nav_label)
        sidebar_layout.addSpacing(8)

        # Navigation buttons
        self.nav_buttons = []

        nav_items = [
            ("🎬", "Lồng Tiếng"),
            ("📝", "Phụ Đề"),
            ("⚙️", "Cài Đặt"),
            ("📋", "Lịch Sử"),
        ]

        for i, (icon, text) in enumerate(nav_items):
            btn = SidebarButton(icon, text)
            btn.clicked.connect(lambda checked, idx=i: self._navigate_to(idx))
            sidebar_layout.addWidget(btn)
            self.nav_buttons.append(btn)

        sidebar_layout.addStretch()

        # Footer info — minimal
        footer_frame = QFrame()
        footer_frame.setStyleSheet(f"""
            QFrame {{
                background: transparent;
                border: none;
                border-top: 1px solid {Colors.BORDER};
            }}
        """)
        footer_layout = QVBoxLayout(footer_frame)
        footer_layout.setContentsMargins(16, 12, 16, 16)

        footer_text = QLabel("Whisper · VieNeu-TTS\nGemini AI")
        footer_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        footer_text.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_XS}px; "
            f"background: transparent; border: none; line-height: 1.5;"
        )
        footer_layout.addWidget(footer_text)

        sidebar_layout.addWidget(footer_frame)

        main_layout.addWidget(sidebar)

        # ===== PAGE STACK =====
        self.page_stack = QStackedWidget()
        self.page_stack.setStyleSheet(f"background-color: {Colors.BG_PRIMARY};")

        self.dub_page = DubPage()
        self.subtitle_page = SubtitlePage()
        self.settings_page = SettingsPage()
        self.history_page = HistoryPage()

        self.page_stack.addWidget(self.dub_page)
        self.page_stack.addWidget(self.subtitle_page)
        self.page_stack.addWidget(self.settings_page)
        self.page_stack.addWidget(self.history_page)

        # Page container with consistent padding
        page_wrapper = QWidget()
        page_layout = QVBoxLayout(page_wrapper)
        page_layout.setContentsMargins(32, 28, 32, 28)
        page_layout.addWidget(self.page_stack)

        main_layout.addWidget(page_wrapper, stretch=1)

    def _navigate_to(self, page_index: int):
        """Switch to a specific page and update sidebar highlight."""
        self._current_page = page_index
        self.page_stack.setCurrentIndex(page_index)

        # Update sidebar button states
        for i, btn in enumerate(self.nav_buttons):
            btn.set_active(i == page_index)

        # Refresh history when navigating to it
        if page_index == self.PAGE_HISTORY:
            self.history_page.refresh()
