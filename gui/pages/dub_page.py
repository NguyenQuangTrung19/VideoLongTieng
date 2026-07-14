"""
Dub Page - Main page for the full video dubbing pipeline.
Assembles: DropZone + Config cards + Start button + Progress tracker + Log console.
Supports both single-video and batch-folder processing.
"""

import os
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QComboBox, QSlider, QCheckBox,
    QTextEdit, QFileDialog, QScrollArea, QFrame,
    QSplitter, QMessageBox, QInputDialog
)
from PyQt6.QtCore import Qt, pyqtSignal, QThread, QUrl
from PyQt6.QtGui import QDesktopServices

from gui.styles.theme import Colors, Fonts, Sizes, primary_button_style
from gui.widgets.drop_zone import DropZone
from gui.widgets.progress_tracker import ProgressTracker
from gui.widgets.config_card import ConfigCard, create_combo, create_slider
from gui.widgets.loading_bar import LoadingBar
from gui.widgets.result_card import ResultCard


class DubPage(QWidget):
    """
    Main dubbing page - the primary interface for the app.
    Supports single-video and batch-folder modes.

    Layout:
        ┌──────────────────────┬─────────────────┐
        │   Drop Zone / Batch  │                  │
        ├──────────────────────┤   Progress       │
        │   Config Cards       │   Tracker        │
        ├──────────────────────┤                  │
        │   [Start Button]     │                  │
        ├──────────────────────┤                  │
        │   Log Console        │                  │
        └──────────────────────┴─────────────────┘
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker = None
        self._batch_worker = None
        self._batch_mode = False
        self._batch_folder = None
        self._batch_files = []
        self._setup_ui()
        self._apply_saved_defaults()
        # Ẩn hàng "Model" (chỉ dành cho AusyncLab) ở trạng thái mặc định VieNeu
        self._on_tts_engine_changed()
        self._connect_signals()

    def _setup_ui(self):
        """Build the page layout."""
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(16)

        # ===== LEFT: Main content =====
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(16)

        # Page title
        title = QLabel("Lồng Tiếng Video")
        title.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: {Fonts.SIZE_XXL}px; "
            f"font-weight: 700; background: transparent; letter-spacing: -0.5px;"
        )
        left_layout.addWidget(title)

        # Scrollable content area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 8, 0)
        scroll_layout.setSpacing(16)

        # ---- Mode switcher: Single / Batch ----
        mode_layout = QHBoxLayout()
        mode_layout.setSpacing(8)

        self.single_mode_btn = QPushButton("📄 1 Video")
        self.single_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.single_mode_btn.setFixedHeight(36)
        self.single_mode_btn.clicked.connect(lambda: self._set_mode(False))

        self.batch_mode_btn = QPushButton("📁 Batch (Folder)")
        self.batch_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.batch_mode_btn.setFixedHeight(36)
        self.batch_mode_btn.clicked.connect(lambda: self._set_mode(True))

        mode_layout.addWidget(self.single_mode_btn)
        mode_layout.addWidget(self.batch_mode_btn)
        mode_layout.addStretch()
        scroll_layout.addLayout(mode_layout)

        # ---- Single video: Drop Zone ----
        self.drop_zone = DropZone()
        scroll_layout.addWidget(self.drop_zone)

        # ---- Batch mode: Folder selector (hidden by default) ----
        self.batch_widget = QFrame()
        self.batch_widget.setMinimumHeight(160)
        self.batch_widget.setMaximumHeight(200)
        self.batch_widget.setStyleSheet(f"""
            QFrame {{
                background-color: {Colors.BG_CARD};
                border: 2px dashed rgba(139, 148, 158, 0.2);
                border-radius: {Sizes.BORDER_RADIUS}px;
            }}
        """)

        batch_layout = QVBoxLayout(self.batch_widget)
        batch_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        batch_layout.setSpacing(10)

        batch_icon = QLabel("📁")
        batch_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        batch_icon.setStyleSheet("font-size: 36px; background: transparent; border: none;")
        batch_layout.addWidget(batch_icon)

        self.batch_label = QLabel("Chọn folder chứa video")
        self.batch_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.batch_label.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: 15px; font-weight: 600; "
            f"background: transparent; border: none;"
        )
        batch_layout.addWidget(self.batch_label)

        self.batch_info_label = QLabel("")
        self.batch_info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.batch_info_label.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: 12px; "
            f"background: transparent; border: none;"
        )
        batch_layout.addWidget(self.batch_info_label)

        batch_btn_layout = QHBoxLayout()
        batch_btn_layout.addStretch()

        self.browse_folder_btn = QPushButton("📂 Chọn Folder")
        self.browse_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_folder_btn.setFixedHeight(36)
        self.browse_folder_btn.setStyleSheet(f"""
            QPushButton {{
                background: {Colors.ACCENT_PRIMARY};
                color: white; border: none; font-weight: 600;
                border-radius: {Sizes.BORDER_RADIUS_SM}px;
                padding: 0 20px; font-size: 13px;
            }}
            QPushButton:hover {{ background: {Colors.ACCENT_SECONDARY}; }}
        """)
        self.browse_folder_btn.clicked.connect(self._browse_folder)
        batch_btn_layout.addWidget(self.browse_folder_btn)

        self.clear_folder_btn = QPushButton("✕ Xóa")
        self.clear_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_folder_btn.setFixedHeight(36)
        self.clear_folder_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {Colors.TEXT_SECONDARY};
                border: 1px solid {Colors.BORDER};
                border-radius: {Sizes.BORDER_RADIUS_SM}px;
                padding: 0 14px; font-size: 12px;
            }}
            QPushButton:hover {{ color: {Colors.ERROR}; border-color: {Colors.ERROR}; }}
        """)
        self.clear_folder_btn.clicked.connect(self._clear_folder)
        self.clear_folder_btn.hide()
        batch_btn_layout.addWidget(self.clear_folder_btn)

        batch_btn_layout.addStretch()
        batch_layout.addLayout(batch_btn_layout)

        self.batch_widget.hide()
        scroll_layout.addWidget(self.batch_widget)

        # ---- Completed videos section (hidden until first result) ----
        # Sau khi lồng tiếng xong, vùng tải lên được dọn trống và video thành
        # phẩm xuất hiện ngay bên dưới đây.
        self.results_section = QWidget()
        results_outer = QVBoxLayout(self.results_section)
        results_outer.setContentsMargins(0, 0, 0, 0)
        results_outer.setSpacing(8)

        self.results_title = QLabel("✅ Video đã hoàn thành")
        self.results_title.setStyleSheet(
            f"color: {Colors.SUCCESS}; font-size: {Fonts.SIZE_MD}px; "
            f"font-weight: 700; background: transparent; border: none;"
        )
        results_outer.addWidget(self.results_title)

        self._results_layout = QVBoxLayout()
        self._results_layout.setSpacing(8)
        results_outer.addLayout(self._results_layout)

        self.results_section.hide()
        scroll_layout.addWidget(self.results_section)

        # Config cards in horizontal layout
        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(12)

        # -- Pipeline Config Card --
        self.config_card = ConfigCard("⚙️ Cấu hình Pipeline", "Thiết lập nhận dạng & dịch thuật")

        # Nguồn text bước 1: nghe audio (Whisper) hay đọc phụ đề cứng (OCR)
        self.source_combo = create_combo([
            "🎧 Whisper (nghe audio)",
            "🔎 OCR phụ đề cứng (đọc chữ trên hình)",
        ], current=0)
        self.source_combo.setToolTip(
            "Whisper: nghe tiếng để đoán chữ — dùng khi video KHÔNG có phụ đề sẵn.\n"
            "OCR phụ đề cứng: đọc thẳng chữ đã cháy trên hình — CHÍNH XÁC hơn nhiều\n"
            "cho video có sẵn phụ đề (vd phim Trung có sub cháy). Cần chọn đúng\n"
            "'Ngôn ngữ gốc' để OCR đúng bộ chữ."
        )
        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        self.config_card.add_row("Nguồn text:", self.source_combo)

        # Whisper model
        self.model_combo = create_combo(
            ["tiny", "base", "small", "medium", "large", "large-v2", "large-v3"],
            current=1  # default: base
        )
        self.config_card.add_row("Model Whisper:", self.model_combo)

        # Language
        self.lang_combo = create_combo(
            ["Tự động", "English (en)", "Japanese (ja)", "Korean (ko)",
             "Chinese (zh)", "French (fr)", "German (de)", "Spanish (es)",
             "Russian (ru)", "Vietnamese (vi)"],
            current=0
        )
        self.config_card.add_row("Ngôn ngữ gốc:", self.lang_combo)

        # Translation engine
        self.engine_combo = create_combo([
            "✨ Gemini AI",
            "📋 File bản dịch (dịch bằng AI ngoài)",
        ], current=0)
        self.engine_combo.setToolTip(
            "Gemini: dịch tự động. Hết quota sẽ tự xuất prompt để bạn dịch thủ công.\n"
            "File bản dịch: sau khi nhận dạng giọng nói, app xuất prompt cho bạn "
            "dán vào AI bất kỳ, rồi nạp bản dịch về."
        )
        self.config_card.add_row("Engine dịch:", self.engine_combo)

        # Translation style
        self.style_combo = create_combo(
            ["Review phim", "Thuyết minh", "Tự nhiên / Gen Z", "Sát nghĩa"],
            current=0
        )
        self.config_card.add_row("Phong cách:", self.style_combo)

        cards_layout.addWidget(self.config_card, stretch=1)

        # -- Voice Config Card --
        self.voice_card = ConfigCard("🎙️ Giọng đọc", "Thiết lập engine tạo giọng")

        # TTS backend selector
        self.tts_engine_combo = create_combo([
            "🖥️ VieNeu-TTS (local, miễn phí)",
            "☁️ AusyncLab (API, tính phí theo ký tự)",
        ], current=0)
        self.tts_engine_combo.setToolTip(
            "VieNeu-TTS: chạy trên máy bạn, offline, không tốn tiền.\n"
            "AusyncLab: gọi API đám mây, cần key + mạng, MỖI LẦN CHẠY TỐN CREDIT."
        )
        self.tts_engine_combo.currentIndexChanged.connect(self._on_tts_engine_changed)
        self.voice_card.add_row("Engine giọng:", self.tts_engine_combo)

        # AusyncLab model — chỉ hiện khi chọn engine ausync
        # Giá = credit/ký tự trên gói TRẢ PHÍ; gói free đắt hơn nhiều (1/2/3/10).
        self.ausync_model_combo = create_combo([
            "fast — rẻ nhất (0.25 credit/ký tự)",
            "myna-1-turbo — Pro Fast (0.5)",
            "myna-1 — Legacy (1)",
            "myna-2 — mới nhất, đa ngôn ngữ (1)",
        ], current=0)
        self.ausync_model_label = self.voice_card.add_row("Model:", self.ausync_model_combo)

        # Voice selector — preset voices from VieNeu-TTS
        voice_row = QHBoxLayout()
        self.voice_combo = QComboBox()
        self.voice_combo.setMinimumWidth(180)

        # Preset voices: (display_label, voice_id)
        self._preset_voices = [
            ("Mặc định", None),
            ("Ngọc Lan — nữ, dịu dàng", "Ngọc Lan"),
            ("Gia Bảo — nam, mượt mà", "Gia Bảo"),
            ("Thái Sơn — nam, chắc khỏe", "Thái Sơn"),
            ("Đức Trí — nam, rõ ràng", "Đức Trí"),
            ("Mỹ Duyên — nữ, mượt mà", "Mỹ Duyên"),
            ("Trúc Ly — nữ, trẻ trung", "Trúc Ly"),
            ("Xuân Vĩnh — nam, vui tươi", "Xuân Vĩnh"),
            ("Trọng Hữu — nam, uyên bác", "Trọng Hữu"),
            ("Bình An — nam, điềm đạm", "Bình An"),
            ("Ngọc Linh — nữ, tươi sáng", "Ngọc Linh"),
        ]
        for label, voice_id in self._preset_voices:
            self.voice_combo.addItem(label, voice_id)

        # Append saved cloned voices (fast, no engine load)
        self._add_custom_voices_to_combo()

        voice_row.addWidget(self.voice_combo, stretch=1)

        # Clone button to create a new voice from a reference clip
        self.clone_voice_btn = QPushButton("🎤＋")
        self.clone_voice_btn.setToolTip("Clone giọng mới từ file audio mẫu (3-10s)")
        self.clone_voice_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clone_voice_btn.setFixedSize(48, 36)
        self.clone_voice_btn.clicked.connect(self._clone_voice)
        voice_row.addWidget(self.clone_voice_btn)

        # Refresh button to reload voices from engine
        self.refresh_voices_btn = QPushButton("🔄")
        self.refresh_voices_btn.setToolTip("Tải lại danh sách giọng từ engine")
        self.refresh_voices_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_voices_btn.setFixedSize(36, 36)
        self.refresh_voices_btn.clicked.connect(self._refresh_voices)
        voice_row.addWidget(self.refresh_voices_btn)

        voice_widget = QWidget()
        voice_widget.setLayout(voice_row)
        self.voice_card.add_row("Giọng:", voice_widget)

        # Speed slider
        speed_layout = QHBoxLayout()
        self.speed_slider = create_slider(50, 200, 100)
        self.speed_slider.setToolTip(
            "Tốc độ đọc NỀN, áp cho mọi câu (kể cả khi bật Auto-fit). "
            "Hữu ích cho AusyncLab 'fast' (API không chỉnh được speed): "
            "kéo lên ~1.1x để đọc nhanh hơn một chút. Auto-fit vẫn ép nhanh "
            "thêm ở câu quá dài, không bao giờ chậm hơn mức này."
        )
        self.speed_label = QLabel("1.0x")
        self.speed_label.setFixedWidth(40)
        self.speed_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-weight: 600; "
            f"background: transparent; border: none;"
        )
        speed_layout.addWidget(self.speed_slider, stretch=1)
        speed_layout.addWidget(self.speed_label)

        speed_widget = QWidget()
        speed_widget.setLayout(speed_layout)
        self.voice_card.add_row("Tốc độ:", speed_widget)

        # Auto-fit checkbox
        self.auto_fit_check = QCheckBox("Tự động khớp timestamp")
        self.auto_fit_check.setChecked(True)
        self.voice_card.add_row("Auto-fit:", self.auto_fit_check)

        # Max auto-fit speed slider (caps how hard the voice is compressed)
        maxfit_layout = QHBoxLayout()
        self.maxfit_slider = create_slider(100, 250, 125)  # 1.0x .. 2.5x (default 1.25x)
        self.maxfit_label = QLabel("1.25x")
        self.maxfit_label.setFixedWidth(40)
        self.maxfit_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-weight: 600; "
            f"background: transparent; border: none;"
        )
        maxfit_layout.addWidget(self.maxfit_slider, stretch=1)
        maxfit_layout.addWidget(self.maxfit_label)
        maxfit_widget = QWidget()
        maxfit_widget.setLayout(maxfit_layout)
        self.maxfit_slider.valueChanged.connect(
            lambda v: self.maxfit_label.setText(f"{v / 100.0:.2f}x")
        )
        self.maxfit_slider.setToolTip(
            "Trần tốc độ khi auto-fit. Thấp hơn (vd 1.25x) cho giọng tự nhiên hơn, "
            "tránh 'chipmunk', nhưng đoạn quá dài có thể bị đẩy lùi nhiều hơn."
        )
        self.voice_card.add_row("Trần fit:", maxfit_widget)

        # VieNeu temperature slider (voice stability vs expressiveness)
        temp_layout = QHBoxLayout()
        self.temp_slider = create_slider(50, 120, 80)  # 0.50 .. 1.20, default 0.80
        self.temp_label = QLabel("0.80")
        self.temp_label.setFixedWidth(40)
        self.temp_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-weight: 600; "
            f"background: transparent; border: none;"
        )
        temp_layout.addWidget(self.temp_slider, stretch=1)
        temp_layout.addWidget(self.temp_label)
        temp_widget = QWidget()
        temp_widget.setLayout(temp_layout)
        self.temp_slider.valueChanged.connect(
            lambda v: self.temp_label.setText(f"{v / 100.0:.2f}")
        )
        self.temp_slider.setToolTip(
            "Temperature của VieNeu. Thấp (0.6) = giọng ổn định, đều hơn; "
            "cao (0.9) = biểu cảm hơn nhưng dễ lỗi/run."
        )
        self.voice_card.add_row("Độ ổn định:", temp_widget)

        # VieNeu emotion (only affects cloned voices)
        self.emotion_combo = create_combo(["Tự nhiên", "Kể chuyện"], current=0)
        self.emotion_combo.setToolTip(
            "Sắc thái VieNeu. CHỈ tác dụng với giọng đã clone — giọng preset bỏ qua."
        )
        self.voice_card.add_row("Sắc thái:", self.emotion_combo)

        # Burn subtitles checkbox
        self.burn_subs_check = QCheckBox("Burn phụ đề vào video (đổi kiểu ở nút 🎨 Visual)")
        self.burn_subs_check.setChecked(True)
        self.voice_card.add_row("Phụ đề:", self.burn_subs_check)

        # Keep background music checkbox
        self.keep_bg_check = QCheckBox("Giữ nhạc nền & duck dưới giọng đọc")
        self.keep_bg_check.setChecked(True)
        self.keep_bg_check.setToolTip(
            "Bật: giữ nhạc/tiếng động gốc và hạ âm lượng khi có thoại. "
            "Tắt: thay sạch audio gốc bằng giọng đọc."
        )
        self.voice_card.add_row("Nhạc nền:", self.keep_bg_check)

        # Duck level slider (how much the background is lowered under speech)
        duck_layout = QHBoxLayout()
        self.duck_slider = create_slider(0, 25, 10)  # dB
        self.duck_label = QLabel("10 dB")
        self.duck_label.setFixedWidth(48)
        self.duck_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-weight: 600; "
            f"background: transparent; border: none;"
        )
        duck_layout.addWidget(self.duck_slider, stretch=1)
        duck_layout.addWidget(self.duck_label)
        duck_widget = QWidget()
        duck_widget.setLayout(duck_layout)
        self.duck_slider.valueChanged.connect(
            lambda v: self.duck_label.setText(f"{v} dB")
        )
        self.duck_slider.setToolTip("Mức hạ nhạc nền khi có thoại (cao hơn = nền chìm hơn).")
        # Disable the duck slider when background is not kept
        self.keep_bg_check.toggled.connect(self.duck_slider.setEnabled)
        self.voice_card.add_row("Mức duck:", duck_widget)

        # Background gain slider (overall volume of the ORIGINAL audio track)
        bggain_layout = QHBoxLayout()
        self.bg_gain_slider = create_slider(-20, 6, 0)  # dB
        self.bg_gain_label = QLabel("+0 dB")
        self.bg_gain_label.setFixedWidth(48)
        self.bg_gain_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-weight: 600; "
            f"background: transparent; border: none;"
        )
        bggain_layout.addWidget(self.bg_gain_slider, stretch=1)
        bggain_layout.addWidget(self.bg_gain_label)
        bggain_widget = QWidget()
        bggain_widget.setLayout(bggain_layout)
        self.bg_gain_slider.valueChanged.connect(
            lambda v: self.bg_gain_label.setText(f"{v:+d} dB")
        )
        self.bg_gain_slider.setToolTip(
            "Tổng âm lượng TIẾNG GỐC của video (nhạc nền, tiếng động, giọng gốc) "
            "trong suốt video. Số âm = nhỏ hơn (vd -10 để giọng gốc chìm hẳn), "
            "0 = giữ nguyên. Khác 'Mức duck' — duck chỉ hạ tạm khi có thoại."
        )
        # Only meaningful when the original audio is kept
        self.keep_bg_check.toggled.connect(self.bg_gain_slider.setEnabled)
        self.voice_card.add_row("Nhạc nền gốc:", bggain_widget)

        # Voice gain slider (extra gain on top of automatic normalization)
        vgain_layout = QHBoxLayout()
        self.voice_gain_slider = create_slider(-6, 12, 0)  # dB
        self.voice_gain_label = QLabel("+0 dB")
        self.voice_gain_label.setFixedWidth(48)
        self.voice_gain_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-weight: 600; "
            f"background: transparent; border: none;"
        )
        vgain_layout.addWidget(self.voice_gain_slider, stretch=1)
        vgain_layout.addWidget(self.voice_gain_label)
        vgain_widget = QWidget()
        vgain_widget.setLayout(vgain_layout)
        self.voice_gain_slider.valueChanged.connect(
            lambda v: self.voice_gain_label.setText(f"{v:+d} dB")
        )
        self.voice_gain_slider.setToolTip(
            "Chỉnh thêm âm lượng giọng lồng tiếng. Giọng đã được tự động "
            "chuẩn hóa về mức thoại chuẩn — chỉ chỉnh nếu vẫn thấy to/nhỏ."
        )
        self.voice_card.add_row("Âm lượng giọng:", vgain_widget)

        # Manual translation file
        trans_layout = QHBoxLayout()
        self.trans_btn = QPushButton("📄 Chọn file dịch...")
        self.trans_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.trans_btn.clicked.connect(self._browse_translation)
        self.trans_clear_btn = QPushButton("✕")
        self.trans_clear_btn.setFixedWidth(30)
        self.trans_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.trans_clear_btn.clicked.connect(self._clear_translation)
        self.trans_clear_btn.hide()
        trans_layout.addWidget(self.trans_btn, stretch=1)
        trans_layout.addWidget(self.trans_clear_btn)

        trans_widget = QWidget()
        trans_widget.setLayout(trans_layout)
        self.voice_card.add_row("Bản dịch:", trans_widget)

        cards_layout.addWidget(self.voice_card, stretch=1)

        scroll_layout.addLayout(cards_layout)

        # Visual editor row (subtitle & logo placement)
        visual_layout = QHBoxLayout()
        visual_label = QLabel("🎨 Visual:")
        visual_label.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"background: transparent; border: none;"
        )
        self.visual_btn = QPushButton("Chỉnh vị trí phụ đề & logo...")
        self.visual_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.visual_btn.setToolTip(
            "Mở preview khung hình đầu video: kéo thả vị trí phụ đề, "
            "thêm logo/watermark trước khi render."
        )
        self.visual_btn.setEnabled(False)
        self.visual_btn.clicked.connect(self._open_visual_editor)

        self.visual_clear_btn = QPushButton("✕")
        self.visual_clear_btn.setFixedWidth(30)
        self.visual_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.visual_clear_btn.setToolTip("Bỏ tùy chỉnh visual (dùng mặc định)")
        self.visual_clear_btn.clicked.connect(self._clear_visual_config)
        self.visual_clear_btn.hide()

        visual_layout.addWidget(visual_label)
        visual_layout.addWidget(self.visual_btn, stretch=1)
        visual_layout.addWidget(self.visual_clear_btn)
        scroll_layout.addLayout(visual_layout)

        # Output path selector
        output_layout = QHBoxLayout()
        output_label = QLabel("📂 Output:")
        output_label.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"background: transparent; border: none;"
        )
        self.output_btn = QPushButton("Chọn nơi lưu video...")
        self.output_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.output_btn.clicked.connect(self._browse_output)
        output_layout.addWidget(output_label)
        output_layout.addWidget(self.output_btn, stretch=1)
        scroll_layout.addLayout(output_layout)

        # Start button
        self.start_btn = QPushButton("🚀  Bắt đầu lồng tiếng")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.setFixedHeight(52)
        self.start_btn.setStyleSheet(primary_button_style())
        self.start_btn.setEnabled(False)
        scroll_layout.addWidget(self.start_btn)

        # Cancel button (hidden by default)
        self.cancel_btn = QPushButton("⏹️  Hủy")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setFixedHeight(42)
        self.cancel_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Colors.ERROR};
                border: none; color: white; font-weight: 600;
                border-radius: {Sizes.BORDER_RADIUS_SM}px; font-size: {Fonts.SIZE_MD}px;
            }}
            QPushButton:hover {{ background-color: #E0704F; }}
        """)
        self.cancel_btn.hide()
        scroll_layout.addWidget(self.cancel_btn)

        # Batch progress label (hidden by default)
        self.batch_progress_label = QLabel("")
        self.batch_progress_label.setStyleSheet(
            f"color: {Colors.ACCENT_PRIMARY}; font-size: {Fonts.SIZE_MD}px; "
            f"font-weight: 600; background: transparent; border: none;"
        )
        self.batch_progress_label.hide()
        scroll_layout.addWidget(self.batch_progress_label)

        # Overall animated progress bar — a friendly at-a-glance loader
        self.loading_bar = LoadingBar()
        scroll_layout.addWidget(self.loading_bar)

        # Log console
        log_label = QLabel("📋 Log")
        log_label.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"font-weight: 600; background: transparent; border: none;"
        )
        scroll_layout.addWidget(log_label)

        self.log_console = QTextEdit()
        self.log_console.setReadOnly(True)
        self.log_console.setMinimumHeight(120)
        self.log_console.setMaximumHeight(200)
        self.log_console.setPlaceholderText("Log sẽ hiển thị ở đây khi pipeline chạy...")
        scroll_layout.addWidget(self.log_console)

        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)
        left_layout.addWidget(scroll, stretch=1)

        main_layout.addWidget(left_widget, stretch=1)

        # ===== RIGHT: Progress tracker =====
        self.progress_tracker = ProgressTracker()
        self.progress_tracker.setFixedWidth(Sizes.PROGRESS_PANEL_WIDTH)
        main_layout.addWidget(self.progress_tracker)

        # ---- Internal state ----
        self._output_path = None
        self._translation_file = None
        self._visual_config = None
        # Thư mục lưu output được nhớ giữa các phiên (nạp ở _apply_saved_defaults)
        self._last_output_dir = None
        # Video gần nhất dùng làm preview cho editor phụ đề/logo — GIỮ lại kể cả
        # sau khi drop zone bị dọn trống (xong 1 video), để vẫn chỉnh visual được.
        self._last_preview_video = None

        # Apply initial mode style
        self._set_mode(False)

    def _connect_signals(self):
        """Connect internal widget signals."""
        self.drop_zone.file_selected.connect(self._on_file_selected)
        self.speed_slider.valueChanged.connect(self._on_speed_changed)
        self.start_btn.clicked.connect(self._on_start_clicked)
        self.cancel_btn.clicked.connect(self.cancel_pipeline)
        self.burn_subs_check.toggled.connect(self._on_burn_subs_toggled)

    def _on_burn_subs_toggled(self, _checked: bool):
        """Reflect the burn-subs toggle in the Visual button and remember it."""
        self._update_visual_button()
        self._save_visual_prefs()

    # ---- Mode switching ----

    def _set_mode(self, batch: bool):
        """Switch between single-video and batch-folder mode."""
        self._batch_mode = batch

        # Update button styles
        active_style = f"""
            QPushButton {{
                background: {Colors.ACCENT_PRIMARY}; color: white;
                border: none; font-weight: 600;
                border-radius: {Sizes.BORDER_RADIUS_SM}px;
                padding: 0 16px; font-size: 13px;
            }}
        """
        inactive_style = f"""
            QPushButton {{
                background: {Colors.BG_CARD}; color: {Colors.TEXT_SECONDARY};
                border: 1px solid {Colors.BORDER};
                border-radius: {Sizes.BORDER_RADIUS_SM}px;
                padding: 0 16px; font-size: 13px;
            }}
            QPushButton:hover {{ color: {Colors.TEXT_PRIMARY}; }}
        """

        if batch:
            self.batch_mode_btn.setStyleSheet(active_style)
            self.single_mode_btn.setStyleSheet(inactive_style)
            self.drop_zone.hide()
            self.batch_widget.show()
            self.start_btn.setText("🚀  Bắt đầu Batch lồng tiếng")
            self.start_btn.setEnabled(len(self._batch_files) > 0)
            self.visual_btn.setEnabled(len(self._batch_files) > 0)
        else:
            self.single_mode_btn.setStyleSheet(active_style)
            self.batch_mode_btn.setStyleSheet(inactive_style)
            self.drop_zone.show()
            self.batch_widget.hide()
            self.start_btn.setText("🚀  Bắt đầu lồng tiếng")
            self.start_btn.setEnabled(self.drop_zone.file_path is not None)
            self.visual_btn.setEnabled(self.drop_zone.file_path is not None)

    # ---- Batch folder handling ----

    def _browse_folder(self):
        """Open folder dialog to select batch input folder."""
        folder = QFileDialog.getExistingDirectory(
            self, "Chọn folder chứa video", self.drop_zone.start_dir or ""
        )
        if folder:
            self._save_path_pref("last_input_dir", folder)
            self._set_batch_folder(folder)

    def _set_batch_folder(self, folder: str):
        """Set the batch folder and scan for video files."""
        from gui.workers.batch_worker import scan_video_files

        self._batch_folder = folder
        self._batch_files = scan_video_files(folder)

        if not self._batch_files:
            self.batch_label.setText("⚠️ Không tìm thấy video nào!")
            self.batch_info_label.setText(f"Folder: {folder}")
            self.start_btn.setEnabled(False)
            self.clear_folder_btn.show()
            return

        self.batch_label.setText(f"✅ {len(self._batch_files)} video")
        file_names = [os.path.basename(f) for f in self._batch_files[:5]]
        preview = ", ".join(file_names)
        if len(self._batch_files) > 5:
            preview += f" ... (+{len(self._batch_files) - 5} video nữa)"
        self.batch_info_label.setText(preview)
        self.clear_folder_btn.show()

        self.batch_widget.setStyleSheet(f"""
            QFrame {{
                background-color: rgba(45, 164, 78, 0.06);
                border: 1.5px solid rgba(45, 164, 78, 0.35);
                border-radius: {Sizes.BORDER_RADIUS}px;
            }}
        """)

        # Auto-set output folder
        out_folder = os.path.join(folder, "output")
        self._output_path = out_folder
        self.output_btn.setText(f"📂 {out_folder}")
        self.start_btn.setEnabled(True)
        self.visual_btn.setEnabled(True)

    def _clear_folder(self):
        """Clear the batch folder selection."""
        self._batch_folder = None
        self._batch_files = []
        self.batch_label.setText("Chọn folder chứa video")
        self.batch_info_label.setText("")
        self.clear_folder_btn.hide()
        self.start_btn.setEnabled(False)
        self.visual_btn.setEnabled(False)
        self.batch_widget.setStyleSheet(f"""
            QFrame {{
                background-color: {Colors.BG_CARD};
                border: 2px dashed rgba(139, 148, 158, 0.2);
                border-radius: {Sizes.BORDER_RADIUS}px;
            }}
        """)

    # ---- Slot handlers ----

    def _on_file_selected(self, path: str):
        """Handle file selection - enable start button and auto-set output."""
        if not self._batch_mode:
            self.start_btn.setEnabled(True)
        self.visual_btn.setEnabled(True)

        # Nhớ video này để vẫn mở được editor phụ đề/logo sau khi dọn drop zone.
        self._last_preview_video = path

        # Nhớ thư mục input cho phiên sau + để dialog chọn file mở đúng chỗ.
        in_dir = os.path.dirname(path)
        self.drop_zone.start_dir = in_dir
        self._save_path_pref("last_input_dir", in_dir)

        # Auto-generate output path. Ưu tiên thư mục output đã dùng lần trước
        # (nhớ giữa các phiên); nếu chưa có thì dùng thư mục 'output' cạnh input.
        base = os.path.splitext(os.path.basename(path))[0]
        out_dir = self._last_output_dir if (self._last_output_dir and os.path.isdir(self._last_output_dir)) \
            else os.path.join(in_dir, "output")
        self._output_path = os.path.join(out_dir, f"{base}_dubbed.mp4")
        self.output_btn.setText(f"📂 {self._output_path}")

    # ---- Visual editor (subtitle & logo placement) ----

    def _preview_video_path(self):
        """Video used as the visual-editor preview (batch: first file).

        Ở chế độ 1 video, nếu drop zone đã bị dọn (xong 1 video), lùi về video
        preview gần nhất còn trên đĩa — nhờ vậy vẫn mở được editor phụ đề/logo.
        """
        if self._batch_mode:
            return self._batch_files[0] if self._batch_files else None
        if self.drop_zone.file_path:
            return self.drop_zone.file_path
        if self._last_preview_video and os.path.isfile(self._last_preview_video):
            return self._last_preview_video
        return None

    def _open_visual_editor(self):
        """Open the drag-and-drop visual editor on the selected video's first frame."""
        video = self._preview_video_path()
        if not video:
            QMessageBox.warning(self, "Chưa có video", "Vui lòng chọn video trước.")
            return

        from gui.widgets.visual_editor import VisualEditorDialog
        dlg = VisualEditorDialog(
            video,
            config=self._visual_config,
            burn_subs=self.burn_subs_check.isChecked(),
            parent=self,
        )
        if dlg.exec():
            self._visual_config = dlg.get_config()
            # Keep the main-page checkbox in sync with the editor's toggle
            self.burn_subs_check.setChecked(dlg.burn_subs())
            self._update_visual_button()
            self._save_visual_prefs()

    def _clear_visual_config(self):
        """Drop the custom visual config, falling back to defaults."""
        self._visual_config = None
        self._update_visual_button()
        self._save_visual_prefs()

    def _update_visual_button(self):
        """Reflect whether a custom visual config is active."""
        if self._visual_config:
            sub = self._visual_config.get("subtitle", {})
            align_vi = {"left": "trái", "center": "giữa", "right": "phải"}
            if self.burn_subs_check.isChecked():
                desc = f"phụ đề canh {align_vi.get(sub.get('h_align', 'center'), 'giữa')}"
            else:
                desc = "không phụ đề"
            if self._visual_config.get("logo"):
                desc += " + logo"
            if self._visual_config.get("blur_regions"):
                desc += " + làm mờ sub gốc"
            self.visual_btn.setText(f"✓ Đã tùy chỉnh ({desc})")
            self.visual_clear_btn.show()
        else:
            self.visual_btn.setText("Chỉnh vị trí phụ đề & logo...")
            self.visual_clear_btn.hide()

    def _on_speed_changed(self, value: int):
        """Update speed label when slider changes."""
        speed = value / 100.0
        self.speed_label.setText(f"{speed:.1f}x")

    def _browse_output(self):
        """Open save dialog for output video / folder."""
        start = self._output_path or self._last_output_dir or ""
        if self._batch_mode:
            path = QFileDialog.getExistingDirectory(
                self, "Chọn folder lưu video đầu ra", start
            )
            if path:
                self._output_path = path
                self.output_btn.setText(f"📂 {path}")
                self._last_output_dir = path
                self._save_path_pref("last_output_dir", path)
        else:
            path, _ = QFileDialog.getSaveFileName(
                self, "Chọn nơi lưu video đầu ra", start,
                "Video Files (*.mp4);;All Files (*)"
            )
            if path:
                self._output_path = path
                self.output_btn.setText(f"📂 {path}")
                self._last_output_dir = os.path.dirname(path)
                self._save_path_pref("last_output_dir", self._last_output_dir)

    def _browse_translation(self):
        """Open file dialog for manual translation file."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn file bản dịch",  "",
            "Text Files (*.txt);;All Files (*)"
        )
        if path:
            self._translation_file = path
            self.trans_btn.setText(f"📄 {os.path.basename(path)}")
            self.trans_clear_btn.show()

    def _add_custom_voices_to_combo(self):
        """Append saved cloned voices to the combo (read from disk, no model load)."""
        try:
            from video_long_tieng.voice_library import VoiceLibrary
            custom = VoiceLibrary().list_voices()
        except Exception:
            custom = []

        for name, _vid in custom:
            # Store the display name as data; VoiceGenerator resolves it back
            # to the saved codes when dubbing.
            self.voice_combo.addItem(f"⭐ {name} (đã clone)", name)

    def _clone_voice(self):
        """Clone a new voice from a reference clip, then add it to the combo."""
        ref_audio, _ = QFileDialog.getOpenFileName(
            self, "Chọn file audio mẫu (3-10s, giọng rõ, không nhạc nền)",
            "", "Audio/Video (*.wav *.mp3 *.m4a *.flac *.ogg *.mp4 *.mkv);;Tất cả (*.*)"
        )
        if not ref_audio:
            return

        name, ok = QInputDialog.getText(self, "Đặt tên giọng", "Tên giọng:")
        if not ok or not name.strip():
            return
        name = name.strip()

        self.clone_voice_btn.setEnabled(False)
        self.clone_voice_btn.setText("⏳")
        self._on_log_message(f"🎤 Đang clone giọng '{name}' từ {os.path.basename(ref_audio)}...")

        class CloneThread(QThread):
            done = pyqtSignal(str)
            error = pyqtSignal(str)

            def __init__(self, name, ref_audio):
                super().__init__()
                self._name = name
                self._ref_audio = ref_audio

            def run(self):
                try:
                    from video_long_tieng.tts import VoiceGenerator
                    VoiceGenerator().clone_voice(self._name, self._ref_audio)
                    self.done.emit(self._name)
                except Exception as e:
                    self.error.emit(str(e))

        self._clone_thread = CloneThread(name, ref_audio)
        self._clone_thread.done.connect(self._on_clone_done)
        self._clone_thread.error.connect(self._on_clone_error)
        self._clone_thread.start()

    def _on_clone_done(self, name: str):
        """Refresh the combo and select the newly cloned voice."""
        self.clone_voice_btn.setEnabled(True)
        self.clone_voice_btn.setText("🎤＋")
        self._on_log_message(f"✅ Đã lưu giọng '{name}'. Có thể chọn trong danh sách giọng.")

        # Rebuild custom entries: drop any existing custom items, re-add fresh
        for i in range(self.voice_combo.count() - 1, -1, -1):
            label = self.voice_combo.itemText(i)
            if label.startswith("⭐"):
                self.voice_combo.removeItem(i)
        self._add_custom_voices_to_combo()

        # Select the new voice
        for i in range(self.voice_combo.count()):
            if self.voice_combo.itemData(i) == name:
                self.voice_combo.setCurrentIndex(i)
                break

    def _on_clone_error(self, error: str):
        """Handle clone failure."""
        self.clone_voice_btn.setEnabled(True)
        self.clone_voice_btn.setText("🎤＋")
        self._on_log_message(f"❌ Clone giọng thất bại: {error}")
        QMessageBox.warning(self, "Clone giọng thất bại", error)

    _TTS_ENGINE_CODES = ["vieneu", "ausync"]
    _AUSYNC_MODELS = ["fast", "myna-1-turbo", "myna-1", "myna-2"]

    def _get_tts_engine_code(self) -> str:
        idx = self.tts_engine_combo.currentIndex()
        return self._TTS_ENGINE_CODES[idx] if idx < len(self._TTS_ENGINE_CODES) else "vieneu"

    def _on_tts_engine_changed(self):
        """
        Hiện/ẩn các control chỉ áp dụng cho một engine.

        Giọng của hai engine hoàn toàn khác nhau (preset VieNeu vs voice_id trên
        tài khoản AusyncLab) nên combo giọng phải nạp lại, không dùng chéo được.
        """
        is_ausync = self._get_tts_engine_code() == "ausync"
        self.ausync_model_combo.setVisible(is_ausync)
        self.ausync_model_label.setVisible(is_ausync)
        # Clone giọng là tính năng của VieNeu; AusyncLab clone ở dashboard của họ.
        self.clone_voice_btn.setVisible(not is_ausync)

        self.voice_combo.clear()
        if is_ausync:
            self.voice_combo.addItem("— Bấm 🔄 để tải giọng từ AusyncLab —", None)
        else:
            for label, voice_id in self._preset_voices:
                self.voice_combo.addItem(label, voice_id)
            self._add_custom_voices_to_combo()

    def _refresh_voices(self):
        """Reload voice list from the selected TTS engine (background thread)."""
        self.refresh_voices_btn.setEnabled(False)
        self.refresh_voices_btn.setText("⏳")

        from PyQt6.QtCore import QThread

        engine = self._get_tts_engine_code()
        ausync_key = self._get_ausync_key()

        class VoiceLoaderThread(QThread):
            """Background thread to load voices without freezing UI."""
            voices_loaded = pyqtSignal(list)
            load_error = pyqtSignal(str)

            def run(self):
                try:
                    if engine == "ausync":
                        from video_long_tieng.ausync import AusyncClient
                        voices = AusyncClient(api_key=ausync_key).list_voices()
                    else:
                        from vieneu import Vieneu
                        voices = Vieneu().list_preset_voices()
                    self.voices_loaded.emit(voices)
                except Exception as e:
                    self.load_error.emit(str(e))

        self._voice_loader = VoiceLoaderThread()
        self._voice_loader.voices_loaded.connect(self._on_voices_loaded)
        self._voice_loader.load_error.connect(self._on_voices_load_error)
        self._voice_loader.start()

    def _on_voices_loaded(self, voices: list):
        """Handle voices loaded from engine."""
        current_data = self.voice_combo.currentData()
        is_ausync = self._get_tts_engine_code() == "ausync"

        self.voice_combo.clear()
        if is_ausync:
            # AusyncLab bắt buộc voice_id — không có khái niệm "giọng mặc định",
            # và giọng clone trong voices/ là của VieNeu nên không dùng chéo được.
            if not voices:
                self.voice_combo.addItem("— Tài khoản chưa có giọng nào —", None)
        else:
            self.voice_combo.addItem("Mặc định", None)

        for label, voice_id in voices:
            self.voice_combo.addItem(label, voice_id)

        if not is_ausync:
            # Re-append saved cloned voices so a preset refresh doesn't drop them
            self._add_custom_voices_to_combo()

        # Restore previous selection
        for i in range(self.voice_combo.count()):
            if self.voice_combo.itemData(i) == current_data:
                self.voice_combo.setCurrentIndex(i)
                break

        self.refresh_voices_btn.setEnabled(True)
        self.refresh_voices_btn.setText("🔄")
        if is_ausync:
            self._on_log_message(f"☁️ Đã tải {len(voices)} giọng từ AusyncLab.")

    def _on_voices_load_error(self, error: str):
        """Handle voice loading error."""
        self.refresh_voices_btn.setEnabled(True)
        self.refresh_voices_btn.setText("🔄")
        self._on_log_message(f"⚠️ Không thể tải danh sách giọng: {error}")
        if self._get_tts_engine_code() == "ausync":
            # Nguyên nhân hay gặp là thiếu/sai API key — log console dễ bị bỏ sót.
            QMessageBox.warning(self, "Không tải được giọng AusyncLab", error)

    def _clear_translation(self):
        """Clear manual translation file."""
        self._translation_file = None
        self.trans_btn.setText("📄 Chọn file dịch...")
        self.trans_clear_btn.hide()

    # ---- Pipeline control ----

    def _get_language_code(self) -> str:
        """Convert language combo selection to Whisper language code."""
        lang_map = {
            "Tự động": None,
            "English (en)": "en",
            "Japanese (ja)": "ja",
            "Korean (ko)": "ko",
            "Chinese (zh)": "zh",
            "French (fr)": "fr",
            "German (de)": "de",
            "Spanish (es)": "es",
            "Russian (ru)": "ru",
            "Vietnamese (vi)": "vi",
        }
        return lang_map.get(self.lang_combo.currentText())

    def _get_source_code(self) -> str:
        """'whisper' (nghe audio) hoặc 'ocr' (đọc phụ đề cứng)."""
        return "ocr" if self.source_combo.currentIndex() == 1 else "whisper"

    # Ánh xạ ngôn ngữ gốc → mã ngôn ngữ RapidOCR. Whisper 'zh' ↔ OCR 'ch'.
    _WHISPER_TO_OCR_LANG = {"zh": "ch", "ja": "japan", "ko": "korean", "en": "en"}

    def _get_ocr_lang(self) -> str:
        """Mã ngôn ngữ cho RapidOCR, suy ra từ combo 'Ngôn ngữ gốc' (mặc định ch)."""
        return self._WHISPER_TO_OCR_LANG.get(self._get_language_code(), "ch")

    def _on_source_changed(self, _index: int = 0) -> None:
        """Nguồn OCR thì model Whisper vô nghĩa — mờ đi cho đỡ rối."""
        is_ocr = self._get_source_code() == "ocr"
        self.model_combo.setEnabled(not is_ocr)

    # Engine codes in the SAME order as the "Engine dịch" combo items.
    _ENGINE_CODES = ["gemini", "manual"]
    # Style codes in the SAME order as the "Phong cách" combo items.
    _STYLE_CODES = ["review", "narration", "casual", "literal"]

    def _apply_saved_defaults(self) -> None:
        """
        Preselect engine/style from the user's saved Settings.

        Without this the combos always reset to the first item on every open,
        silently ignoring the engine the user chose in Settings — so a
        carefully-tuned default never actually runs.

        Config đã lưu từ bản cũ có thể chứa engine đã gỡ (auto/ollama/google...);
        rơi về 'gemini' thay vì để combo lệch với code engine thực sự gửi đi.
        """
        from gui.pages.settings_page import load_config
        config = load_config()

        engine = config.get("default_engine", "gemini")
        if engine in self._ENGINE_CODES:
            self.engine_combo.setCurrentIndex(self._ENGINE_CODES.index(engine))

        style = config.get("default_style", "review")
        if style in self._STYLE_CODES:
            self.style_combo.setCurrentIndex(self._STYLE_CODES.index(style))

        # Ghi nhớ tùy chỉnh Visual (phụ đề + logo + làm mờ sub) và trạng thái
        # burn phụ đề từ lần trước. Config visual dùng toạ độ theo tỷ lệ khung
        # hình nên tái dùng được cho video mới.
        saved_visual = config.get("visual_config")
        if isinstance(saved_visual, dict) and saved_visual:
            self._visual_config = saved_visual
        if "burn_subs" in config:
            self.burn_subs_check.setChecked(bool(config["burn_subs"]))
        self._update_visual_button()

        # Nhớ thư mục input/output của phiên trước để mở dialog đúng chỗ.
        last_in = config.get("last_input_dir", "")
        if last_in and os.path.isdir(last_in):
            self.drop_zone.start_dir = last_in
        last_out = config.get("last_output_dir", "")
        if last_out and os.path.isdir(last_out):
            self._last_output_dir = last_out

    def _save_visual_prefs(self) -> None:
        """Lưu tùy chỉnh Visual + trạng thái burn phụ đề để nhớ cho lần sau."""
        from gui.pages.settings_page import load_config, save_config
        config = load_config()
        config["visual_config"] = self._visual_config
        config["burn_subs"] = self.burn_subs_check.isChecked()
        save_config(config)

    def _save_path_pref(self, key: str, value: str) -> None:
        """Ghi nhớ một thư mục path (input/output) vào config để dùng phiên sau."""
        if not value:
            return
        from gui.pages.settings_page import load_config, save_config
        config = load_config()
        config[key] = value
        save_config(config)

    def _get_engine_code(self) -> str:
        """Convert engine combo selection to engine code."""
        idx = self.engine_combo.currentIndex()
        return self._ENGINE_CODES[idx] if idx < len(self._ENGINE_CODES) else "gemini"

    def _get_style_code(self) -> str:
        """Convert style combo selection to style code."""
        style_map = {
            "Review phim": "review",
            "Thuyết minh": "narration",
            "Tự nhiên / Gen Z": "casual",
            "Sát nghĩa": "literal",
        }
        return style_map.get(self.style_combo.currentText(), "review")

    def _get_voice_name(self) -> str:
        """Get selected voice name, or None for default."""
        return self.voice_combo.currentData()

    @staticmethod
    def _get_ausync_key() -> str:
        """AusyncLab API key từ Cài đặt (đã được đẩy vào env khi trang mở)."""
        return os.environ.get("AUSYNC_API_KEY", "")

    def _get_ausync_model(self) -> str:
        idx = self.ausync_model_combo.currentIndex()
        return self._AUSYNC_MODELS[idx] if idx < len(self._AUSYNC_MODELS) else "fast"

    def _build_base_config(self) -> dict:
        """Build pipeline configuration dictionary from UI state (no input/output)."""
        # Collect Gemini API keys for rotation
        api_keys_str = os.environ.get("GEMINI_API_KEYS", "")
        api_keys = [k.strip() for k in api_keys_str.split(",") if k.strip()] if api_keys_str else None

        # Combo giọng dùng chung cho cả hai engine, nhưng ý nghĩa của currentData
        # khác nhau: tên preset VieNeu, hay voice_id trên tài khoản AusyncLab.
        tts_engine = self._get_tts_engine_code()
        selected_voice = self._get_voice_name()

        return {
            "whisper_model": self.model_combo.currentText(),
            "transcribe_source": self._get_source_code(),
            "ocr_lang": self._get_ocr_lang(),
            "language": self._get_language_code(),
            "voice": None if tts_engine == "ausync" else selected_voice,
            "tts_engine": tts_engine,
            "ausync_api_key": self._get_ausync_key() or None,
            "ausync_voice_id": selected_voice if tts_engine == "ausync" else None,
            "ausync_model": self._get_ausync_model(),
            "ref_audio": None,
            "speed": self.speed_slider.value() / 100.0,
            "auto_fit": self.auto_fit_check.isChecked(),
            "max_fit_speed": self.maxfit_slider.value() / 100.0,
            "temperature": self.temp_slider.value() / 100.0,
            "emotion": "storytelling" if self.emotion_combo.currentIndex() == 1 else "natural",
            "keep_background": self.keep_bg_check.isChecked(),
            "duck_db": float(self.duck_slider.value()),
            "bg_gain_db": float(self.bg_gain_slider.value()),
            "voice_gain_db": float(self.voice_gain_slider.value()),
            "translate_engine": self._get_engine_code(),
            "translate_style": self._get_style_code(),
            "gemini_api_key": os.environ.get("GEMINI_API_KEY"),
            "gemini_api_keys": api_keys,
            "translation_file": self._translation_file,
            "export_srt": True,
            "burn_subs": self.burn_subs_check.isChecked(),
            "keep_temp": False,
            "device": None,
            "visual": self._visual_config,
        }

    def _build_config(self) -> dict:
        """Build single-video pipeline config."""
        config = self._build_base_config()
        config["input_video"] = self.drop_zone.file_path
        config["output_video"] = self._output_path
        return config

    def _on_start_clicked(self):
        """Route to single or batch pipeline."""
        if self._batch_mode:
            self.start_batch()
        else:
            self.start_pipeline()

    def _ausync_ready(self) -> bool:
        """
        Chặn sớm khi chọn AusyncLab mà chưa đủ điều kiện.

        Không chặn thì lỗi chỉ nổ ở bước 3, tức là sau khi Whisper + Gemini đã
        chạy xong — mất thời gian và tốn quota dịch cho một lần chạy hỏng.
        """
        if self._get_tts_engine_code() != "ausync":
            return True
        if not self._get_ausync_key():
            QMessageBox.warning(
                self, "Thiếu AusyncLab API key",
                "Vào tab Cài đặt → nhập 'AusyncLab Key' rồi Lưu, sau đó thử lại."
            )
            return False
        if not self.voice_combo.currentData():
            QMessageBox.warning(
                self, "Chưa chọn giọng AusyncLab",
                "Bấm nút 🔄 cạnh ô Giọng để tải danh sách giọng từ tài khoản "
                "AusyncLab, rồi chọn một giọng."
            )
            return False
        return True

    def start_pipeline(self):
        """Start the dubbing pipeline for a single video."""
        if not self.drop_zone.file_path:
            return
        if not self._output_path:
            QMessageBox.warning(self, "Thiếu output", "Vui lòng chọn nơi lưu video đầu ra.")
            return
        if not self._ausync_ready():
            return

        # Ensure output directory exists
        out_dir = os.path.dirname(self._output_path)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)

        config = self._build_config()

        self._set_processing_state(True)
        self.log_console.clear()
        self.loading_bar.start("Đang khởi động pipeline...")
        self.progress_tracker.start_pipeline()

        from gui.workers.pipeline_worker import PipelineWorker
        self._worker = PipelineWorker(config)
        self._worker.step_started.connect(self._on_step_started)
        self._worker.step_finished.connect(self._on_step_finished)
        self._worker.log_message.connect(self._on_log_message)
        self._worker.pipeline_finished.connect(self._on_pipeline_finished)
        self._worker.pipeline_cancelled.connect(self._on_pipeline_cancelled)
        self._worker.pipeline_error.connect(self._on_pipeline_error)
        self._worker.manual_translation_required.connect(self._on_manual_translation_required)
        self._worker.start()

    def start_batch(self):
        """Start batch processing for all videos in the selected folder."""
        if not self._batch_files:
            QMessageBox.warning(self, "Không có video", "Folder không chứa video nào.")
            return
        if not self._output_path:
            QMessageBox.warning(self, "Thiếu output", "Vui lòng chọn folder lưu video đầu ra.")
            return
        if not self._ausync_ready():
            return

        os.makedirs(self._output_path, exist_ok=True)

        # Confirm
        count = len(self._batch_files)
        reply = QMessageBox.question(
            self, "Xác nhận Batch",
            f"Bạn muốn lồng tiếng {count} video?\n\n"
            f"Input: {self._batch_folder}\n"
            f"Output: {self._output_path}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        config = self._build_base_config()

        self._set_processing_state(True)
        self.log_console.clear()
        self.loading_bar.start(f"Đang khởi động batch ({count} video)...")
        self.batch_progress_label.show()
        self.batch_progress_label.setText(f"📹 Batch: 0/{count}")
        self.progress_tracker.start_pipeline()

        from gui.workers.batch_worker import BatchWorker
        self._batch_worker = BatchWorker(
            video_files=self._batch_files,
            base_config=config,
            output_folder=self._output_path,
        )
        self._batch_worker.batch_progress.connect(self._on_batch_progress)
        self._batch_worker.step_started.connect(self._on_step_started)
        self._batch_worker.step_finished.connect(self._on_step_finished)
        self._batch_worker.log_message.connect(self._on_log_message)
        self._batch_worker.batch_finished.connect(self._on_batch_finished)
        self._batch_worker.start()

    def cancel_pipeline(self):
        """Cancel the running pipeline or batch."""
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._on_log_message("⚠️ Đang hủy pipeline...")
        if self._batch_worker and self._batch_worker.isRunning():
            self._batch_worker.cancel()
            self._on_log_message("⚠️ Đang hủy batch...")

    def _set_processing_state(self, processing: bool):
        """Toggle UI between idle and processing states."""
        self.start_btn.setVisible(not processing)
        self.cancel_btn.setVisible(processing)
        self.drop_zone.set_enabled_state(not processing)
        self.config_card.setEnabled(not processing)
        self.voice_card.setEnabled(not processing)
        self.visual_btn.setEnabled(
            not processing and self._preview_video_path() is not None
        )
        self.visual_clear_btn.setEnabled(not processing)
        self.single_mode_btn.setEnabled(not processing)
        self.batch_mode_btn.setEnabled(not processing)
        if not processing:
            self.batch_progress_label.hide()

    # ---- Worker signal handlers ----

    # Nhãn bước cho thanh loading (khớp thứ tự 4 bước của pipeline).
    _STEP_LABELS = ["Nhận dạng giọng nói", "Dịch thuật", "Tạo giọng đọc", "Ghép video"]

    def _on_step_started(self, step_index: int):
        """Mark a pipeline step as running."""
        self.progress_tracker.set_step_status(step_index, "running")
        n = len(self._STEP_LABELS)
        if 0 <= step_index < n:
            label = self._STEP_LABELS[step_index]
            # Nhích tới đầu dải của bước để thanh luôn chuyển động khi bắt đầu.
            pct = int(step_index / n * 100) + 3
            self.loading_bar.set_progress(pct, f"Bước {step_index + 1}/{n}: {label}...")

    def _on_step_finished(self, step_index: int):
        """Mark a pipeline step as done."""
        self.progress_tracker.set_step_status(step_index, "done")
        n = len(self._STEP_LABELS)
        if 0 <= step_index < n:
            self.loading_bar.set_progress(int((step_index + 1) / n * 100))

    def _on_log_message(self, message: str):
        """Append a log message to the console."""
        self.log_console.append(message)
        scrollbar = self.log_console.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _add_result_card(self, path: str, is_folder: bool = False):
        """Append a finished-output card and reveal the results section."""
        if not path:
            return
        card = ResultCard(path, is_folder=is_folder)
        # Video mới nhất lên đầu danh sách
        self._results_layout.insertWidget(0, card)
        self.results_section.show()

    def _reset_input_after_success(self):
        """Clear the upload zone so the page is ready for the next video."""
        self.drop_zone.clear_file()
        self._output_path = None
        self.output_btn.setText("Chọn nơi lưu video...")
        self.start_btn.setEnabled(False)
        # Giữ nút chỉnh phụ đề/logo bật nếu vẫn còn video preview gần nhất — để
        # người dùng tinh chỉnh visual rồi chạy lại (cache giúp render nhanh).
        self.visual_btn.setEnabled(self._preview_video_path() is not None)

    def _on_pipeline_finished(self, results: dict):
        """Handle successful single-video pipeline completion."""
        self._set_processing_state(False)
        self.progress_tracker.finish_pipeline(success=True)
        self.loading_bar.finish(True, "Hoàn tất ✓")

        video_path = results.get("video", "")
        # Video thành phẩm hiện ngay dưới vùng tải lên...
        self._add_result_card(video_path)
        # ...và vùng tải lên được dọn trống, sẵn sàng cho video kế tiếp.
        self._reset_input_after_success()

        msg = f"🎉 Video lồng tiếng đã hoàn tất!\n\n📁 {video_path}"
        QMessageBox.information(self, "Hoàn tất!", msg)

    def _on_pipeline_cancelled(self):
        """Handle user-cancelled pipeline: unlock UI, no error popup."""
        self._set_processing_state(False)
        self.progress_tracker.finish_pipeline(success=False)
        self.loading_bar.finish(False, "Đã hủy")
        self._on_log_message(
            "⏹️ Đã hủy pipeline. File tạm được giữ lại — bấm Bắt đầu để chạy tiếp (resume)."
        )

    def _on_pipeline_error(self, error_msg: str):
        """Handle pipeline error."""
        self._set_processing_state(False)
        self.progress_tracker.finish_pipeline(success=False)
        self.loading_bar.finish(False, "Có lỗi xảy ra")
        self._on_log_message(f"❌ LỖI: {error_msg}")
        QMessageBox.critical(self, "Lỗi Pipeline", f"Đã xảy ra lỗi:\n\n{error_msg[:500]}")

    def _on_manual_translation_required(self, prompt_path: str, segment_count: int):
        """
        Pipeline dừng ở bước dịch và chờ bản dịch thủ công.

        Không phải lỗi: transcript Whisper đã nằm trong cache, nên sau khi người
        dùng chọn file bản dịch và bấm Bắt đầu, pipeline chạy tiếp từ bước 2.
        """
        self._set_processing_state(False)
        self.progress_tracker.finish_pipeline(success=False)
        self.loading_bar.finish(False, "Chờ bản dịch thủ công")

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Cần bản dịch thủ công")
        box.setText(f"Cần dịch {segment_count} câu bằng một AI bên ngoài.")
        box.setInformativeText(
            f"1. Mở file prompt, copy phần dưới dấu ==== gửi cho AI bất kỳ\n"
            f"2. Lưu câu trả lời của AI vào một file .txt\n"
            f"3. Chọn file .txt đó rồi bấm Bắt đầu — Whisper sẽ không chạy lại\n\n"
            f"Prompt: {prompt_path}"
        )
        open_btn = box.addButton("📂 Mở thư mục prompt", QMessageBox.ButtonRole.ActionRole)
        pick_btn = box.addButton("📄 Chọn file bản dịch...", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Để sau", QMessageBox.ButtonRole.RejectRole)
        box.exec()

        clicked = box.clickedButton()
        if clicked is open_btn:
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(os.path.dirname(os.path.abspath(prompt_path)))
            )
        elif clicked is pick_btn:
            self._browse_translation()

    # ---- Batch signal handlers ----

    def _on_batch_progress(self, current: int, total: int, video_name: str):
        """Update batch progress label."""
        self.batch_progress_label.setText(
            f"📹 Batch: {current}/{total} — {video_name}"
        )
        # Reset progress tracker for each new video
        self.progress_tracker.start_pipeline()

    def _on_batch_finished(self, success_count: int, total: int):
        """Handle batch completion."""
        self._set_processing_state(False)
        all_ok = success_count == total
        self.progress_tracker.finish_pipeline(success=all_ok)
        self.loading_bar.finish(all_ok, f"Batch xong: {success_count}/{total}")

        # Mở nhanh thư mục chứa toàn bộ video batch vừa tạo.
        if success_count > 0 and self._output_path:
            self._add_result_card(self._output_path, is_folder=True)

        msg = (
            f"🏁 Batch hoàn tất!\n\n"
            f"✅ Thành công: {success_count}/{total}\n"
            f"❌ Lỗi: {total - success_count}/{total}\n\n"
            f"📂 Output: {self._output_path}"
        )
        QMessageBox.information(self, "Batch hoàn tất!", msg)
