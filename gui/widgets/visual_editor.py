"""
Visual Editor Dialog - Chỉnh visual video TRƯỚC khi render.

Hiển thị khung hình đầu tiên của video làm nền, cho phép:
  - Kéo thả ô phụ đề mẫu để chọn vị trí (canh trái/giữa/phải + độ cao)
  - Thêm logo/watermark: kéo thả vị trí, chỉnh kích thước & độ mờ
  - Chỉnh cỡ chữ phụ đề

Kết quả trả về dict cấu hình (khớp video_long_tieng.visual.VisualConfig)
để pipeline burn phụ đề + overlay logo đúng như preview.
"""

import os
import subprocess
import tempfile
from typing import Optional, Dict, Any

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QGraphicsView, QGraphicsScene, QGraphicsRectItem,
    QGraphicsTextItem, QGraphicsPixmapItem, QGraphicsItem,
    QGraphicsDropShadowEffect, QComboBox, QCheckBox,
    QSlider, QFileDialog, QFrame, QSizePolicy, QGridLayout
)
from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import QPixmap, QColor, QBrush, QPen, QFont, QPainter, QTextOption

from gui.styles.theme import Colors, Fonts, Sizes, primary_button_style, ghost_button_style


# Sample subtitle text shown in the preview (2 lines to show realistic box height)
_SAMPLE_TEXT = "Đây là phụ đề xem trước —\nkéo thả để chọn vị trí"

# Side margin used by the ASS exporter (MarginL/MarginR)
_ASS_SIDE_MARGIN = 40

# Preview approximations of video_long_tieng.visual.SUBTITLE_STYLE_PRESETS
# (id, display label). Order matters — combo index maps to this list.
SUBTITLE_STYLE_CHOICES = [
    ("modern", "✨ Hiện đại — trắng, viền đen (khuyến nghị)"),
    ("box", "⬛ Hộp tối mờ — nổi trên cảnh sáng"),
    ("classic", "🟨 Hộp vàng cổ điển — che phụ đề gốc"),
]


def extract_preview_frame(video_path: str, at_second: float = 1.0) -> Optional[str]:
    """
    Extract one frame from the video to a temp JPEG for the preview background.

    Tries ``at_second`` first, falls back to the very first frame.
    Returns the image path, or None if FFmpeg fails.
    """
    out_path = os.path.join(
        tempfile.gettempdir(),
        f"vlt_preview_{os.getpid()}_{abs(hash(video_path)) % 100000}.jpg",
    )
    for ss in (at_second, 0):
        cmd = [
            "ffmpeg", "-y", "-ss", str(ss), "-i", video_path,
            "-frames:v", "1", "-q:v", "2", out_path,
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=60)
            if result.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                return out_path
        except Exception:
            pass
    return None


class _DraggableMixin:
    """Clamp a movable QGraphicsItem inside the scene rect while dragging."""

    def _clamped_pos(self, new_pos: QPointF, item_w: float, item_h: float) -> QPointF:
        scene = self.scene()
        if scene is None:
            return new_pos
        rect = scene.sceneRect()
        x = min(max(new_pos.x(), rect.left()), rect.right() - item_w)
        y = min(max(new_pos.y(), rect.top()), rect.bottom() - item_h)
        return QPointF(x, y)


