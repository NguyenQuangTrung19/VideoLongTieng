"""
Visual module - Cấu hình visual cho video đầu ra (vị trí phụ đề, logo/watermark).

Cấu hình này được tạo từ GUI (kéo thả trên khung hình preview) hoặc từ CLI,
sau đó được VideoMixer dùng để:
  - Đặt phụ đề đúng vị trí khi burn (ASS alignment + margin)
  - Overlay logo/watermark lên video bằng FFmpeg

Tọa độ dùng tỷ lệ chuẩn hóa 0..1 (so với chiều rộng/cao video) để một cấu hình
áp dụng được cho mọi độ phân giải — quan trọng khi chạy batch nhiều video.
"""

from dataclasses import dataclass, field
from typing import Optional, Dict, Any


# ASS numpad alignment, hàng dưới cùng (text neo theo cạnh đáy của khối chữ,
# margin_v đẩy khối chữ lên — nên đặt được phụ đề ở bất kỳ độ cao nào)
_ASS_ALIGN = {"left": 1, "center": 2, "right": 3}


# Preset kiểu phụ đề. Màu ASS định dạng &HAABBGGRR (AA: 00=đục, FF=trong suốt).
#
#   modern  — Trắng + viền đen mảnh + bóng mờ (chuẩn phim/streaming, hợp mọi nền)
#   box     — Chữ trắng trên hộp đen bán trong suốt (dễ đọc trên cảnh sáng/rối)
#   classic — Chữ đen trên hộp vàng đục (kiểu cũ; hộp đục che được phụ đề gốc
#             đã burn sẵn trong video)
#
# Độ dày viền/bóng tính theo cỡ chữ để giữ tỷ lệ ở mọi độ phân giải.
SUBTITLE_STYLE_PRESETS = {
    "modern": {
        "name": "Hiện đại (trắng viền đen)",
        "font_name": "Segoe UI",
        "primary_color": "&H00FFFFFF",   # white text
        "outline_color": "&H00000000",   # black outline
        "back_color": "&H96000000",      # soft translucent shadow
        "border_style": 1,               # outline + shadow
        "outline_ratio": 1 / 16,         # outline ≈ font_size/16
        "shadow_ratio": 1 / 28,          # shadow ≈ font_size/28
        "blur_edges": 1,
    },
    "box": {
        "name": "Hộp tối mờ",
        "font_name": "Segoe UI",
        "primary_color": "&H00FFFFFF",   # white text
        "outline_color": "&H6E000000",   # box padding, same tone as box
        "back_color": "&H6E000000",      # ~57% opaque black box
        "border_style": 4,               # opaque box
        "outline_ratio": 1 / 9,          # thicker outline = box padding
        "shadow_ratio": 0.0,
        "blur_edges": 2,
    },
    "classic": {
        "name": "Hộp vàng cổ điển",
        "font_name": "Arial",
        "primary_color": "&H00000000",   # black text
        "outline_color": "&H00000000",
        "back_color": "&H00CDF3FF",      # opaque pale yellow (covers old subs)
        "border_style": 4,
        "outline_ratio": 1 / 48,
        "shadow_ratio": 0.0,
        "blur_edges": 2,
    },
}


