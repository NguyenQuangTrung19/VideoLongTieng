"""
Config Card Widget - Styled container card for configuration sections.
iOS-inspired: frosted glass card with clear hierarchy.
"""

from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel,
    QComboBox, QSlider, QCheckBox, QFormLayout, QWidget
)
from PyQt6.QtCore import Qt

from gui.styles.theme import Colors, Fonts, Sizes


class ConfigCard(QFrame):
    """
    A styled card container for grouping configuration controls.

    Usage:
        card = ConfigCard("Cấu hình", "Thiết lập pipeline")
        card.add_row("Model:", combo_box)
        card.add_row("Ngôn ngữ:", lang_combo)
    """

    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        self._setup_ui(title, subtitle)

    def _setup_ui(self, title: str, subtitle: str):
        """Build the card layout."""
        self.setStyleSheet(f"""
            ConfigCard {{
                background-color: {Colors.BG_CARD};
                border: 1px solid {Colors.BORDER};
                border-radius: {Sizes.BORDER_RADIUS}px;
            }}
        """)

        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(20, 18, 20, 18)
        self._main_layout.setSpacing(14)

        # Header — title + subtitle stacked
        header_layout = QVBoxLayout()
        header_layout.setSpacing(3)

        title_label = QLabel(title)
        title_label.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: {Fonts.SIZE_LG}px; "
            f"font-weight: 600; background: transparent; border: none;"
        )
        header_layout.addWidget(title_label)

        if subtitle:
            sub_label = QLabel(subtitle)
            sub_label.setStyleSheet(
                f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_XS}px; "
                f"background: transparent; border: none;"
            )
            header_layout.addWidget(sub_label)

        self._main_layout.addLayout(header_layout)

        # Divider — ultra-thin separator
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(
            f"background-color: {Colors.BORDER}; border: none;"
        )
        self._main_layout.addWidget(divider)

        # Content area (form layout for label-widget pairs)
        self._form_layout = QFormLayout()
        self._form_layout.setSpacing(12)
        self._form_layout.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._form_layout.setFormAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._main_layout.addLayout(self._form_layout)

    def add_row(self, label_text: str, widget: QWidget) -> QLabel:
        """
        Add a labeled row to the card.

        Args:
            label_text: Label displayed on the left
            widget: The control widget on the right

        Returns:
            The row's label — giữ lại để ẩn/hiện cả hàng (label + widget) khi
            một tùy chọn chỉ áp dụng cho một số engine.
        """
        label = QLabel(label_text)
        label.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"background: transparent; border: none;"
        )
        label.setMinimumWidth(100)
        self._form_layout.addRow(label, widget)
        return label

    def add_widget(self, widget: QWidget):
        """Add a full-width widget to the card content."""
        self._main_layout.addWidget(widget)

    def add_layout(self, layout):
        """Add a layout to the card content."""
        self._main_layout.addLayout(layout)


def create_combo(items: list, current: int = 0) -> QComboBox:
    """
    Helper: Create a styled QComboBox.

    Args:
        items: List of display strings
        current: Default selected index

    Returns:
        Configured QComboBox
    """
    combo = QComboBox()
    combo.addItems(items)
    if 0 <= current < len(items):
        combo.setCurrentIndex(current)
    combo.setMinimumWidth(180)
    return combo


def create_slider(min_val: int, max_val: int, default: int, tick_interval: int = 1) -> QSlider:
    """
    Helper: Create a styled horizontal QSlider.

    Args:
        min_val: Minimum value
        max_val: Maximum value
        default: Default value
        tick_interval: Step size

    Returns:
        Configured QSlider
    """
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(min_val, max_val)
    slider.setValue(default)
    slider.setSingleStep(tick_interval)
    slider.setMinimumWidth(180)
    return slider
