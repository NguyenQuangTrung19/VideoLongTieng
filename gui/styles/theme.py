"""
Warm Cream & Green Theme for VideoLongTieng Desktop App.
Design direction: Soft, organic, calm — a bright studio feel.
Palette: Layered cream backgrounds with a fresh forest-green accent.
Signature: Paper-white cards floating on cream, luminous green highlights.
"""


# ============================================================
# Color Palette — Cream canvas, forest-green accent
# ============================================================

class Colors:
    """Application color constants — warm cream & green light palette."""

    # Backgrounds — layered cream, lightest surfaces lift forward
    BG_DARKEST = "#EEE6D4"       # Window chrome / deepest cream
    BG_PRIMARY = "#F7F1E3"       # Main canvas (warm cream)
    BG_SECONDARY = "#F1E9D6"     # Elevated surfaces
    BG_CARD = "#FFFDF7"          # Card face (paper white, floats on cream)
    BG_CARD_HOVER = "#FBF6EA"    # Card hover lift
    BG_INPUT = "#FFFDF9"         # Inset inputs (clean paper)
    BG_FROSTED = "rgba(255, 253, 247, 0.85)"   # Glassmorphism panels

    # Accent — fresh forest green → teal, natural and lively
    ACCENT_PRIMARY = "#2E9E6B"
    ACCENT_SECONDARY = "#3CB27E"
    ACCENT_LIGHT = "rgba(46, 158, 107, 0.14)"   # Tinted backgrounds
    ACCENT_GLOW = "rgba(46, 158, 107, 0.34)"     # Focus rings
    ACCENT_GRADIENT = (
        "qlineargradient(x1:0, y1:0, x2:1, y2:1, "
        "stop:0 #34A873, stop:1 #1F8F76)"
    )
    ACCENT_GRADIENT_HOVER = (
        "qlineargradient(x1:0, y1:0, x2:1, y2:1, "
        "stop:0 #3EB980, stop:1 #279F83)"
    )
    ACCENT_GRADIENT_PRESSED = (
        "qlineargradient(x1:0, y1:0, x2:1, y2:1, "
        "stop:0 #278C5D, stop:1 #197A65)"
    )

    # Text — three-tier hierarchy, warm espresso on cream
    TEXT_PRIMARY = "#2C2A22"      # Headings, primary content
    TEXT_SECONDARY = "#6E685A"    # Labels, secondary info
    TEXT_MUTED = "#A79E8B"        # Hints, placeholders, disabled

    # Semantic colors — tuned to sit on cream
    SUCCESS = "#2E9E6B"          # Green, matches accent
    ERROR = "#D2603F"            # Warm terracotta, not harsh
    WARNING = "#C9922B"          # Amber
    INFO = "#2E9E6B"             # Same as accent

    # Borders — warm dark, faint structure on light surfaces
    BORDER = "rgba(74, 62, 40, 0.10)"
    BORDER_HOVER = "rgba(74, 62, 40, 0.20)"
    BORDER_FOCUS = "#2E9E6B"
    BORDER_SUBTLE = "rgba(74, 62, 40, 0.05)"

    # Sidebar
    SIDEBAR_BG = "#ECE3CF"
    SIDEBAR_ITEM_HOVER = "rgba(46, 158, 107, 0.10)"
    SIDEBAR_ITEM_ACTIVE = "rgba(46, 158, 107, 0.16)"


# ============================================================
# Font Configuration — SF Pro-like hierarchy
# ============================================================

class Fonts:
    """Font family and size constants — clear type hierarchy."""

    FAMILY = "'Segoe UI Variable', 'Segoe UI', 'Inter', -apple-system, sans-serif"
    MONO = "'Cascadia Code', 'JetBrains Mono', 'Consolas', monospace"
    SIZE_XS = 11
    SIZE_SM = 12
    SIZE_MD = 13
    SIZE_LG = 15
    SIZE_XL = 18
    SIZE_XXL = 22
    SIZE_TITLE = 26


# ============================================================
# Sizing Constants — 8px grid system
# ============================================================