@dataclass
class SubtitleVisual:
    """
    Vị trí và kích thước phụ đề khi burn vào video.

    Attributes:
        h_align: Canh ngang - 'left', 'center', 'right'
        y_frac: Vị trí cạnh ĐÁY của khối phụ đề, 0.0 = mép trên, 1.0 = mép dưới
        font_scale: Hệ số phóng cỡ chữ so với mặc định (~6.5% chiều cao video)
        style: Kiểu phụ đề — 'modern', 'box', 'classic' (xem SUBTITLE_STYLE_PRESETS)
    """

    h_align: str = "center"
    y_frac: float = 0.98
    font_scale: float = 1.0
    style: str = "modern"

    def ass_alignment(self) -> int:
        """Convert h_align to ASS numpad alignment (bottom row)."""
        return _ASS_ALIGN.get(self.h_align, 2)

    def margin_v(self, video_height: int) -> int:
        """Compute ASS MarginV (px from bottom edge) for the given video height."""
        return max(10, int(round(video_height * (1.0 - self.y_frac))))

    def font_size(self, video_height: int) -> int:
        """Compute font size in px for the given video height."""
        return max(24, int(round(video_height * 0.065 * self.font_scale)))

    def ass_style_params(self, video_height: int) -> Dict[str, Any]:
        """
        Build the to_ass() styling kwargs for the chosen preset, with
        outline/shadow thickness scaled to the font size.
        """
        preset = SUBTITLE_STYLE_PRESETS.get(self.style, SUBTITLE_STYLE_PRESETS["modern"])
        font_size = self.font_size(video_height)
        return {
            "font_name": preset["font_name"],
            "primary_color": preset["primary_color"],
            "outline_color": preset["outline_color"],
            "back_color": preset["back_color"],
            "border_style": preset["border_style"],
            "outline_width": max(1, int(round(font_size * preset["outline_ratio"]))),
            "shadow_depth": int(round(font_size * preset["shadow_ratio"])),
            "blur_edges": preset["blur_edges"],
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "h_align": self.h_align,
            "y_frac": self.y_frac,
            "font_scale": self.font_scale,
            "style": self.style,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SubtitleVisual":
        return cls(
            h_align=data.get("h_align", "center"),
            y_frac=float(data.get("y_frac", 0.98)),
            font_scale=float(data.get("font_scale", 1.0)),
            style=data.get("style", "modern"),
        )


@dataclass
class LogoVisual:
    """
    Logo/watermark overlay lên toàn bộ video.

    Attributes:
        path: Đường dẫn file ảnh logo (PNG có alpha được khuyến nghị)
        x_frac: Vị trí mép TRÁI của logo, tỷ lệ theo chiều rộng video (0..1)
        y_frac: Vị trí mép TRÊN của logo, tỷ lệ theo chiều cao video (0..1)
        width_frac: Chiều rộng logo, tỷ lệ theo chiều rộng video (0..1)
        opacity: Độ đậm 0..1 (1 = rõ hoàn toàn)
    """

    path: str = ""
    x_frac: float = 0.02
    y_frac: float = 0.02
    width_frac: float = 0.12
    opacity: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "x_frac": self.x_frac,
            "y_frac": self.y_frac,
            "width_frac": self.width_frac,
            "opacity": self.opacity,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Optional["LogoVisual"]:
        if not data or not data.get("path"):
            return None
        return cls(
            path=data["path"],
            x_frac=float(data.get("x_frac", 0.02)),
            y_frac=float(data.get("y_frac", 0.02)),
            width_frac=float(data.get("width_frac", 0.12)),
            opacity=float(data.get("opacity", 1.0)),
        )


@dataclass
class BlurRegion:
    """
    Vùng chữ nhật cần LÀM MỜ trên video — dùng để che phụ đề gốc đã burn sẵn.

    Tọa độ/kích thước theo tỷ lệ 0..1 so với khung hình để áp dụng được cho mọi
    độ phân giải. VideoMixer sẽ crop đúng vùng này, boxblur rồi overlay lại lên
    chỗ cũ nên chỉ vùng đó bị mờ, phần còn lại giữ nguyên nét.

    Attributes:
        x_frac, y_frac: Mép trái/trên của vùng (tỷ lệ theo rộng/cao video)
        w_frac, h_frac: Chiều rộng/cao của vùng (tỷ lệ theo rộng/cao video)
        strength: Hệ số độ mờ (0.5 = nhẹ, 1.0 = vừa, 2.0 = rất mờ)
    """

    x_frac: float = 0.1
    y_frac: float = 0.82
    w_frac: float = 0.8
    h_frac: float = 0.15
    strength: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "x_frac": self.x_frac,
            "y_frac": self.y_frac,
            "w_frac": self.w_frac,
            "h_frac": self.h_frac,
            "strength": self.strength,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Optional["BlurRegion"]:
        if not data:
            return None
        return cls(
            x_frac=float(data.get("x_frac", 0.1)),
            y_frac=float(data.get("y_frac", 0.82)),
            w_frac=float(data.get("w_frac", 0.8)),
            h_frac=float(data.get("h_frac", 0.15)),
            strength=float(data.get("strength", 1.0)),
        )


@dataclass
class VisualConfig:
    """Gói cấu hình visual đầy đủ cho một lần render."""

    subtitle: SubtitleVisual = field(default_factory=SubtitleVisual)
    logo: Optional[LogoVisual] = None
    blur_regions: list = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "subtitle": self.subtitle.to_dict(),
            "logo": self.logo.to_dict() if self.logo else None,
            "blur_regions": [r.to_dict() for r in self.blur_regions],
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> Optional["VisualConfig"]:
        """Build from a plain dict (e.g. GUI worker config). None-safe."""
        if not data:
            return None
        regions = []
        for rd in (data.get("blur_regions") or []):
            r = BlurRegion.from_dict(rd)
            if r is not None:
                regions.append(r)
        return cls(
            subtitle=SubtitleVisual.from_dict(data.get("subtitle") or {}),
            logo=LogoVisual.from_dict(data.get("logo") or {}),
            blur_regions=regions,
        )

    @staticmethod
    def normalize(visual) -> Optional["VisualConfig"]:
        """Accept a VisualConfig, a plain dict, or None — return VisualConfig or None."""
        if visual is None or isinstance(visual, VisualConfig):
            return visual
        if isinstance(visual, dict):
            return VisualConfig.from_dict(visual)
        raise TypeError(f"visual phải là VisualConfig, dict hoặc None, nhận {type(visual)}")