class SubtitleBoxItem(_DraggableMixin, QGraphicsRectItem):
    """
    Draggable subtitle preview box — approximates the burned ASS style of
    the selected preset (modern / box / classic).

    On drop, the dialog snaps it horizontally to left/center/right (matching
    what ASS alignment can express) and reads its bottom edge as y_frac.
    """

    def __init__(self, video_w: int, video_h: int, on_moved=None):
        super().__init__()
        self._video_w = video_w
        self._video_h = video_h
        self._on_moved = on_moved
        self._font_scale = 1.0
        self._h_align = "center"
        self._style = "modern"

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setZValue(10)

        self.setPen(QPen(QColor(46, 158, 107, 200), max(2, video_h // 360), Qt.PenStyle.DashLine))

        self._text = QGraphicsTextItem(self)
        self._text.setPlainText(_SAMPLE_TEXT)
        option = QTextOption()
        option.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        option.setWrapMode(QTextOption.WrapMode.WordWrap)
        self._text.document().setDefaultTextOption(option)

        self.set_style("modern")
        self.set_font_scale(1.0)

    def style_id(self) -> str:
        return self._style

    def set_style(self, style_id: str):
        """Restyle the preview to approximate the chosen ASS preset."""
        self._style = style_id if style_id in ("modern", "box", "classic") else "modern"

        if self._style == "modern":
            # White text + soft black halo (approximates outline + shadow),
            # no background box
            self.setBrush(QBrush(Qt.GlobalColor.transparent))
            self._text.setDefaultTextColor(QColor("#FFFFFF"))
            halo = QGraphicsDropShadowEffect()
            halo.setColor(QColor(0, 0, 0, 230))
            halo.setOffset(0, 0)
            halo.setBlurRadius(max(6, self.font_px() // 3))
            self._text.setGraphicsEffect(halo)
        elif self._style == "box":
            # White text on translucent dark box
            self.setBrush(QBrush(QColor(0, 0, 0, 150)))
            self._text.setDefaultTextColor(QColor("#FFFFFF"))
            self._text.setGraphicsEffect(None)
        else:
            # Classic: black text on opaque pale yellow box
            self.setBrush(QBrush(QColor(255, 243, 205, 235)))
            self._text.setDefaultTextColor(QColor("#111111"))
            self._text.setGraphicsEffect(None)

    def font_px(self) -> int:
        """Current font size in video pixels (mirrors SubtitleVisual.font_size)."""
        return max(24, int(round(self._video_h * 0.065 * self._font_scale)))

    def set_font_scale(self, scale: float):
        """Update font size and resize the box around the sample text."""
        self._font_scale = scale
        font = QFont("Arial" if self._style == "classic" else "Segoe UI")
        font.setPixelSize(self.font_px())
        font.setBold(True)
        self._text.setFont(font)

        pad = max(8, self.font_px() // 4)
        # Wrap the sample text like ASS wraps at the side margins, so the box
        # never grows wider than the video frame (matters for small videos)
        avail_w = self._video_w - 2 * _ASS_SIDE_MARGIN - 2 * pad
        self._text.setTextWidth(-1)
        natural_w = self._text.document().idealWidth()
        self._text.setTextWidth(min(natural_w, avail_w))
        tb = self._text.boundingRect()

        # Keep the bottom-center anchor stable while the box resizes
        old = self.rect()
        anchor = QPointF(self.pos().x() + old.width() / 2, self.pos().y() + old.height())

        self.setRect(0, 0, tb.width() + pad * 2, tb.height() + pad * 2)
        self._text.setPos(pad, pad)

        if not old.isEmpty():
            new = self.rect()
            self.setPos(anchor.x() - new.width() / 2, anchor.y() - new.height())

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return self._clamped_pos(value, self.rect().width(), self.rect().height())
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self._on_moved:
            self._on_moved()

    # ---- Position <-> config mapping ----

    def h_align(self) -> str:
        """Current alignment (state, set by drag intent or apply_config)."""
        return self._h_align

    def update_align_from_pos(self):
        """
        Derive drag intent by comparing the free space on each side of the
        box — robust even when the box spans most of the frame width.
        """
        left_gap = max(0.0, self.pos().x())
        right_gap = max(0.0, self._video_w - (self.pos().x() + self.rect().width()))
        if left_gap < right_gap * 0.5:
            self._h_align = "left"
        elif right_gap < left_gap * 0.5:
            self._h_align = "right"
        else:
            self._h_align = "center"

    def y_frac(self) -> float:
        """Bottom edge of the box as a fraction of video height."""
        bottom = self.pos().y() + self.rect().height()
        return min(1.0, max(0.05, bottom / self._video_h))

    def _aligned_x(self) -> float:
        """X position that the current alignment will produce in ASS."""
        w = self.rect().width()
        if self._h_align == "left":
            return _ASS_SIDE_MARGIN
        if self._h_align == "right":
            return max(0.0, self._video_w - w - _ASS_SIDE_MARGIN)
        return max(0.0, (self._video_w - w) / 2)

    def snap_horizontal(self):
        """Snap x to the exact position ASS alignment will produce."""
        self.setPos(self._aligned_x(), self.pos().y())

    def apply_config(self, h_align: str, y_frac: float, font_scale: float):
        """Place the box according to a saved config."""
        self._h_align = h_align if h_align in ("left", "center", "right") else "center"
        self.set_font_scale(font_scale)
        h = self.rect().height()
        self.setPos(self._aligned_x(), y_frac * self._video_h - h)


class LogoItem(_DraggableMixin, QGraphicsPixmapItem):
    """Draggable logo pixmap; size via setScale, opacity via setOpacity."""

    def __init__(self, pixmap: QPixmap, on_moved=None):
        super().__init__(pixmap)
        self._on_moved = on_moved
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        # Trên cả ô phụ đề (z=10) để kéo thả logo vào vùng đáy không bị ô phụ đề
        # "nuốt" chuột — nhờ vậy đưa được logo về mọi góc, kể cả hai góc dưới.
        self.setZValue(12)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            w = self.pixmap().width() * self.scale()
            h = self.pixmap().height() * self.scale()
            return self._clamped_pos(value, w, h)
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self._on_moved:
            self._on_moved()


class BlurBoxItem(_DraggableMixin, QGraphicsRectItem):
    """
    Ô "vùng làm mờ" — kéo thả + chỉnh kích thước để trùm lên phụ đề gốc đã burn
    sẵn trong video. Khi render, VideoMixer sẽ boxblur đúng vùng này.
    """

    def __init__(self, video_w: int, video_h: int, on_moved=None):
        super().__init__()
        self._video_w = video_w
        self._video_h = video_h
        self._on_moved = on_moved

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setZValue(8)  # dưới phụ đề (10) & logo (12)

        # Nền đỏ mờ + viền gạch để phân biệt rõ với ô phụ đề
        self.setBrush(QBrush(QColor(220, 60, 60, 70)))
        self.setPen(QPen(QColor(230, 70, 70, 220), max(2, video_h // 360), Qt.PenStyle.DashLine))

        self._label = QGraphicsTextItem("🌫 Vùng làm mờ (che sub gốc)", self)
        self._label.setDefaultTextColor(QColor("#FFFFFF"))
        f = QFont("Segoe UI")
        f.setPixelSize(max(14, video_h // 32))
        f.setBold(True)
        self._label.setFont(f)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return self._clamped_pos(value, self.rect().width(), self.rect().height())
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self._on_moved:
            self._on_moved()

    def set_size_frac(self, w_frac: float, h_frac: float):
        """Đặt kích thước ô theo tỷ lệ, giữ nguyên tâm ô."""
        old = self.rect()
        center = QPointF(self.pos().x() + old.width() / 2, self.pos().y() + old.height() / 2)
        w = max(20.0, min(1.0, w_frac) * self._video_w)
        h = max(16.0, min(1.0, h_frac) * self._video_h)
        self.setRect(0, 0, w, h)
        self._label.setPos(6, 4)
        if not old.isEmpty():
            self.setPos(center.x() - w / 2, center.y() - h / 2)
        # Kẹp lại trong khung sau khi đổi cỡ
        self.setPos(self._clamped_pos(self.pos(), w, h))

    def region_frac(self) -> Dict[str, float]:
        """Trả về vùng theo tỷ lệ 0..1 để lưu vào config."""
        r = self.rect()
        return {
            "x_frac": max(0.0, self.pos().x() / self._video_w),
            "y_frac": max(0.0, self.pos().y() / self._video_h),
            "w_frac": min(1.0, r.width() / self._video_w),
            "h_frac": min(1.0, r.height() / self._video_h),
        }

    def apply_region(self, x_frac: float, y_frac: float, w_frac: float, h_frac: float):
        """Đặt vị trí + kích thước ô từ config đã lưu."""
        self.setRect(0, 0, max(20.0, w_frac * self._video_w), max(16.0, h_frac * self._video_h))
        self._label.setPos(6, 4)
        self.setPos(self._clamped_pos(
            QPointF(x_frac * self._video_w, y_frac * self._video_h),
            self.rect().width(), self.rect().height(),
        ))


class VisualEditorDialog(QDialog):
    """
    Dialog chỉnh visual trước khi render.

    Usage:
        dlg = VisualEditorDialog(video_path, config=self._visual_config, burn_subs=True)
        if dlg.exec():
            self._visual_config = dlg.get_config()
            burn = dlg.burn_subs()
    """

    def __init__(
        self,
        video_path: str,
        config: Optional[Dict[str, Any]] = None,
        burn_subs: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("🎨 Chỉnh Visual — vị trí phụ đề & logo")
        self.setMinimumSize(960, 600)
        self.setStyleSheet(f"QDialog {{ background-color: {Colors.BG_PRIMARY}; }}")

        self._video_path = video_path
        self._logo_item: Optional[LogoItem] = None
        self._logo_path: Optional[str] = None
        self._frame_path: Optional[str] = None

        self._setup_scene()
        self._setup_ui()

        if config:
            self._apply_existing_config(config)
        else:
            self._sub_item.snap_horizontal()
        self.sub_enable_check.setChecked(burn_subs)
        self._on_sub_enabled_toggled(burn_subs)
        self._update_status()

    # ---- Scene / preview ----

    def _setup_scene(self):
        """Load the preview frame and build the scene in video-pixel coords."""
        self._frame_path = extract_preview_frame(self._video_path)
        pixmap = QPixmap(self._frame_path) if self._frame_path else QPixmap()

        if pixmap.isNull():
            # FFmpeg failed — fall back to a dark canvas so the editor still works
            pixmap = QPixmap(1280, 720)
            pixmap.fill(QColor(Colors.BG_SECONDARY))

        self._video_w = pixmap.width()
        self._video_h = pixmap.height()

        self._scene = QGraphicsScene(0, 0, self._video_w, self._video_h)
        bg = self._scene.addPixmap(pixmap)
        bg.setZValue(0)

        self._sub_item = SubtitleBoxItem(
            self._video_w, self._video_h, on_moved=self._on_item_moved
        )
        self._scene.addItem(self._sub_item)
        # Default: bottom center, ~2% from bottom edge
        self._sub_item.apply_config("center", 0.98, 1.0)

        # Ô làm mờ vùng sub gốc — tạo sẵn nhưng ẩn cho tới khi người dùng bật.
        self._blur_item = BlurBoxItem(
            self._video_w, self._video_h, on_moved=self._update_status
        )
        self._scene.addItem(self._blur_item)
        self._blur_item.apply_region(0.1, 0.82, 0.8, 0.15)
        self._blur_item.setVisible(False)

    def _setup_ui(self):
        main = QHBoxLayout(self)
        main.setContentsMargins(16, 16, 16, 16)
        main.setSpacing(16)

        # ===== LEFT: preview =====
        left = QVBoxLayout()
        left.setSpacing(8)

        self._view = QGraphicsView(self._scene)
        self._view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self._view.setBackgroundBrush(QBrush(QColor(Colors.BG_DARKEST)))
        self._view.setStyleSheet(
            f"QGraphicsView {{ border: 1px solid {Colors.BORDER_HOVER}; "
            f"border-radius: {Sizes.BORDER_RADIUS_SM}px; }}"
        )
        self._view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        left.addWidget(self._view, stretch=1)

        hint = QLabel(
            "💡 Kéo thả ô phụ đề và logo trên khung hình. "
            "Phụ đề tự canh trái / giữa / phải theo vị trí thả."
        )
        hint.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_SM}px; background: transparent;"
        )
        hint.setWordWrap(True)
        left.addWidget(hint)

        main.addLayout(left, stretch=1)

        # ===== RIGHT: controls =====
        panel = QFrame()
        panel.setFixedWidth(280)
        panel.setStyleSheet(f"""
            QFrame {{
                background-color: {Colors.BG_CARD};
                border: 1px solid {Colors.BORDER};
                border-radius: {Sizes.BORDER_RADIUS}px;
            }}
        """)
        side = QVBoxLayout(panel)
        side.setContentsMargins(16, 16, 16, 16)
        side.setSpacing(10)

        def section_label(text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setStyleSheet(
                f"color: {Colors.TEXT_PRIMARY}; font-size: {Fonts.SIZE_MD}px; "
                f"font-weight: 700; background: transparent; border: none;"
            )
            return lbl

        def small_label(text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setStyleSheet(
                f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
                f"background: transparent; border: none;"
            )
            return lbl

        # -- Subtitle section --
        side.addWidget(section_label("📝 Phụ đề"))

        self.sub_enable_check = QCheckBox("Hiện phụ đề trong video")
        self.sub_enable_check.setChecked(True)
        self.sub_enable_check.setToolTip(
            "Bật: burn phụ đề trực tiếp vào video.\n"
            "Tắt: video sạch không chữ — phụ đề vẫn được xuất file SRT riêng\n"
            "để bật/tắt trong trình phát video."
        )
        self.sub_enable_check.toggled.connect(self._on_sub_enabled_toggled)
        side.addWidget(self.sub_enable_check)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(
            f"color: {Colors.ACCENT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"font-weight: 600; background: transparent; border: none;"
        )
        self.status_label.setWordWrap(True)
        side.addWidget(self.status_label)

        side.addWidget(small_label("Kiểu phụ đề:"))
        self.style_combo = QComboBox()
        for style_id, label in SUBTITLE_STYLE_CHOICES:
            self.style_combo.addItem(label, style_id)
        self.style_combo.setToolTip(
            "Hiện đại: trắng viền đen, chuẩn phim/streaming — hợp mọi nền.\n"
            "Hộp tối mờ: nổi bật trên cảnh sáng hoặc rối.\n"
            "Hộp vàng cổ điển: nền đục, che được phụ đề gốc burn sẵn trong video."
        )
        self.style_combo.currentIndexChanged.connect(self._on_style_changed)
        side.addWidget(self.style_combo)

        side.addWidget(small_label("Cỡ chữ:"))
        font_row = QHBoxLayout()
        self.font_slider = QSlider(Qt.Orientation.Horizontal)
        self.font_slider.setRange(50, 200)   # 0.5x .. 2.0x
        self.font_slider.setValue(100)
        self.font_slider.valueChanged.connect(self._on_font_scale_changed)
        self.font_label = QLabel("100%")
        self.font_label.setFixedWidth(44)
        self.font_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-weight: 600; background: transparent; border: none;"
        )
        font_row.addWidget(self.font_slider, stretch=1)
        font_row.addWidget(self.font_label)
        side.addLayout(font_row)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet(f"background: {Colors.BORDER_HOVER}; border: none; max-height: 1px;")
        side.addWidget(divider)

        # -- Blur (che sub gốc) section --
        side.addWidget(section_label("🌫 Che phụ đề gốc"))

        self.blur_enable_check = QCheckBox("Làm mờ vùng sub gốc")
        self.blur_enable_check.setChecked(False)
        self.blur_enable_check.setToolTip(
            "Bật khi video đã có phụ đề burn sẵn: kéo ô đỏ trùm lên phụ đề gốc,\n"
            "vùng đó sẽ được làm mờ để phụ đề cũ biến mất. Phụ đề Việt mới vẫn\n"
            "hiển thị sắc nét đè lên trên."
        )
        self.blur_enable_check.toggled.connect(self._on_blur_enabled_toggled)
        side.addWidget(self.blur_enable_check)

        side.addWidget(small_label("Chiều rộng vùng (% video):"))
        self.blur_w_slider = QSlider(Qt.Orientation.Horizontal)
        self.blur_w_slider.setRange(10, 100)
        self.blur_w_slider.setValue(80)
        self.blur_w_slider.setEnabled(False)
        self.blur_w_slider.valueChanged.connect(self._on_blur_size_changed)
        side.addWidget(self.blur_w_slider)

        side.addWidget(small_label("Chiều cao vùng (% video):"))
        self.blur_h_slider = QSlider(Qt.Orientation.Horizontal)
        self.blur_h_slider.setRange(4, 60)
        self.blur_h_slider.setValue(15)
        self.blur_h_slider.setEnabled(False)
        self.blur_h_slider.valueChanged.connect(self._on_blur_size_changed)
        side.addWidget(self.blur_h_slider)

        side.addWidget(small_label("Độ mờ:"))
        self.blur_strength_slider = QSlider(Qt.Orientation.Horizontal)
        self.blur_strength_slider.setRange(50, 200)  # 0.5x .. 2.0x
        self.blur_strength_slider.setValue(100)
        self.blur_strength_slider.setEnabled(False)
        side.addWidget(self.blur_strength_slider)

        divider2 = QFrame()
        divider2.setFrameShape(QFrame.Shape.HLine)
        divider2.setStyleSheet(f"background: {Colors.BORDER_HOVER}; border: none; max-height: 1px;")
        side.addWidget(divider2)

        # -- Logo section --
        side.addWidget(section_label("🖼️ Logo / Watermark"))

        logo_btn_row = QHBoxLayout()
        self.logo_btn = QPushButton("＋ Chọn logo...")
        self.logo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logo_btn.clicked.connect(self._choose_logo)
        logo_btn_row.addWidget(self.logo_btn, stretch=1)

        self.logo_clear_btn = QPushButton("✕")
        self.logo_clear_btn.setFixedWidth(34)
        self.logo_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logo_clear_btn.setToolTip("Xóa logo")
        self.logo_clear_btn.clicked.connect(self._remove_logo)
        self.logo_clear_btn.hide()
        logo_btn_row.addWidget(self.logo_clear_btn)
        side.addLayout(logo_btn_row)

        side.addWidget(small_label("Kích thước (% chiều rộng video):"))
        size_row = QHBoxLayout()
        self.logo_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.logo_size_slider.setRange(2, 40)
        self.logo_size_slider.setValue(12)
        self.logo_size_slider.setEnabled(False)
        self.logo_size_slider.valueChanged.connect(self._on_logo_size_changed)
        self.logo_size_label = QLabel("12%")
        self.logo_size_label.setFixedWidth(44)
        self.logo_size_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-weight: 600; background: transparent; border: none;"
        )
        size_row.addWidget(self.logo_size_slider, stretch=1)
        size_row.addWidget(self.logo_size_label)
        side.addLayout(size_row)

        side.addWidget(small_label("Độ đậm:"))
        op_row = QHBoxLayout()
        self.logo_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.logo_opacity_slider.setRange(10, 100)
        self.logo_opacity_slider.setValue(100)
        self.logo_opacity_slider.setEnabled(False)
        self.logo_opacity_slider.valueChanged.connect(self._on_logo_opacity_changed)
        self.logo_opacity_label = QLabel("100%")
        self.logo_opacity_label.setFixedWidth(44)
        self.logo_opacity_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-weight: 600; background: transparent; border: none;"
        )
        op_row.addWidget(self.logo_opacity_slider, stretch=1)
        op_row.addWidget(self.logo_opacity_label)
        side.addLayout(op_row)

        side.addWidget(small_label("Đưa nhanh về góc:"))
        self._logo_corner_btns = []
        corner_grid = QGridLayout()
        corner_grid.setSpacing(6)
        corners = [
            ("↖ Trên trái", "tl", 0, 0),
            ("↗ Trên phải", "tr", 0, 1),
            ("↙ Dưới trái", "bl", 1, 0),
            ("↘ Dưới phải", "br", 1, 1),
        ]
        for text, corner, row, col in corners:
            btn = QPushButton(text)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setEnabled(False)
            btn.clicked.connect(lambda _checked, c=corner: self._snap_logo_corner(c))
            corner_grid.addWidget(btn, row, col)
            self._logo_corner_btns.append(btn)
        side.addLayout(corner_grid)

        side.addStretch()

        # -- Bottom buttons --
        self.reset_btn = QPushButton("↺ Đặt lại mặc định")
        self.reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_btn.setStyleSheet(ghost_button_style())
        self.reset_btn.clicked.connect(self._reset_defaults)
        side.addWidget(self.reset_btn)

        cancel_btn = QPushButton("Hủy")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        side.addWidget(cancel_btn)

        ok_btn = QPushButton("✔  Áp dụng")
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.setStyleSheet(primary_button_style())
        ok_btn.clicked.connect(self.accept)
        side.addWidget(ok_btn)

        main.addWidget(panel)

    # ---- View scaling ----

    def _fit_view(self):
        self._view.fitInView(self._scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_view()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_view()

    # ---- Slot handlers ----

    def _on_item_moved(self):
        self._sub_item.update_align_from_pos()
        self._sub_item.snap_horizontal()
        self._update_status()

    def _on_font_scale_changed(self, value: int):
        self.font_label.setText(f"{value}%")
        self._sub_item.set_font_scale(value / 100.0)
        self._sub_item.snap_horizontal()

    def _on_style_changed(self, index: int):
        style_id = self.style_combo.itemData(index) or "modern"
        self._sub_item.set_style(style_id)
        # Re-measure: font family and halo size depend on the style
        self._sub_item.set_font_scale(self.font_slider.value() / 100.0)
        self._sub_item.snap_horizontal()

    def _on_sub_enabled_toggled(self, enabled: bool):
        """Show/hide the subtitle preview and its controls."""
        self._sub_item.setVisible(enabled)
        self.style_combo.setEnabled(enabled)
        self.font_slider.setEnabled(enabled)
        self._update_status()

    def _on_blur_enabled_toggled(self, enabled: bool):
        """Hiện/ẩn ô làm mờ và các slider của nó."""
        self._blur_item.setVisible(enabled)
        self.blur_w_slider.setEnabled(enabled)
        self.blur_h_slider.setEnabled(enabled)
        self.blur_strength_slider.setEnabled(enabled)
        if enabled:
            self._on_blur_size_changed()
        self._update_status()

    def _on_blur_size_changed(self, _value: int = 0):
        self._blur_item.set_size_frac(
            self.blur_w_slider.value() / 100.0,
            self.blur_h_slider.value() / 100.0,
        )
        self._update_status()

    def _choose_logo(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn ảnh logo (PNG trong suốt được khuyến nghị)",
            "", "Ảnh (*.png *.jpg *.jpeg *.webp *.bmp);;Tất cả (*.*)"
        )
        if not path:
            return
        pixmap = QPixmap(path)
        if pixmap.isNull():
            return
        self._set_logo(path, pixmap,
                       x_frac=0.02, y_frac=0.02,
                       width_frac=self.logo_size_slider.value() / 100.0,
                       opacity=self.logo_opacity_slider.value() / 100.0)

    def _set_logo(self, path: str, pixmap: QPixmap,
                  x_frac: float, y_frac: float, width_frac: float, opacity: float):
        """Create/replace the logo item at the given normalized placement."""
        if self._logo_item:
            self._scene.removeItem(self._logo_item)

        self._logo_path = path
        self._logo_item = LogoItem(pixmap, on_moved=self._update_status)
        self._scene.addItem(self._logo_item)

        target_w = max(16.0, self._video_w * width_frac)
        self._logo_item.setScale(target_w / pixmap.width())
        self._logo_item.setPos(self._video_w * x_frac, self._video_h * y_frac)
        self._logo_item.setOpacity(opacity)

        self.logo_btn.setText(f"🖼️ {os.path.basename(path)}")
        self.logo_clear_btn.show()
        self.logo_size_slider.setEnabled(True)
        self.logo_opacity_slider.setEnabled(True)
        for btn in self._logo_corner_btns:
            btn.setEnabled(True)
        self._update_status()

    def _remove_logo(self):
        if self._logo_item:
            self._scene.removeItem(self._logo_item)
        self._logo_item = None
        self._logo_path = None
        self.logo_btn.setText("＋ Chọn logo...")
        self.logo_clear_btn.hide()
        self.logo_size_slider.setEnabled(False)
        self.logo_opacity_slider.setEnabled(False)
        for btn in self._logo_corner_btns:
            btn.setEnabled(False)
        self._update_status()

    def _snap_logo_corner(self, corner: str):
        """Đặt logo sát một góc khung hình với lề nhỏ, không cần kéo thả."""
        if not self._logo_item:
            return
        margin_x = self._video_w * 0.02
        margin_y = self._video_h * 0.02
        logo_w = self._logo_item.pixmap().width() * self._logo_item.scale()
        logo_h = self._logo_item.pixmap().height() * self._logo_item.scale()

        left_x = margin_x
        right_x = self._video_w - logo_w - margin_x
        top_y = margin_y
        bottom_y = self._video_h - logo_h - margin_y

        x = left_x if corner in ("tl", "bl") else right_x
        y = top_y if corner in ("tl", "tr") else bottom_y
        self._logo_item.setPos(QPointF(x, y))
        self._update_status()

    def _on_logo_size_changed(self, value: int):
        self.logo_size_label.setText(f"{value}%")
        if self._logo_item:
            target_w = max(16.0, self._video_w * value / 100.0)
            self._logo_item.setScale(target_w / self._logo_item.pixmap().width())

    def _on_logo_opacity_changed(self, value: int):
        self.logo_opacity_label.setText(f"{value}%")
        if self._logo_item:
            self._logo_item.setOpacity(value / 100.0)

    def _reset_defaults(self):
        self.sub_enable_check.setChecked(True)
        self.style_combo.setCurrentIndex(0)  # modern
        self.font_slider.setValue(100)
        self._sub_item.apply_config("center", 0.98, 1.0)
        self.blur_enable_check.setChecked(False)
        self.blur_w_slider.setValue(80)
        self.blur_h_slider.setValue(15)
        self.blur_strength_slider.setValue(100)
        self._blur_item.apply_region(0.1, 0.82, 0.8, 0.15)
        self._remove_logo()

    def burn_subs(self) -> bool:
        """Whether subtitles should be burned into the video."""
        return self.sub_enable_check.isChecked()

    def _update_status(self):
        if not self.sub_enable_check.isChecked():
            text = "Phụ đề: TẮT (video không có chữ,\nvẫn xuất file SRT riêng)"
        else:
            align_vi = {"left": "Trái", "center": "Giữa", "right": "Phải"}
            pct_from_bottom = int(round((1.0 - self._sub_item.y_frac()) * 100))
            text = f"Canh: {align_vi[self._sub_item.h_align()]} • Cách đáy: {pct_from_bottom}%"
        if self.blur_enable_check.isChecked():
            text += "\nLàm mờ sub gốc: bật 🌫"
        if self._logo_item:
            text += "\nLogo: có ✓"
        self.status_label.setText(text)

    # ---- Config in/out ----

    def _apply_existing_config(self, config: Dict[str, Any]):
        """Seed the editor from a previously saved config."""
        sub = config.get("subtitle") or {}
        style_id = sub.get("style", "modern")
        for i in range(self.style_combo.count()):
            if self.style_combo.itemData(i) == style_id:
                self.style_combo.setCurrentIndex(i)
                break
        self._sub_item.set_style(style_id)

        font_scale = float(sub.get("font_scale", 1.0))
        self.font_slider.setValue(int(round(font_scale * 100)))
        self._sub_item.apply_config(
            sub.get("h_align", "center"),
            float(sub.get("y_frac", 0.98)),
            font_scale,
        )

        regions = config.get("blur_regions") or []
        if regions:
            r = regions[0]
            self.blur_w_slider.setValue(int(round(float(r.get("w_frac", 0.8)) * 100)))
            self.blur_h_slider.setValue(int(round(float(r.get("h_frac", 0.15)) * 100)))
            self.blur_strength_slider.setValue(int(round(float(r.get("strength", 1.0)) * 100)))
            self._blur_item.apply_region(
                float(r.get("x_frac", 0.1)), float(r.get("y_frac", 0.82)),
                float(r.get("w_frac", 0.8)), float(r.get("h_frac", 0.15)),
            )
            self.blur_enable_check.setChecked(True)
            self._on_blur_enabled_toggled(True)

        logo = config.get("logo") or {}
        if logo.get("path") and os.path.exists(logo["path"]):
            pixmap = QPixmap(logo["path"])
            if not pixmap.isNull():
                width_frac = float(logo.get("width_frac", 0.12))
                opacity = float(logo.get("opacity", 1.0))
                self.logo_size_slider.setValue(int(round(width_frac * 100)))
                self.logo_opacity_slider.setValue(int(round(opacity * 100)))
                self._set_logo(
                    logo["path"], pixmap,
                    x_frac=float(logo.get("x_frac", 0.02)),
                    y_frac=float(logo.get("y_frac", 0.02)),
                    width_frac=width_frac,
                    opacity=opacity,
                )

    def get_config(self) -> Dict[str, Any]:
        """Return the visual config dict (VisualConfig-compatible)."""
        config: Dict[str, Any] = {
            "subtitle": {
                "h_align": self._sub_item.h_align(),
                "y_frac": round(self._sub_item.y_frac(), 4),
                "font_scale": self.font_slider.value() / 100.0,
                "style": self.style_combo.currentData() or "modern",
            },
            "logo": None,
            "blur_regions": [],
        }
        if self.blur_enable_check.isChecked():
            region = self._blur_item.region_frac()
            region["strength"] = self.blur_strength_slider.value() / 100.0
            config["blur_regions"] = [region]
        if self._logo_item and self._logo_path:
            scale = self._logo_item.scale()
            pm = self._logo_item.pixmap()
            pos = self._logo_item.pos()
            config["logo"] = {
                "path": self._logo_path,
                "x_frac": round(pos.x() / self._video_w, 4),
                "y_frac": round(pos.y() / self._video_h, 4),
                "width_frac": round(pm.width() * scale / self._video_w, 4),
                "opacity": self.logo_opacity_slider.value() / 100.0,
            }
        return config

    def done(self, result: int):
        """Clean up the extracted preview frame on close."""
        if self._frame_path and os.path.exists(self._frame_path):
            try:
                os.remove(self._frame_path)
            except OSError:
                pass
            self._frame_path = None
        super().done(result)