class Sizes:
    """Layout and component size constants — 8px grid."""

    SIDEBAR_WIDTH = 224
    PROGRESS_PANEL_WIDTH = 280
    BORDER_RADIUS = 14
    BORDER_RADIUS_SM = 10
    BORDER_RADIUS_XS = 6
    CARD_PADDING = 20
    SPACING_XS = 4
    SPACING_SM = 8
    SPACING_MD = 12
    SPACING_LG = 20
    SPACING_XL = 28
    WINDOW_MIN_WIDTH = 1100
    WINDOW_MIN_HEIGHT = 700


# ============================================================
# Complete Application Stylesheet
# ============================================================

import os

# Thư mục chứa asset SVG (mũi tên chevron...), dùng đường dẫn tuyệt đối với dấu
# gạch chéo xuôi để Qt QSS đọc được trên Windows.
_ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets").replace("\\", "/")


def get_stylesheet() -> str:
    """Generate the complete QSS stylesheet — iOS Dark Mode aesthetic."""
    return f"""
    /* ============ GLOBAL ============ */
    QMainWindow {{
        background-color: {Colors.BG_PRIMARY};
    }}

    QWidget {{
        color: {Colors.TEXT_PRIMARY};
        font-family: {Fonts.FAMILY};
        font-size: {Fonts.SIZE_MD}px;
    }}

    /* ============ SCROLLBAR — hairline, disappearing ============ */
    QScrollBar:vertical {{
        background: transparent;
        width: 6px;
        margin: 4px 2px;
    }}
    QScrollBar::handle:vertical {{
        background: rgba(120, 108, 86, 0.28);
        border-radius: 3px;
        min-height: 40px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: rgba(120, 108, 86, 0.48);
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 6px;
        margin: 2px 4px;
    }}
    QScrollBar::handle:horizontal {{
        background: rgba(120, 108, 86, 0.28);
        border-radius: 3px;
        min-width: 40px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: rgba(120, 108, 86, 0.48);
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0;
    }}

    /* ============ LABELS ============ */
    QLabel {{
        color: {Colors.TEXT_PRIMARY};
        background: transparent;
        border: none;
    }}

    /* ============ BUTTONS — pill-shaped, subtle ============ */
    QPushButton {{
        background-color: {Colors.BG_CARD};
        color: {Colors.TEXT_PRIMARY};
        border: 1px solid {Colors.BORDER};
        border-radius: {Sizes.BORDER_RADIUS_SM}px;
        padding: 10px 20px;
        font-size: {Fonts.SIZE_MD}px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {Colors.BG_CARD_HOVER};
        border-color: {Colors.ACCENT_PRIMARY};
    }}
    QPushButton:pressed {{
        background-color: rgba(91, 140, 255, 0.14);
        border-color: {Colors.ACCENT_PRIMARY};
    }}
    QPushButton:disabled {{
        background-color: {Colors.BG_INPUT};
        color: {Colors.TEXT_MUTED};
        border-color: transparent;
    }}

    /* ============ INPUTS — sunken, clean ============ */
    QLineEdit {{
        background-color: {Colors.BG_INPUT};
        color: {Colors.TEXT_PRIMARY};
        border: 1px solid {Colors.BORDER};
        border-radius: {Sizes.BORDER_RADIUS_SM}px;
        padding: 10px 14px;
        font-size: {Fonts.SIZE_MD}px;
        selection-background-color: {Colors.ACCENT_PRIMARY};
    }}
    QLineEdit:focus {{
        border-color: {Colors.ACCENT_PRIMARY};
        background-color: {Colors.BG_SECONDARY};
    }}
    QLineEdit:disabled {{
        color: {Colors.TEXT_MUTED};
    }}

    /* ============ COMBOBOX — iOS picker feel ============ */
    QComboBox {{
        background-color: {Colors.BG_SECONDARY};
        color: {Colors.TEXT_PRIMARY};
        border: 1px solid {Colors.BORDER};
        border-radius: {Sizes.BORDER_RADIUS_SM}px;
        padding: 8px 14px;
        font-size: {Fonts.SIZE_MD}px;
        min-height: 22px;
    }}
    QComboBox:hover {{
        border-color: {Colors.BORDER_HOVER};
        background-color: {Colors.BG_CARD};
    }}
    QComboBox:focus {{
        border-color: {Colors.ACCENT_PRIMARY};
    }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: center right;
        border: none;
        background: transparent;
        width: 30px;
    }}
    /* Một mũi tên DUY NHẤT. Không đổi image theo :hover/:focus/:on — việc swap
       ảnh theo state khiến Qt vẽ THÊM một mũi tên thứ hai (bug 2 mũi tên).
       Tín hiệu focus đã có ở viền combo chuyển xanh. */
    QComboBox::down-arrow {{
        image: url({_ASSETS}/chevron.svg);
        width: 14px;
        height: 14px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {Colors.BG_SECONDARY};
        color: {Colors.TEXT_PRIMARY};
        border: 1px solid {Colors.BORDER_HOVER};
        border-radius: {Sizes.BORDER_RADIUS_SM}px;
        padding: 4px;
        selection-background-color: {Colors.ACCENT_LIGHT};
        selection-color: {Colors.ACCENT_SECONDARY};
        outline: none;
    }}

    /* ============ SLIDER — iOS-style track + thumb ============ */
    QSlider::groove:horizontal {{
        background: rgba(74, 62, 40, 0.14);
        height: 4px;
        border-radius: 2px;
    }}
    QSlider::handle:horizontal {{
        background: white;
        width: 20px;
        height: 20px;
        margin: -8px 0;
        border-radius: 10px;
        border: 1px solid rgba(46, 158, 107, 0.5);
    }}
    QSlider::handle:horizontal:hover {{
        background: #F4FBF7;
        border-color: {Colors.ACCENT_PRIMARY};
    }}
    QSlider::sub-page:horizontal {{
        background: {Colors.ACCENT_PRIMARY};
        border-radius: 2px;
    }}

    /* ============ CHECKBOX — iOS toggle feel ============ */
    QCheckBox {{
        color: {Colors.TEXT_PRIMARY};
        spacing: 10px;
        background: transparent;
    }}
    QCheckBox::indicator {{
        width: 22px;
        height: 22px;
        border-radius: 6px;
        border: 1.5px solid rgba(74, 62, 40, 0.28);
        background: {Colors.BG_INPUT};
    }}
    QCheckBox::indicator:checked {{
        background: {Colors.ACCENT_PRIMARY};
        border-color: {Colors.ACCENT_PRIMARY};
    }}
    QCheckBox::indicator:hover {{
        border-color: {Colors.ACCENT_PRIMARY};
    }}

    /* ============ TEXT EDIT — code console ============ */
    QTextEdit, QPlainTextEdit {{
        background-color: {Colors.BG_INPUT};
        color: {Colors.TEXT_PRIMARY};
        border: 1px solid {Colors.BORDER};
        border-radius: {Sizes.BORDER_RADIUS_SM}px;
        padding: 10px;
        font-family: {Fonts.MONO};
        font-size: {Fonts.SIZE_SM}px;
    }}

    /* ============ PROGRESS BAR — slim, glowing ============ */
    QProgressBar {{
        background-color: rgba(74, 62, 40, 0.10);
        border: none;
        border-radius: 3px;
        height: 6px;
        text-align: center;
        font-size: 1px;
    }}
    QProgressBar::chunk {{
        background: {Colors.ACCENT_GRADIENT};
        border-radius: 3px;
    }}

    /* ============ TABLE — clean rows ============ */
    QTableWidget {{
        background-color: {Colors.BG_CARD};
        border: 1px solid {Colors.BORDER};
        border-radius: {Sizes.BORDER_RADIUS}px;
        gridline-color: transparent;
        outline: none;
    }}
    QTableWidget::item {{
        padding: 10px 12px;
        border-bottom: 1px solid {Colors.BORDER};
    }}
    QTableWidget::item:selected {{
        background-color: {Colors.ACCENT_LIGHT};
        color: {Colors.TEXT_PRIMARY};
    }}
    QHeaderView::section {{
        background-color: {Colors.BG_SECONDARY};
        color: {Colors.TEXT_SECONDARY};
        padding: 10px 12px;
        border: none;
        border-bottom: 1px solid {Colors.BORDER};
        font-weight: 600;
        font-size: {Fonts.SIZE_SM}px;
        text-transform: uppercase;
    }}

    /* ============ TOOLTIP — floating chip ============ */
    QToolTip {{
        background-color: {Colors.BG_SECONDARY};
        color: {Colors.TEXT_PRIMARY};
        border: 1px solid {Colors.BORDER_HOVER};
        border-radius: 8px;
        padding: 8px 12px;
        font-size: {Fonts.SIZE_SM}px;
    }}

    /* ============ SPLITTER ============ */
    QSplitter::handle {{
        background: {Colors.BORDER};
    }}

    /* ============ STACKED WIDGET ============ */
    QStackedWidget {{
        background: transparent;
    }}
    """


