"""
Progress Tracker Widget - Displays 4-step pipeline progress.
iOS-inspired: clean step cards, smooth status transitions.
"""

from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QProgressBar
)
from PyQt6.QtCore import Qt, QTimer

from gui.styles.theme import Colors, Fonts, Sizes


class StepWidget(QFrame):
    """
    Single pipeline step display widget.
    Shows icon, name, description, and progress bar.

    States:
        - waiting: Muted, not started
        - running: Animated accent highlight
        - done: Green confirmed
        - error: Red alert
    """

    def __init__(self, icon: str, name: str, description: str, parent=None):
        super().__init__(parent)
        self._status = "waiting"
        self._icon_text = icon
        self._name = name
        self._blink_state = True
        self._blink_timer = QTimer(self)
        self._blink_timer.timeout.connect(self._on_blink)

        self._setup_ui(icon, name, description)
        self.set_status("waiting")

    def _setup_ui(self, icon: str, name: str, description: str):
        """Build the step widget layout."""
        self.setStyleSheet(f"""
            StepWidget {{
                background-color: {Colors.BG_CARD};
                border: 1px solid {Colors.BORDER};
                border-radius: {Sizes.BORDER_RADIUS_SM}px;
            }}
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)

        # Status icon (left)
        self.status_icon = QLabel(icon)
        self.status_icon.setFixedWidth(32)
        self.status_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_icon.setStyleSheet(
            "font-size: 18px; background: transparent; border: none;"
        )

        # Info section (center)
        info_layout = QVBoxLayout()
        info_layout.setSpacing(2)

        self.name_label = QLabel(name)
        self.name_label.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"font-weight: 500; background: transparent; border: none;"
        )

        self.desc_label = QLabel(description)
        self.desc_label.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_XS}px; "
            f"background: transparent; border: none;"
        )

        # Progress bar (hidden by default)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(4)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()

        info_layout.addWidget(self.name_label)
        info_layout.addWidget(self.desc_label)
        info_layout.addWidget(self.progress_bar)

        layout.addWidget(self.status_icon)
        layout.addLayout(info_layout, stretch=1)

    def set_status(self, status: str):
        """
        Update the step status.

        Args:
            status: One of 'waiting', 'running', 'done', 'error'
        """
        self._status = status
        self._blink_timer.stop()

        if status == "waiting":
            self.status_icon.setText(self._icon_text)
            self.name_label.setStyleSheet(
                f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
                f"font-weight: 500; background: transparent; border: none;"
            )
            self.setStyleSheet(f"""
                StepWidget {{
                    background-color: {Colors.BG_CARD};
                    border: 1px solid {Colors.BORDER};
                    border-radius: {Sizes.BORDER_RADIUS_SM}px;
                }}
            """)
            self.progress_bar.hide()
            self.progress_bar.setValue(0)

        elif status == "running":
            self.status_icon.setText("⚡")
            self.name_label.setStyleSheet(
                f"color: {Colors.ACCENT_PRIMARY}; font-size: {Fonts.SIZE_SM}px; "
                f"font-weight: 600; background: transparent; border: none;"
            )
            self.setStyleSheet(f"""
                StepWidget {{
                    background-color: {Colors.ACCENT_LIGHT};
                    border: 1px solid {Colors.ACCENT_GLOW};
                    border-radius: {Sizes.BORDER_RADIUS_SM}px;
                }}
            """)
            self.progress_bar.show()
            self.progress_bar.setValue(0)
            self._blink_timer.start(700)

        elif status == "done":
            self.status_icon.setText("✓")
            self.status_icon.setStyleSheet(
                f"font-size: 18px; color: {Colors.SUCCESS}; font-weight: bold; "
                f"background: transparent; border: none;"
            )
            self.name_label.setStyleSheet(
                f"color: {Colors.SUCCESS}; font-size: {Fonts.SIZE_SM}px; "
                f"font-weight: 600; background: transparent; border: none;"
            )
            self.setStyleSheet(f"""
                StepWidget {{
                    background-color: rgba(45, 164, 78, 0.06);
                    border: 1px solid rgba(45, 164, 78, 0.2);
                    border-radius: {Sizes.BORDER_RADIUS_SM}px;
                }}
            """)
            self.progress_bar.setValue(100)
            self.progress_bar.hide()

        elif status == "error":
            self.status_icon.setText("✕")
            self.status_icon.setStyleSheet(
                f"font-size: 18px; color: {Colors.ERROR}; font-weight: bold; "
                f"background: transparent; border: none;"
            )
            self.name_label.setStyleSheet(
                f"color: {Colors.ERROR}; font-size: {Fonts.SIZE_SM}px; "
                f"font-weight: 600; background: transparent; border: none;"
            )
            self.setStyleSheet(f"""
                StepWidget {{
                    background-color: rgba(218, 54, 51, 0.06);
                    border: 1px solid rgba(218, 54, 51, 0.2);
                    border-radius: {Sizes.BORDER_RADIUS_SM}px;
                }}
            """)
            self.progress_bar.hide()

    def set_progress(self, value: int):
        """Set the progress bar value (0-100)."""
        self.progress_bar.setValue(min(100, max(0, value)))

    def _on_blink(self):
        """Blink the icon between ⚡ and a spinner indicator."""
        self._blink_state = not self._blink_state
        self.status_icon.setText("⚡" if self._blink_state else "◌")


class ProgressTracker(QFrame):
    """
    4-step pipeline progress tracker widget.
    Displays vertical list of pipeline steps with status indicators.

    Steps:
        0: Nhận dạng giọng nói (Whisper STT)
        1: Dịch thuật (Translation)
        2: Tạo giọng đọc (VieNeu-TTS)
        3: Ghép video (FFmpeg mixing)
    """

    STEPS = [
        ("📝", "Nhận dạng giọng nói", "Whisper STT"),
        ("🌐", "Dịch thuật", "Dịch sang tiếng Việt"),
        ("🔊", "Tạo giọng đọc", "VieNeu-TTS"),
        ("🎞️", "Ghép video", "FFmpeg mixing"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.step_widgets = []
        self._setup_ui()

    def _setup_ui(self):
        """Build the progress tracker layout."""
        self.setStyleSheet(f"""
            ProgressTracker {{
                background-color: {Colors.BG_SECONDARY};
                border: 1px solid {Colors.BORDER};
                border-radius: {Sizes.BORDER_RADIUS}px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 20, 16, 20)
        layout.setSpacing(10)

        # Title — clean, no emoji
        title = QLabel("Pipeline")
        title.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: {Fonts.SIZE_LG}px; "
            f"font-weight: 600; background: transparent; border: none;"
        )
        layout.addWidget(title)

        # Divider
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(
            f"background-color: {Colors.BORDER}; border: none;"
        )
        layout.addWidget(divider)

        layout.addSpacing(4)

        # Step widgets
        for icon, name, desc in self.STEPS:
            step_widget = StepWidget(icon, name, desc)
            self.step_widgets.append(step_widget)
            layout.addWidget(step_widget)

        layout.addStretch()

        # Overall status label
        self.status_label = QLabel("Sẵn sàng")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_SM}px; "
            f"background: transparent; border: none;"
        )
        layout.addWidget(self.status_label)

    # ---- Public API ----

    def set_step_status(self, step_index: int, status: str):
        """
        Update a step's status.

        Args:
            step_index: Step index (0-3)
            status: 'waiting', 'running', 'done', 'error'
        """
        if 0 <= step_index < len(self.step_widgets):
            self.step_widgets[step_index].set_status(status)

    def set_step_progress(self, step_index: int, progress: int):
        """
        Update a step's progress bar.

        Args:
            step_index: Step index (0-3)
            progress: Progress value 0-100
        """
        if 0 <= step_index < len(self.step_widgets):
            self.step_widgets[step_index].set_progress(progress)

    def set_overall_status(self, text: str, color: str = None):
        """Update the overall status text."""
        c = color or Colors.TEXT_MUTED
        self.status_label.setText(text)
        self.status_label.setStyleSheet(
            f"color: {c}; font-size: {Fonts.SIZE_SM}px; "
            f"background: transparent; border: none;"
        )

    def start_pipeline(self):
        """Reset all steps and indicate pipeline started."""
        self.reset()
        self.set_overall_status("Đang xử lý...", Colors.ACCENT_PRIMARY)

    def finish_pipeline(self, success: bool = True):
        """Mark pipeline as finished."""
        if success:
            self.set_overall_status("Hoàn tất", Colors.SUCCESS)
        else:
            self.set_overall_status("Có lỗi xảy ra", Colors.ERROR)

    def reset(self):
        """Reset all steps to waiting state."""
        for widget in self.step_widgets:
            widget.set_status("waiting")
        self.set_overall_status("Sẵn sàng")
