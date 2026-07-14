"""
Settings Page - Application configuration: API key, defaults, and preferences.
"""

import os
import re
import json
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QLineEdit, QPlainTextEdit, QMessageBox, QScrollArea,
    QFrame
)
from PyQt6.QtCore import Qt

from gui.styles.theme import Colors, Fonts, success_button_style
from gui.widgets.config_card import ConfigCard, create_combo


# Config file path - stored next to the main.py
CONFIG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

# Người dùng có thể nhập nhiều API key theo cách nào tiện nhất: mỗi key một dòng,
# hoặc ngăn nhau bằng dấu phẩy / dấu cộng. Gemini key không chứa các ký tự này
# nên tách trên khoảng trắng, "," và "+" đều an toàn.
_KEY_SEP_RE = re.compile(r"[\s,+]+")


def parse_keys(raw: str) -> list:
    """Tách một chuỗi nhiều API key (xuống dòng / dấu phẩy / dấu +) thành list."""
    if not raw:
        return []
    return [k for k in _KEY_SEP_RE.split(raw.strip()) if k]


def load_config() -> dict:
    """Load app configuration from config.json."""
    defaults = {
        "gemini_api_key": "",
        "gemini_api_keys": "",
        "ausync_api_key": "",
        "default_model": "base",
        "default_voice": "",
        "default_style": "review",
        "default_engine": "gemini",
        "output_dir": "output",
    }
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            defaults.update(data)
        except Exception:
            pass

    # Also check .env for API key if not in config
    if not defaults["gemini_api_key"] and not defaults["gemini_api_keys"]:
        env_file = os.path.join(CONFIG_DIR, ".env")
        if os.path.exists(env_file):
            try:
                with open(env_file, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("GEMINI_API_KEYS="):
                            defaults["gemini_api_keys"] = line.split("=", 1)[1].strip()
                        elif line.startswith("GEMINI_API_KEY="):
                            defaults["gemini_api_key"] = line.split("=", 1)[1].strip()
            except Exception:
                pass

    return defaults


def save_config(config: dict):
    """Save app configuration to config.json."""
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error saving config: {e}")


class SettingsPage(QWidget):
    """
    Application settings page.
    Manages API keys, default values, and preferences.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()
        self._load_settings()

    def _setup_ui(self):
        """Build the settings page layout."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        # Page title
        title = QLabel("Cài Đặt")
        title.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: {Fonts.SIZE_XXL}px; "
            f"font-weight: 700; background: transparent; letter-spacing: -0.5px;"
        )
        layout.addWidget(title)

        subtitle = QLabel("Cấu hình ứng dụng và giá trị mặc định")
        subtitle.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"background: transparent;"
        )
        layout.addWidget(subtitle)

        # Scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 8, 0)
        scroll_layout.setSpacing(16)

        # ---- API Key Card ----
        self.api_card = ConfigCard(
            "🔑 Gemini API Keys",
            "Mỗi API key một dòng — app tự xoay vòng sang key kế tiếp khi một key hết quota"
        )

        api_row = QHBoxLayout()
        self.api_key_input = QPlainTextEdit()
        self.api_key_input.setPlaceholderText(
            "Mỗi key một dòng:\nkey1\nkey2\nkey3"
        )
        self.api_key_input.setMinimumWidth(300)
        self.api_key_input.setFixedHeight(96)

        self.test_key_btn = QPushButton("🧪 Test")
        self.test_key_btn.setFixedWidth(80)
        self.test_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_key_btn.clicked.connect(self._test_api_key)

        # Nút Test nằm trên cùng bên phải hộp nhập nhiều dòng.
        btn_col = QVBoxLayout()
        btn_col.addWidget(self.test_key_btn)
        btn_col.addStretch()
        btn_col_widget = QWidget()
        btn_col_widget.setLayout(btn_col)

        api_row.addWidget(self.api_key_input, stretch=1)
        api_row.addWidget(btn_col_widget)

        api_widget = QWidget()
        api_widget.setLayout(api_row)
        self.api_card.add_row("API Key(s):", api_widget)

        # API key status
        self.api_status = QLabel("")
        self.api_status.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_XS}px; "
            f"background: transparent; border: none;"
        )
        self.api_card.add_widget(self.api_status)

        # AusyncLab key — chỉ cần khi chọn engine giọng AusyncLab ở trang Lồng tiếng
        self.ausync_key_input = QLineEdit()
        self.ausync_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.ausync_key_input.setPlaceholderText("Lấy tại dashboard ausynclab.io → API Key")
        self.api_card.add_row("AusyncLab Key:", self.ausync_key_input)

        scroll_layout.addWidget(self.api_card)

        # ---- LLM Provider Keys Card ----
        self.llm_card = ConfigCard(
            "🌐 LLM Provider API Keys (Miễn phí)",
            "Thêm key để dùng chế độ Auto - tự động xoay vòng giữa các provider"
        )

        self.provider_inputs = {}
        providers_info = [
            ("groq", "Groq", "GROQ_API_KEY", "console.groq.com"),
            ("openrouter", "OpenRouter", "OPENROUTER_API_KEY", "openrouter.ai/keys"),
            ("cerebras", "Cerebras", "CEREBRAS_API_KEY", "cloud.cerebras.ai"),
            ("mistral", "Mistral", "MISTRAL_API_KEY", "console.mistral.ai"),
        ]

        for provider_id, label, env_var, url in providers_info:
            row = QHBoxLayout()
            inp = QLineEdit()
            inp.setPlaceholderText(f"Lấy tại {url}")
            inp.setEchoMode(QLineEdit.EchoMode.Password)
            row.addWidget(inp, stretch=1)

            widget = QWidget()
            widget.setLayout(row)
            self.llm_card.add_row(f"{label}:", widget)
            self.provider_inputs[provider_id] = (inp, env_var)

        self.llm_status = QLabel("")
        self.llm_status.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_XS}px; "
            f"background: transparent; border: none;"
        )
        self.llm_card.add_widget(self.llm_status)

        # Ẩn: Groq/OpenRouter/Cerebras/Mistral không còn chọn được ở "Engine dịch".
        # Widget vẫn dựng để code load/save settings không phải phân nhánh.
        scroll_layout.addWidget(self.llm_card)
        self.llm_card.hide()

        # ---- Defaults Card ----
        self.defaults_card = ConfigCard("📋 Giá trị mặc định", "Thiết lập mặc định cho pipeline")

        self.default_model_combo = create_combo(
            ["tiny", "base", "small", "medium", "large", "large-v2", "large-v3"],
            current=1
        )
        self.defaults_card.add_row("Model Whisper:", self.default_model_combo)

        self.default_engine_combo = create_combo([
            "✨ Gemini AI",
            "📋 File bản dịch (dịch bằng AI ngoài)",
        ], current=0)
        self.defaults_card.add_row("Engine dịch:", self.default_engine_combo)

        self.default_style_combo = create_combo(
            ["Review phim", "Thuyết minh", "Tự nhiên / Gen Z", "Sát nghĩa"],
            current=0
        )
        self.defaults_card.add_row("Phong cách:", self.default_style_combo)

        self.output_dir_input = QLineEdit()
        self.output_dir_input.setPlaceholderText("output")
        self.defaults_card.add_row("Thư mục output:", self.output_dir_input)

        scroll_layout.addWidget(self.defaults_card)

        # ---- Ollama Config Card ----
        self.ollama_card = ConfigCard(
            "🦙 Ollama (Local LLM)",
            "Chạy model AI trên máy của bạn - miễn phí, không cần API key"
        )

        self.ollama_url_input = QLineEdit()
        self.ollama_url_input.setPlaceholderText("http://localhost:11434/v1")
        self.ollama_card.add_row("Base URL:", self.ollama_url_input)

        self.ollama_model_input = QLineEdit()
        self.ollama_model_input.setPlaceholderText("qwen2.5:7b")
        self.ollama_card.add_row("Model:", self.ollama_model_input)

        # Ollama status
        self.ollama_status = QLabel("")
        self.ollama_status.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_XS}px; "
            f"background: transparent; border: none;"
        )
        self.ollama_card.add_widget(self.ollama_status)

        # Test Ollama button
        self.test_ollama_btn = QPushButton("🧪 Test Ollama")
        self.test_ollama_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_ollama_btn.setFixedHeight(36)
        self.test_ollama_btn.clicked.connect(self._test_ollama)
        self.ollama_card.add_widget(self.test_ollama_btn)

        # Ẩn: Ollama không còn chọn được ở "Engine dịch" (nó cũng là nguồn của
        # lỗi trôi ngôn ngữ trước đây). Widget vẫn dựng cho code load/save.
        scroll_layout.addWidget(self.ollama_card)
        self.ollama_card.hide()

        # ---- About Card ----
        about_card = ConfigCard("ℹ️ Thông tin", "Về ứng dụng VideoLongTieng")

        about_text = QLabel(
            "🎬 VideoLongTieng v2.0.0\n"
            "Công cụ lồng tiếng tự động sử dụng\n"
            "OpenAI Whisper + VieNeu-TTS + Gemini AI"
        )
        about_text.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"background: transparent; border: none; line-height: 1.6;"
        )
        about_card.add_widget(about_text)
        scroll_layout.addWidget(about_card)

        scroll_layout.addStretch()

        # ---- Save button ----
        self.save_btn = QPushButton("💾  Lưu cài đặt")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.setFixedHeight(46)
        self.save_btn.setStyleSheet(success_button_style())
        self.save_btn.clicked.connect(self._save_settings)
        scroll_layout.addWidget(self.save_btn)

        scroll_layout.addSpacing(20)

        scroll.setWidget(scroll_content)
        layout.addWidget(scroll, stretch=1)

    def _load_settings(self):
        """Load settings from config file and populate UI."""
        config = load_config()

        # Load Gemini keys: prefer multi-key, fallback to single key
        keys_str = config.get("gemini_api_keys", "")
        if not keys_str:
            single_key = config.get("gemini_api_key", "")
            if single_key:
                keys_str = single_key

        keys = parse_keys(keys_str)
        # Hiện mỗi key trên một dòng cho dễ đọc/sửa.
        self.api_key_input.setPlainText("\n".join(keys))

        # Set Gemini environment variables
        if keys:
            num_keys = len(keys)
            if num_keys > 1:
                os.environ["GEMINI_API_KEYS"] = ",".join(keys)
                os.environ["GEMINI_API_KEY"] = keys[0]
                self.api_status.setText(f"✅ {num_keys} Gemini key đã cấu hình (auto-rotation)")
            else:
                os.environ["GEMINI_API_KEY"] = keys[0]
                self.api_status.setText("✅ 1 Gemini key đã cấu hình")
            self.api_status.setStyleSheet(
                f"color: {Colors.SUCCESS}; font-size: {Fonts.SIZE_XS}px; "
                f"background: transparent; border: none;"
            )
        else:
            self.api_status.setText("💡 Tùy chọn - Chỉ cần nếu dùng engine Gemini")
            self.api_status.setStyleSheet(
                f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_XS}px; "
                f"background: transparent; border: none;"
            )

        # Load AusyncLab key
        ausync_key = config.get("ausync_api_key", "") or os.environ.get("AUSYNC_API_KEY", "")
        self.ausync_key_input.setText(ausync_key)
        if ausync_key:
            os.environ["AUSYNC_API_KEY"] = ausync_key

        # Load LLM provider keys
        active_providers = []
        for provider_id, (inp, env_var) in self.provider_inputs.items():
            saved_key = config.get(f"{provider_id}_api_key", "")
            if not saved_key:
                saved_key = os.environ.get(env_var, "")
            inp.setText(saved_key)
            if saved_key:
                os.environ[env_var] = saved_key
                active_providers.append(provider_id.capitalize())

        if active_providers:
            self.llm_status.setText(f"✅ {len(active_providers)} provider: {', '.join(active_providers)}")
            self.llm_status.setStyleSheet(
                f"color: {Colors.SUCCESS}; font-size: {Fonts.SIZE_XS}px; "
                f"background: transparent; border: none;"
            )
        else:
            self.llm_status.setText("💡 Thêm ít nhất 1 key để dùng chế độ Auto")
            self.llm_status.setStyleSheet(
                f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_XS}px; "
                f"background: transparent; border: none;"
            )

        model_idx = self.default_model_combo.findText(config.get("default_model", "base"))
        if model_idx >= 0:
            self.default_model_combo.setCurrentIndex(model_idx)

        # Engine đã gỡ (auto/ollama/google...) còn sót trong config cũ → về Gemini.
        engine = config.get("default_engine", "gemini")
        engine_map = {"gemini": 0, "manual": 1}
        self.default_engine_combo.setCurrentIndex(engine_map.get(engine, 0))

        # Load Ollama config
        ollama_url = config.get("ollama_base_url", "")
        ollama_model = config.get("ollama_model", "")
        self.ollama_url_input.setText(ollama_url)
        self.ollama_model_input.setText(ollama_model)

        # Set Ollama environment variables
        if ollama_url:
            os.environ["OLLAMA_BASE_URL"] = ollama_url
        if ollama_model:
            os.environ["OLLAMA_MODEL"] = ollama_model

        # Check if Ollama is running
        try:
            from video_long_tieng.engines import OllamaProvider
            base_url = ollama_url or None
            if OllamaProvider.is_ollama_running(base_url):
                model_name = ollama_model or "qwen2.5:7b"
                self.ollama_status.setText(f"✅ Ollama đang chạy (model: {model_name})")
                self.ollama_status.setStyleSheet(
                    f"color: {Colors.SUCCESS}; font-size: {Fonts.SIZE_XS}px; "
                    f"background: transparent; border: none;"
                )
            else:
                self.ollama_status.setText("💡 Ollama chưa chạy - khởi động bằng lệnh: ollama serve")
                self.ollama_status.setStyleSheet(
                    f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_XS}px; "
                    f"background: transparent; border: none;"
                )
        except Exception:
            self.ollama_status.setText("💡 Tải Ollama tại: ollama.com")
            self.ollama_status.setStyleSheet(
                f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_XS}px; "
                f"background: transparent; border: none;"
            )

        style_map = {"review": 0, "narration": 1, "casual": 2, "literal": 3}
        self.default_style_combo.setCurrentIndex(style_map.get(config.get("default_style", "review"), 0))

        self.output_dir_input.setText(config.get("output_dir", "output"))

    def _save_settings(self):
        """Save current settings to config file."""
        style_codes = ["review", "narration", "casual", "literal"]
        engine_codes = ["gemini", "manual"]
        engine = engine_codes[self.default_engine_combo.currentIndex()]

        keys = parse_keys(self.api_key_input.toPlainText())

        ausync_key = self.ausync_key_input.text().strip()

        # Bắt đầu từ config hiện có để không xóa mất các khóa do trang khác lưu
        # (vd visual_config / burn_subs ghi nhớ ở trang Lồng Tiếng).
        config = load_config()
        config.update({
            "gemini_api_keys": ",".join(keys) if len(keys) > 1 else "",
            "gemini_api_key": keys[0] if len(keys) == 1 else (keys[0] if keys else ""),
            "ausync_api_key": ausync_key,
            "default_model": self.default_model_combo.currentText(),
            "default_engine": engine,
            "default_style": style_codes[self.default_style_combo.currentIndex()],
            "output_dir": self.output_dir_input.text().strip() or "output",
        })

        if ausync_key:
            os.environ["AUSYNC_API_KEY"] = ausync_key
        elif "AUSYNC_API_KEY" in os.environ:
            del os.environ["AUSYNC_API_KEY"]

        # Save LLM provider keys
        active_providers = []
        for provider_id, (inp, env_var) in self.provider_inputs.items():
            key = inp.text().strip()
            config[f"{provider_id}_api_key"] = key
            if key:
                os.environ[env_var] = key
                active_providers.append(provider_id.capitalize())
            elif env_var in os.environ:
                del os.environ[env_var]

        # Save Ollama config
        ollama_url = self.ollama_url_input.text().strip()
        ollama_model = self.ollama_model_input.text().strip()
        config["ollama_base_url"] = ollama_url
        config["ollama_model"] = ollama_model

        # Update Ollama environment variables
        if ollama_url:
            os.environ["OLLAMA_BASE_URL"] = ollama_url
        elif "OLLAMA_BASE_URL" in os.environ:
            del os.environ["OLLAMA_BASE_URL"]
        if ollama_model:
            os.environ["OLLAMA_MODEL"] = ollama_model
        elif "OLLAMA_MODEL" in os.environ:
            del os.environ["OLLAMA_MODEL"]

        save_config(config)

        # Update Gemini environment variables
        if keys:
            if len(keys) > 1:
                os.environ["GEMINI_API_KEYS"] = ",".join(keys)
                os.environ["GEMINI_API_KEY"] = keys[0]
            else:
                os.environ["GEMINI_API_KEY"] = keys[0]
                if "GEMINI_API_KEYS" in os.environ:
                    del os.environ["GEMINI_API_KEYS"]
        else:
            for var in ("GEMINI_API_KEY", "GEMINI_API_KEYS"):
                if var in os.environ:
                    del os.environ[var]

        # Update LLM status
        if active_providers:
            self.llm_status.setText(f"✅ {len(active_providers)} provider lưu: {', '.join(active_providers)}")
            self.llm_status.setStyleSheet(
                f"color: {Colors.SUCCESS}; font-size: {Fonts.SIZE_XS}px; "
                f"background: transparent; border: none;"
            )

        QMessageBox.information(self, "Đã lưu", "✅ Cài đặt đã được lưu thành công!")

    def _test_api_key(self):
        """Test the Gemini API key(s) with a simple request."""
        keys = parse_keys(self.api_key_input.toPlainText())
        if not keys:
            QMessageBox.warning(self, "API Key trống", "Vui lòng nhập ít nhất 1 API key.")
            return

        self.test_key_btn.setEnabled(False)
        self.test_key_btn.setText("⏳")

        results = []
        try:
            from google import genai
            for i, key in enumerate(keys):
                try:
                    client = genai.Client(api_key=key)
                    response = client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents="Trả lời 'OK' bằng tiếng Việt.",
                        config={"temperature": 0.1},
                    )
                    if response and response.text:
                        results.append((i + 1, True, response.text.strip()[:30]))
                    else:
                        results.append((i + 1, False, "Empty response"))
                except Exception as e:
                    results.append((i + 1, False, str(e)[:80]))

            ok_count = sum(1 for _, ok, _ in results if ok)
            total = len(results)

            if ok_count == total:
                self.api_status.setText(f"✅ {ok_count}/{total} key hoạt động bình thường")
                self.api_status.setStyleSheet(
                    f"color: {Colors.SUCCESS}; font-size: {Fonts.SIZE_XS}px; "
                    f"background: transparent; border: none;"
                )
                QMessageBox.information(
                    self, "Thành công",
                    f"✅ Tất cả {total} key hoạt động!\n\n"
                    + "\n".join(f"Key {n}: ✅ {msg}" for n, ok, msg in results)
                )
            elif ok_count > 0:
                self.api_status.setText(f"⚠️ {ok_count}/{total} key hoạt động")
                self.api_status.setStyleSheet(
                    f"color: {Colors.WARNING}; font-size: {Fonts.SIZE_XS}px; "
                    f"background: transparent; border: none;"
                )
                detail = "\n".join(
                    f"Key {n}: {'✅' if ok else '❌'} {msg}" for n, ok, msg in results
                )
                QMessageBox.warning(self, "Một số key lỗi", f"{ok_count}/{total} key OK:\n\n{detail}")
            else:
                self.api_status.setText(f"❌ Tất cả {total} key không hợp lệ")
                self.api_status.setStyleSheet(
                    f"color: {Colors.ERROR}; font-size: {Fonts.SIZE_XS}px; "
                    f"background: transparent; border: none;"
                )
                detail = "\n".join(f"Key {n}: ❌ {msg}" for n, ok, msg in results)
                QMessageBox.critical(self, "Lỗi", f"❌ Không có key nào hoạt động:\n\n{detail}")
        except Exception as e:
            self.api_status.setText(f"❌ Lỗi: {str(e)[:80]}")
            self.api_status.setStyleSheet(
                f"color: {Colors.ERROR}; font-size: {Fonts.SIZE_XS}px; "
                f"background: transparent; border: none;"
            )
            QMessageBox.critical(self, "Lỗi", f"❌ Lỗi:\n{str(e)[:200]}")
        finally:
            self.test_key_btn.setEnabled(True)
            self.test_key_btn.setText("🧪 Test")

    def _test_ollama(self):
        """Test Ollama connection and list available models."""
        self.test_ollama_btn.setEnabled(False)
        self.test_ollama_btn.setText("⏳ Testing...")

        base_url = self.ollama_url_input.text().strip() or None
        model = self.ollama_model_input.text().strip() or "qwen2.5:7b"

        try:
            from video_long_tieng.engines import OllamaProvider

            if not OllamaProvider.is_ollama_running(base_url):
                self.ollama_status.setText("❌ Ollama không chạy")
                self.ollama_status.setStyleSheet(
                    f"color: {Colors.ERROR}; font-size: {Fonts.SIZE_XS}px; "
                    f"background: transparent; border: none;"
                )
                QMessageBox.warning(
                    self, "Ollama không chạy",
                    "❌ Không thể kết nối đến Ollama.\n\n"
                    "Vui lòng:\n"
                    "1. Cài Ollama tại: https://ollama.com\n"
                    "2. Chạy lệnh: ollama serve\n"
                    f"3. Pull model: ollama pull {model}"
                )
                return

            # Try a simple generation to verify model works
            from openai import OpenAI
            url = base_url or "http://localhost:11434/v1"
            client = OpenAI(api_key="ollama", base_url=url)

            try:
                response = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": "Trả lời ngắn gọn bằng tiếng Việt."},
                        {"role": "user", "content": "Nói 'Xin chào' bằng tiếng Việt."},
                    ],
                    temperature=0.1,
                )
                reply = response.choices[0].message.content.strip()[:50]

                # Also list available models
                ollama_provider = OllamaProvider()
                models = ollama_provider.list_models()
                models_str = ", ".join(models[:10]) if models else "không thể liệt kê"

                self.ollama_status.setText(f"✅ Ollama hoạt động - model: {model}")
                self.ollama_status.setStyleSheet(
                    f"color: {Colors.SUCCESS}; font-size: {Fonts.SIZE_XS}px; "
                    f"background: transparent; border: none;"
                )
                QMessageBox.information(
                    self, "Ollama hoạt động",
                    f"✅ Ollama kết nối thành công!\n\n"
                    f"Model: {model}\n"
                    f"Response: {reply}\n\n"
                    f"Các model có sẵn: {models_str}"
                )
            except Exception as e:
                error_msg = str(e)[:200]
                if "model" in error_msg.lower() and "not found" in error_msg.lower():
                    self.ollama_status.setText(f"❌ Model '{model}' chưa được pull")
                    self.ollama_status.setStyleSheet(
                        f"color: {Colors.ERROR}; font-size: {Fonts.SIZE_XS}px; "
                        f"background: transparent; border: none;"
                    )
                    QMessageBox.warning(
                        self, "Model chưa có",
                        f"❌ Model '{model}' chưa được tải.\n\n"
                        f"Chạy lệnh: ollama pull {model}"
                    )
                else:
                    self.ollama_status.setText(f"❌ Lỗi: {error_msg[:60]}")
                    self.ollama_status.setStyleSheet(
                        f"color: {Colors.ERROR}; font-size: {Fonts.SIZE_XS}px; "
                        f"background: transparent; border: none;"
                    )
                    QMessageBox.critical(self, "Lỗi Ollama", f"❌ Lỗi:\n{error_msg}")
        except ImportError as e:
            QMessageBox.critical(
                self, "Thiếu thư viện",
                f"❌ Thiếu thư viện cần thiết:\n{str(e)}\n\n"
                "Chạy: pip install openai"
            )
        except Exception as e:
            self.ollama_status.setText(f"❌ Lỗi: {str(e)[:60]}")
            self.ollama_status.setStyleSheet(
                f"color: {Colors.ERROR}; font-size: {Fonts.SIZE_XS}px; "
                f"background: transparent; border: none;"
            )
            QMessageBox.critical(self, "Lỗi", f"❌ Lỗi:\n{str(e)[:200]}")
        finally:
            self.test_ollama_btn.setEnabled(True)
            self.test_ollama_btn.setText("🧪 Test Ollama")