# ============================================================
# Style Helpers — Reusable component styles
# ============================================================

def primary_button_style() -> str:
    """QSS for primary gradient CTA buttons — bold, luminous."""
    return f"""
        QPushButton {{
            background: {Colors.ACCENT_GRADIENT};
            border: none;
            color: white;
            font-weight: 600;
            padding: 14px 36px;
            font-size: {Fonts.SIZE_LG}px;
            border-radius: {Sizes.BORDER_RADIUS}px;
        }}
        QPushButton:hover {{
            background: {Colors.ACCENT_GRADIENT_HOVER};
        }}
        QPushButton:pressed {{
            background: {Colors.ACCENT_GRADIENT_PRESSED};
        }}
        QPushButton:disabled {{
            background: {Colors.BG_CARD};
            color: {Colors.TEXT_MUTED};
        }}
    """


def danger_button_style() -> str:
    """QSS for danger/destructive buttons."""
    return f"""
        QPushButton {{
            background-color: {Colors.ERROR};
            border: none;
            color: white;
            font-weight: 600;
            border-radius: {Sizes.BORDER_RADIUS_SM}px;
            padding: 10px 20px;
        }}
        QPushButton:hover {{
            background-color: #E0704F;
        }}
        QPushButton:pressed {{
            background-color: #B84E30;
        }}
    """


