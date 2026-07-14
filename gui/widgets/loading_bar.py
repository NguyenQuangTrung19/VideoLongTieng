"""
Loading Bar Widget — a polished, animated overall-progress bar.

Shows a single smooth green gradient bar with a status line and a live
percentage. Values glide between updates via a short animation so the bar
feels alive instead of jumping. Used on the Dub page above the log console
to give an at-a-glance sense of how far the pipeline has gotten.
"""

from PyQt6.QtWidgets import QFrame, QVBoxLayout, QHBoxLayout, QLabel, QProgressBar
from PyQt6.QtCore import Qt, QPropertyAnimation, QEasingCurve

from gui.styles.theme import Colors, Fonts, Sizes


class LoadingBar(QFrame):
    """
    Animated overall-progress bar with status text and percentage.

    Public API:
        start(status)              — reset to 0 and show a starting status
        set_progress(pct, status)  — glide to pct (0-100), optional status text
        finish(success, status)    — jump to 100 (or mark error) with a message
        reset()                    — back to idle
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._anim = None
        self._setup_ui()
        self.reset()

    def _setup_ui(self):
        self.setStyleSheet(f"""
            LoadingBar {{
                background-color: {Colors.BG_CARD};
                border: 1px solid {Colors.BORDER};
                border-radius: {Sizes.BORDER_RADIUS_SM}px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(8)

        # Top row: status text (left) + percentage (right)
        row = QHBoxLayout()
        row.setSpacing(8)

        self.status_label = QLabel("Sẵn sàng")
        self.status_label.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"font-weight: 600; background: transparent; border: none;"
        )

        self.pct_label = QLabel("0%")
        self.pct_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.pct_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-size: {Fonts.SIZE_MD}px; "
            f"font-weight: 700; background: transparent; border: none;"
        )

        row.addWidget(self.status_label, stretch=1)
        row.addWidget(self.pct_label)
        layout.addLayout(row)

        # The bar itself — taller than the global slim QProgressBar for presence
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(12)
        self._apply_bar_style(Colors.ACCENT_GRADIENT)
        layout.addWidget(self.bar)

    def _apply_bar_style(self, chunk_bg: str):
        self.bar.setStyleSheet(f"""
            QProgressBar {{
                background-color: rgba(74, 62, 40, 0.10);
                border: none;
                border-radius: 6px;
                height: 12px;
            }}
            QProgressBar::chunk {{
                background: {chunk_bg};
                border-radius: 6px;
            }}
        """)

    # ---- Public API ----

    def _animate_to(self, value: int):
        """Glide the bar to `value` smoothly."""
        value = max(0, min(100, int(value)))
        if self._anim is not None:
            self._anim.stop()
        anim = QPropertyAnimation(self.bar, b"value", self)
        anim.setStartValue(self.bar.value())
        anim.setEndValue(value)
        anim.setDuration(450)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start()
        self._anim = anim
        self.pct_label.setText(f"{value}%")

    def start(self, status: str = "Đang khởi động..."):
        self.reset()
        self.status_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-size: {Fonts.SIZE_SM}px; "
            f"font-weight: 600; background: transparent; border: none;"
        )
        self.status_label.setText(status)

    def set_progress(self, pct: int, status: str = None):
        if status:
            self.status_label.setText(status)
        self._animate_to(pct)

    def finish(self, success: bool = True, status: str = None):
        color = Colors.SUCCESS if success else Colors.ERROR
        self._apply_bar_style(
            Colors.ACCENT_GRADIENT if success
            else f"qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {Colors.ERROR}, stop:1 #E0704F)"
        )
        self._animate_to(100 if success else self.bar.value())
        self.status_label.setStyleSheet(
            f"color: {color}; font-size: {Fonts.SIZE_SM}px; "
            f"font-weight: 700; background: transparent; border: none;"
        )
        self.status_label.setText(status or ("Hoàn tất ✓" if success else "Có lỗi xảy ra"))
        self.pct_label.setStyleSheet(
            f"color: {color}; font-size: {Fonts.SIZE_MD}px; "
            f"font-weight: 700; background: transparent; border: none;"
        )

    def reset(self):
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        self._apply_bar_style(Colors.ACCENT_GRADIENT)
        self.bar.setValue(0)
        self.pct_label.setText("0%")
        self.pct_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-size: {Fonts.SIZE_MD}px; "
            f"font-weight: 700; background: transparent; border: none;"
        )
        self.status_label.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"font-weight: 600; background: transparent; border: none;"
        )
        self.status_label.setText("Sẵn sàng")