def success_button_style() -> str:
    """QSS for success/confirm buttons."""
    return f"""
        QPushButton {{
            background-color: {Colors.SUCCESS};
            border: none;
            color: white;
            font-weight: 600;
            border-radius: {Sizes.BORDER_RADIUS_SM}px;
            padding: 10px 20px;
        }}
        QPushButton:hover {{
            background-color: #278C5D;
        }}
        QPushButton:pressed {{
            background-color: #1F7A50;
        }}
    """


def card_style(hover: bool = False) -> str:
    """QSS for frosted-glass card containers."""
    hover_rule = f"""
        QFrame:hover {{
            border-color: {Colors.BORDER_HOVER};
            background-color: {Colors.BG_CARD_HOVER};
        }}
    """ if hover else ""

    return f"""
        QFrame {{
            background-color: {Colors.BG_CARD};
            border: 1px solid {Colors.BORDER};
            border-radius: {Sizes.BORDER_RADIUS}px;
        }}
        {hover_rule}
    """


def sidebar_button_style(active: bool = False) -> str:
    """QSS for sidebar navigation buttons — iOS tab-bar feel."""
    bg = Colors.SIDEBAR_ITEM_ACTIVE if active else "transparent"
    border_left = (
        f"3px solid {Colors.ACCENT_PRIMARY}" if active
        else "3px solid transparent"
    )
    font_weight = "600" if active else "normal"
    text_color = Colors.TEXT_PRIMARY if active else Colors.TEXT_SECONDARY

    return f"""
        QPushButton {{
            background-color: {bg};
            color: {text_color};
            border: none;
            border-left: {border_left};
            border-radius: 0px;
            padding: 14px 20px;
            text-align: left;
            font-size: {Fonts.SIZE_MD}px;
            font-weight: {font_weight};
        }}
        QPushButton:hover {{
            background-color: {Colors.SIDEBAR_ITEM_HOVER};
            color: {Colors.TEXT_PRIMARY};
        }}
    """


def ghost_button_style() -> str:
    """QSS for ghost/outline buttons — subtle actions."""
    return f"""
        QPushButton {{
            background: transparent;
            color: {Colors.TEXT_SECONDARY};
            border: 1px solid {Colors.BORDER};
            border-radius: {Sizes.BORDER_RADIUS_XS}px;
            padding: 6px 14px;
            font-size: {Fonts.SIZE_SM}px;
        }}
        QPushButton:hover {{
            color: {Colors.TEXT_PRIMARY};
            border-color: {Colors.BORDER_HOVER};
            background: {Colors.ACCENT_LIGHT};
        }}
    """
