"""
Translator module - Handles text translation.

Hai engine được phơi ra cho người dùng:
  1. Gemini AI: dịch chất lượng cao (cần API key), multi-key + multi-model rotation.
     Khi cạn sạch quota → ném TranslationQuotaExhausted để pipeline chuyển sang
     đường dịch thủ công, KHÔNG âm thầm hạ chất lượng bằng Google Translate.
  2. Manual: xuất prompt ra file, người dùng dán vào một AI bất kỳ, nạp lại bản dịch.

Các engine cũ (auto/ollama/groq/openrouter/cerebras/mistral/google) vẫn còn trong
code nhưng không còn được GUI/CLI chọn nữa.
"""

import os
import json
import re
import time
from typing import Optional, List, Dict, Any, Callable


class TranslationQuotaExhausted(RuntimeError):
    """
    Mọi API key × model của engine dịch đã cạn quota.

    Pipeline bắt lỗi này để xuất prompt dịch thủ công thay vì rơi xuống một
    engine chất lượng thấp hơn.
    """


# ============================================================
# Language-consistency guard (fix Ollama/LLM "language drift")
# ============================================================
#
# Local LLM (Ollama) hay bị "trôi ngôn ngữ": lúc trả tiếng Việt, lúc để nguyên
# tiếng Anh/Trung, hoặc chèn chữ Hán. Các hàm dưới đây phát hiện dòng dịch
# KHÔNG phải tiếng Việt để pipeline dịch lại / fallback Google Translate.

# Các hệ chữ chắc chắn KHÔNG phải tiếng Việt (Hán/Nhật/Hàn/Cyrillic/Ả Rập/Thái...)
_NON_LATIN_SCRIPT_RE = re.compile(
    r"[一-鿿぀-ヿ가-힯"   # CJK, Hiragana/Katakana, Hangul
    r"Ѐ-ӿ؀-ۿ฀-๿"     # Cyrillic, Arabic, Thai
    r"ऀ-ॿ]"                               # Devanagari
)

# Ký tự đặc trưng tiếng Việt (nguyên âm có dấu + ăâđêôơư). Câu tiếng Việt thực
# tế gần như luôn chứa ít nhất vài ký tự loại này.
_VI_DIACRITICS_RE = re.compile(
    r"[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệ"
    r"ìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ"
    r"ĂÂĐÊÔƠƯÀÁẢÃẠẰẮẲẴẶẦẤẨẪẬÈÉẺẼẸỀẾỂỄỆ"
    r"ÌÍỈĨỊÒÓỎÕỌỒỐỔỖỘỜỚỞỠỢÙÚỦŨỤỪỨỬỮỰỲÝỶỸỴ]"
)

_WORD_RE = re.compile(r"[^\W\d_]{2,}", re.UNICODE)


def looks_non_vietnamese(text: str) -> bool:
    """
    Đoán xem một dòng dịch có bị "trôi ngôn ngữ" (không phải tiếng Việt) không.

    Trả True khi dòng nên được dịch lại. Heuristic thận trọng để tránh báo nhầm
    các dòng ngắn / tên riêng hợp lệ:

    1. Có ký tự thuộc hệ chữ ngoài Latin (Hán, Kana, Hangul, ...) → chắc chắn sai.
    2. Câu tương đối dài (>= 5 từ) mà KHÔNG có một dấu tiếng Việt nào → gần như
       chắc chắn là tiếng Anh/tiếng gốc chưa dịch.
    """
    if not text or not text.strip():
        return False

    if _NON_LATIN_SCRIPT_RE.search(text):
        return True

    if _VI_DIACRITICS_RE.search(text):
        return False  # có dấu tiếng Việt → coi như hợp lệ

    # Không có dấu tiếng Việt: chỉ nghi ngờ khi câu đủ dài (tránh tên riêng,
    # câu cảm thán ngắn kiểu "OK", "Amen" vốn có thể không dấu).
    words = _WORD_RE.findall(text)
    return len(words) >= 5


# ============================================================
# Translation Styles / Prompts
# ============================================================

# Map language codes to readable names for prompts
LANG_NAMES = {
    "zh": "tiếng Trung", "zh-cn": "tiếng Trung", "zh-tw": "tiếng Trung",
    "en": "tiếng Anh", "ja": "tiếng Nhật", "ko": "tiếng Hàn",
    "fr": "tiếng Pháp", "de": "tiếng Đức", "es": "tiếng Tây Ban Nha",
    "it": "tiếng Ý", "pt": "tiếng Bồ Đào Nha", "ru": "tiếng Nga",
    "th": "tiếng Thái", "id": "tiếng Indonesia", "ms": "tiếng Mã Lai",
    "ar": "tiếng Ả Rập", "hi": "tiếng Hindi", "tr": "tiếng Thổ Nhĩ Kỳ",
    "nl": "tiếng Hà Lan", "pl": "tiếng Ba Lan", "sv": "tiếng Thụy Điển",
    "vi": "tiếng Việt",
}

LANG_NAMES_EN = {
    "zh": "Chinese", "zh-cn": "Chinese", "zh-tw": "Chinese",
    "en": "English", "ja": "Japanese", "ko": "Korean",
    "fr": "French", "de": "German", "es": "Spanish",
    "it": "Italian", "pt": "Portuguese", "ru": "Russian",
    "th": "Thai", "id": "Indonesian", "ms": "Malay",
    "ar": "Arabic", "hi": "Hindi", "tr": "Turkish",
    "nl": "Dutch", "pl": "Polish", "sv": "Swedish",
    "vi": "Vietnamese",
}


TRANSLATION_STYLES = {
    "review": {
        "name": "Review phim",
        "description": "Phong cách kể chuyện review phim YouTube, tự nhiên, hấp dẫn",
        "system_prompt": """Bạn là một biên dịch viên chuyên nghiệp cho kênh review phim YouTube tiếng Việt.

NHIỆM VỤ: Dịch lời thoại/narration sang tiếng Việt sao cho:
- Nghe TỰ NHIÊN như người Việt đang kể chuyện, KHÔNG dịch máy móc word-by-word
- Kết quả PHẢI là tiếng Việt thuần túy, TUYỆT ĐỐI KHÔNG giữ nguyên câu gốc
- Dùng ngôn ngữ đời thường, gần gũi, dễ hiểu
- Giữ được cảm xúc, kịch tính của câu gốc
- Có thể thêm từ đệm tự nhiên (kiểu "thì", "mà", "à", "nè") khi phù hợp
- Tên riêng giữ nguyên tiếng gốc
- Giữ độ dài tương đương câu gốc (quan trọng cho đồng bộ audio)

VÍ DỤ phong cách:
- "He was shocked" → "Anh ta sốc nặng luôn"
- "She realized the truth" → "Cô ấy chợt nhận ra sự thật"  
- "Nobody expected this" → "Không ai ngờ được chuyện này"
- "The monster appeared" → "Con quái vật xuất hiện"
""",
    },
    "narration": {
        "name": "Thuyết minh",
        "description": "Phong cách thuyết minh phim truyền hình, trang trọng hơn",
        "system_prompt": """Bạn là biên dịch viên thuyết minh phim chuyên nghiệp cho đài truyền hình Việt Nam.

NHIỆM VỤ: Dịch lời thoại sang tiếng Việt theo phong cách thuyết minh:
- Giọng kể chuyện mạch lạc, rõ ràng
- Kết quả PHẢI là tiếng Việt thuần túy, TUYỆT ĐỐI KHÔNG giữ nguyên câu gốc
- Ngôn ngữ văn vẻ hơn đời thường nhưng vẫn dễ hiểu
- Giữ đúng ý nghĩa và cảm xúc của câu gốc
- Tên riêng giữ nguyên tiếng gốc
- Giữ độ dài tương đương câu gốc (quan trọng cho đồng bộ audio)

VÍ DỤ phong cách:
- "He was shocked" → "Anh ta vô cùng sửng sốt"
- "She realized the truth" → "Cô ấy đã nhận ra sự thật"
- "Nobody expected this" → "Không một ai lường trước được điều này"
""",
    },
    "casual": {
        "name": "Tự nhiên / Gen Z",
        "description": "Phong cách trẻ trung, Gen Z, dùng cho content giải trí",
        "system_prompt": """Bạn là một creator content tiếng Việt trẻ trung, năng động.

NHIỆM VỤ: Dịch lời thoại sang tiếng Việt theo phong cách:
- Cực kỳ TỰ NHIÊN, như đang nói chuyện với bạn bè
- Kết quả PHẢI là tiếng Việt thuần túy, TUYỆT ĐỐI KHÔNG giữ nguyên câu gốc
- Có thể dùng tiếng lóng phổ biến nhưng không quá sến
- Giữ năng lượng và vibe của câu gốc
- Tên riêng giữ nguyên
- Giữ độ dài tương đương câu gốc

VÍ DỤ phong cách:
- "He was shocked" → "Ông anh đứng hình luôn"
- "She realized the truth" → "Chị gái vỡ lẽ ra rồi"
- "Nobody expected this" → "Cú twist này ai mà đoán được"
- "This is insane" → "Điên thật sự luôn"
""",
    },
    "literal": {
        "name": "Sát nghĩa",
        "description": "Dịch sát nghĩa gốc, phù hợp phim tài liệu, giáo dục",
        "system_prompt": """Bạn là biên dịch viên chuyên nghiệp, dịch chính xác và sát nghĩa.

NHIỆM VỤ: Dịch sang tiếng Việt:
- Dịch chính xác, sát nghĩa gốc
- Kết quả PHẢI là tiếng Việt thuần túy, TUYỆT ĐỐI KHÔNG giữ nguyên câu gốc
- Ngôn ngữ trang trọng, rõ ràng
- Không thêm bớt ý
- Tên riêng giữ nguyên
- Giữ độ dài tương đương câu gốc
""",
    },
}

# English prompts for Ollama/local models to prevent Vietnamese/Chinese confusion
OLLAMA_TRANSLATION_STYLES = {
    "review": {
        "name": "Review (YouTube)",
        "description": "YouTube movie review style, natural storytelling",
        "system_prompt": """You are a professional translator for a Vietnamese YouTube movie review channel.

TASK: Translate dialogue/narration into Vietnamese so that:
- It sounds NATURAL, as if a Vietnamese person is telling the story — NOT word-by-word machine translation
- The result MUST be in pure Vietnamese. NEVER keep the original language text as-is
- Use everyday, accessible, easy-to-understand Vietnamese language
- Preserve the emotion and drama of the original
- You may add natural filler words ("thì", "mà", "à", "nè") where appropriate
- Keep proper nouns in the original language
- Keep similar length to the original (important for audio sync)
""",
    },
    "narration": {
        "name": "Narration (TV)",
        "description": "TV narration style, more formal",
        "system_prompt": """You are a professional TV narration translator for Vietnamese television.

TASK: Translate dialogue into Vietnamese in narration style:
- Clear, coherent storytelling voice
- The result MUST be in pure Vietnamese. NEVER keep the original language text as-is
- More literary than everyday language but still accessible
- Preserve the meaning and emotion of the original
- Keep proper nouns in the original language
- Keep similar length to the original (important for audio sync)
""",
    },
    "casual": {
        "name": "Casual (Gen Z)",
        "description": "Youthful Gen Z style for entertainment content",
        "system_prompt": """You are a young, energetic Vietnamese content creator.

TASK: Translate dialogue into Vietnamese in a casual style:
- Extremely NATURAL, like talking to friends
- The result MUST be in pure Vietnamese. NEVER keep the original language text as-is
- May use popular slang but not cringy
- Preserve the energy and vibe of the original
- Keep proper nouns in the original language
- Keep similar length to the original
""",
    },
    "literal": {
        "name": "Literal",
        "description": "Accurate literal translation for documentaries",
        "system_prompt": """You are a professional translator who translates accurately and literally.

TASK: Translate into Vietnamese:
- Translate accurately, close to the original meaning
- The result MUST be in pure Vietnamese. NEVER keep the original language text as-is
- Use formal, clear language
- Do not add or remove meaning
- Keep proper nouns in the original language
- Keep similar length to the original
""",
    },
}


class Translator:
    """
    Translate text between languages.

    Supports multiple engines:
    - 'auto': Auto-rotate through all available free LLM providers
    - 'ollama': Local LLM via Ollama (no API key needed)
    - 'gemini': Google Gemini AI with multi-key rotation
    - 'groq', 'openrouter', 'cerebras', 'mistral': Specific LLM provider
    - 'google': Google Translate (basic, always available)
    """

    # Cooldown period (seconds) before retrying an exhausted key
    KEY_COOLDOWN = 65

    # Số vòng chờ cooldown tối đa khi mọi key × model đều cạn, trước khi ném
    # TranslationQuotaExhausted. Đủ để nuốt lỗi 429 giới hạn-theo-phút, nhưng
    # không treo mãi khi quota theo NGÀY đã hết.
    MAX_COOLDOWN_ROUNDS = 2

    # Tên file prompt dịch thủ công, ghi vào work_dir của mỗi video
    MANUAL_PROMPT_FILENAME = "translate_prompt.txt"

    # Chuỗi model Gemini free-tier dùng làm dự phòng cho nhau. Mỗi model có hạn
    # mức miễn phí RIÊNG, nên khi model đầu hết quota (trên mọi key) ta chuyển
    # sang model kế để "vắt" thêm lượt dịch free thay vì rơi ngay về Google.
    # Xếp theo chất lượng giảm dần nhưng vẫn tương đương (chỉ tụt nhẹ ở *-lite
    # cuối chuỗi). Ghi đè bằng biến môi trường GEMINI_MODELS (phân cách dấu phẩy).
    DEFAULT_GEMINI_MODELS = [
        "gemini-2.5-flash",
        "gemini-3-flash-preview",
        "gemini-2.5-flash-lite",
        "gemini-3.1-flash-lite",
    ]

    # Engines that use the LLM provider router
    LLM_ENGINES = {"auto", "ollama", "groq", "openrouter", "cerebras", "mistral"}

    # Tốc độ đọc thực tế của VieNeu-TTS (~3 âm tiết/giây, đo từ log auto-fit)
    # và mức ép tốc độ còn nghe tự nhiên. Hai hằng này quyết định "ngân sách
    # âm tiết" cho mỗi câu dịch: nếu bản dịch dài hơn mức TTS đọc kịp trong
    # slot timestamp thì giọng lồng bị đẩy lùi dồn dần, lệch với video.
    TTS_SYLLABLES_PER_SEC = 3.2
    FIT_HEADROOM = 1.15

    # [N] index markers used in batch translation prompts/responses
    _BATCH_MARKER_RE = re.compile(r"\[\s*(\d+)\s*\]")
    # Leading "[N]", "N.", "N)" remnants (optionally wrapped in markdown *_)
    _NUM_PREFIX_RE = re.compile(r"^\s*(?:[*_]+\s*)?(?:\[\s*\d+\s*\]|\d+[.)])\s*[:.\-–—]?\s*")
    # Ghi chú ngân sách "(tối đa N âm tiết)" lỡ bị model chép vào bản dịch
    _BUDGET_NOTE_RE = re.compile(r"\(\s*tối đa\s+\d+\s+âm tiết\s*\)", re.IGNORECASE)

    @classmethod
    def clean_translation_text(cls, text: str) -> str:
        """
        Strip numbering artifacts the LLM may leave in a translation.

        Removes leading "[N]" / "N." / "N)" prefixes (repeatedly, so
        "[1] [1] câu" is fully cleaned), any stray "[N]" markers left
        mid-text when the model merged several numbered lines into one,
        and markdown emphasis wrappers. This text goes straight to TTS
        and subtitles, so any leftover marker would literally be READ ALOUD.
        """
        if not text:
            return text
        prev = None
        while prev != text:
            prev = text
            text = cls._NUM_PREFIX_RE.sub("", text)
        # Stray [N] markers mid-text (merged numbered lines)
        text = cls._BATCH_MARKER_RE.sub(" ", text)
        # Ghi chú ngân sách âm tiết lỡ bị chép theo — phải xóa kẻo bị đọc to
        text = cls._BUDGET_NOTE_RE.sub(" ", text)
        text = text.strip().strip("*_")
        return " ".join(text.split())

    @classmethod
    def _parse_batch_response(cls, result_text: str, count: int) -> Dict[int, str]:
        """
        Parse a batch translation response into {index: translation}.

        Splits on the "[N]" markers themselves instead of assuming one
        line per translation — robust when the model merges several
        segments onto one line, adds markdown ("**[0]**"), or wraps a
        translation across multiple lines.
        """
        translations: Dict[int, str] = {}
        matches = list(cls._BATCH_MARKER_RE.finditer(result_text))
        for j, m in enumerate(matches):
            idx = int(m.group(1))
            if not (0 <= idx < count):
                continue
            end = matches[j + 1].start() if j + 1 < len(matches) else len(result_text)
            chunk = cls.clean_translation_text(result_text[m.end():end])
            chunk = chunk.lstrip(":.-–— \t").strip()
            if chunk:
                translations[idx] = chunk
        return translations

    def __init__(
        self,
        source_lang: str = "auto",
        target_lang: str = "vi",
        engine: str = "auto",
        style: str = "review",
        api_key: Optional[str] = None,
        api_keys: Optional[List[str]] = None,
        model: str = "gemini-2.5-flash",
        fallback_to_google: bool = True,
    ):
        """
        Initialize translator.

        Args:
            source_lang: Source language code ('auto' for auto-detect)
            target_lang: Target language code (default: 'vi')
            engine: Translation engine:
                - 'auto': Auto-rotate all available free LLM providers
                - 'ollama': Local LLM via Ollama (no API key)
                - 'gemini': Google Gemini AI (multi-key rotation)
                - 'groq': Groq (Llama 3.3 70B)
                - 'openrouter': OpenRouter (free models)
                - 'cerebras': Cerebras (Llama/Qwen)
                - 'mistral': Mistral (Mistral Small)
                - 'google': Google Translate (basic)
            style: Translation style - 'review', 'narration', 'casual', 'literal'
            api_key: Single Gemini API key (for engine='gemini').
            api_keys: List of Gemini API keys for rotation.
            model: Gemini model name (default: gemini-2.5-flash)
            fallback_to_google: If True, fall back to Google Translate when all
                                LLM providers are exhausted (default: True)
        """
        self.source_lang = source_lang
        self._detected_lang: Optional[str] = None  # Set by pipeline after Whisper detection
        self.target_lang = target_lang
        self.engine = engine
        self.style = style
        self.model = model
        # Chuỗi model Gemini để xoay tua khi hết quota (model đã chọn đứng đầu).
        self._gemini_models = self._build_model_chain(model)
        self._current_model_index = 0
        self.fallback_to_google = fallback_to_google
        self._provider_router = None

        # Multi-key rotation state (Gemini only)
        self._gemini_clients: Dict[int, Any] = {}
        self._api_keys: List[str] = []
        self._current_key_index: int = 0
        self._exhausted_keys: Dict[int, float] = {}

        if engine in self.LLM_ENGINES:
            self._init_llm_router(engine)
        elif engine == "gemini":
            self._api_keys = self._resolve_api_keys(api_key, api_keys)
            if not self._api_keys:
                if not fallback_to_google:
                    raise TranslationQuotaExhausted(
                        "Không tìm thấy GEMINI_API_KEY. Hãy thêm key trong Cài đặt, "
                        "hoặc chọn engine 'File bản dịch' để dịch thủ công."
                    )
                print("⚠️ Không tìm thấy GEMINI_API_KEY. Chuyển sang Google Translate.")
                self.engine = "google"
            else:
                key_count = len(self._api_keys)
                if key_count > 1:
                    masked = [k[:8] + "..." for k in self._api_keys]
                    print(f"🔑 Đã tải {key_count} Gemini API key: {masked}")
                else:
                    print(f"🔑 Sử dụng 1 Gemini API key")

    def _init_llm_router(self, engine: str):
        """Initialize the LLM provider router for auto, ollama, or specific engine."""
        from video_long_tieng.engines import (
            build_provider_router, build_ollama_router, PROVIDERS,
            ProviderRouter, LLMProvider, OllamaProvider
        )

        if engine == "ollama":
            # Ollama mode: local LLM, no API key needed
            base_url = os.environ.get("OLLAMA_BASE_URL")
            model = os.environ.get("OLLAMA_MODEL")
            if not OllamaProvider.is_ollama_running(base_url):
                print("\u26a0\ufe0f Ollama kh\u00f4ng ch\u1ea1y. Vui l\u00f2ng kh\u1edfi \u0111\u1ed9ng Ollama tr\u01b0\u1edbc.")
                if self.fallback_to_google:
                    print("\u26a0\ufe0f Chuy\u1ec3n sang Google Translate.")
                    self.engine = "google"
                    return
            self._provider_router = build_ollama_router(
                base_url=base_url,
                model=model,
                fallback_to_google=self.fallback_to_google,
            )
        elif engine == "auto":
            # Auto mode: detect all available providers
            self._provider_router = build_provider_router(
                fallback_to_google=self.fallback_to_google
            )
            if not self._provider_router.has_providers:
                print("⚠️ Không tìm thấy API key nào. Chuyển sang Google Translate.")
                self.engine = "google"
        else:
            # Specific provider
            config = PROVIDERS.get(engine)
            if config is None:
                print(f"⚠️ Engine '{engine}' không hợp lệ. Chuyển sang Google Translate.")
                self.engine = "google"
                return

            key = os.environ.get(config.env_key, "")
            if not key:
                print(f"⚠️ Không tìm thấy {config.env_key}. Chuyển sang Google Translate.")
                self.engine = "google"
                return

            self._provider_router = ProviderRouter(
                fallback_to_google=self.fallback_to_google
            )
            self._provider_router.add_provider(config, key)
            masked = key[:8] + "..."
            print(f"✅ {config.name} ({config.model}) — key: {masked}")

    @staticmethod
    def _resolve_api_keys(
        api_key: Optional[str], api_keys: Optional[List[str]]
    ) -> List[str]:
        """
        Resolve API keys from arguments and environment variables.

        Priority:
        1. api_keys argument (list)
        2. GEMINI_API_KEYS env var (comma-separated)
        3. api_key argument (single)
        4. GEMINI_API_KEY or GOOGLE_API_KEY env var (single)

        Returns:
            Deduplicated list of valid API keys
        """
        keys: List[str] = []

        # From explicit list argument
        if api_keys:
            keys.extend(api_keys)

        # From GEMINI_API_KEYS env var (comma-separated)
        env_keys = os.environ.get("GEMINI_API_KEYS", "")
        if env_keys:
            keys.extend(k.strip() for k in env_keys.split(",") if k.strip())

        # From single key argument
        if api_key:
            keys.append(api_key)

        # From single env vars
        for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            val = os.environ.get(var, "")
            if val:
                keys.append(val)

        # Deduplicate while preserving order
        seen = set()
        unique = []
        for k in keys:
            if k and k not in seen:
                seen.add(k)
                unique.append(k)
        return unique

    def _get_gemini_client(self, key_index: int):
        """Lazy-load and cache a Gemini client for the given key index."""
        if key_index not in self._gemini_clients:
            from google import genai
            self._gemini_clients[key_index] = genai.Client(
                api_key=self._api_keys[key_index]
            )
        return self._gemini_clients[key_index]

    @property
    def gemini_client(self):
        """Get the Gemini client for the current active key."""
        return self._get_gemini_client(self._current_key_index)

    def _get_available_key_index(self) -> Optional[int]:
        """
        Find the next available (non-exhausted) key index.

        Keys that have cooled down (past KEY_COOLDOWN) are considered
        available again.

        Returns:
            Key index or None if all keys are exhausted
        """
        now = time.time()
        num_keys = len(self._api_keys)

        # First: try keys starting from current index
        for offset in range(num_keys):
            idx = (self._current_key_index + offset) % num_keys
            if idx not in self._exhausted_keys:
                return idx
            # Check if cooldown has passed
            if now - self._exhausted_keys[idx] >= self.KEY_COOLDOWN:
                del self._exhausted_keys[idx]
                # Clear cached client so it's fresh
                self._gemini_clients.pop(idx, None)
                return idx

        return None

    @classmethod
    def _build_model_chain(cls, primary: str) -> List[str]:
        """
        Thứ tự các model Gemini sẽ thử lần lượt khi model trước hết quota.

        Model đã chọn (``primary``) luôn đứng đầu để giữ đúng chất lượng baseline,
        rồi tới các model free-tier còn lại. Có thể ghi đè toàn bộ danh sách bằng
        biến môi trường ``GEMINI_MODELS`` (phân cách bằng dấu phẩy).
        """
        env = os.environ.get("GEMINI_MODELS", "")
        if env.strip():
            chain = [m.strip() for m in env.split(",") if m.strip()]
        else:
            chain = list(cls.DEFAULT_GEMINI_MODELS)

        # primary đứng đầu, phần còn lại theo sau, khử trùng lặp giữ thứ tự.
        seen, ordered = set(), []
        for m in [primary] + chain:
            if m and m not in seen:
                seen.add(m)
                ordered.append(m)
        return ordered

    def _advance_gemini_model(self) -> bool:
        """
        Chuyển sang model Gemini kế tiếp trong chuỗi khi model hiện tại đã hết
        quota trên MỌI key. Vì mỗi model có hạn mức free riêng, đây là cách lấy
        thêm lượt dịch miễn phí trước khi phải fallback Google Translate.

        Trả ``False`` nếu đang ở model cuối chuỗi (không còn gì để thử).
        """
        if self._current_model_index + 1 >= len(self._gemini_models):
            return False
        self._current_model_index += 1
        self.model = self._gemini_models[self._current_model_index]
        # Model mới có quota riêng → cho tất cả key thử lại từ đầu.
        self._exhausted_keys.clear()
        self._gemini_clients.clear()
        print(f"🔀 Đổi model dịch sang '{self.model}' (model trước hết quota trên mọi key)")
        return True

    def _reset_gemini_model(self) -> None:
        """Về lại model đầu chuỗi (chất lượng tốt nhất) — dùng sau khi chờ quota reset."""
        self._current_model_index = 0
        self.model = self._gemini_models[0]

    def _mark_key_exhausted(self, key_index: int) -> Optional[int]:
        """
        Mark a key as exhausted and try to switch to the next available key.

        Returns:
            Next available key index, or None if all exhausted
        """
        self._exhausted_keys[key_index] = time.time()
        masked = self._api_keys[key_index][:8] + "..."
        print(f"🔄 Key {key_index + 1} ({masked}) hết quota, chuyển key...")

        # Find next available
        next_idx = self._get_available_key_index()
        if next_idx is not None:
            self._current_key_index = next_idx
            masked_next = self._api_keys[next_idx][:8] + "..."
            print(f"✅ Chuyển sang key {next_idx + 1} ({masked_next})")
        return next_idx

    @staticmethod
    def _parse_retry_after(error_str: str) -> float:
        """
        Parse retry-after duration from Gemini API error message.

        Looks for patterns like 'retry in 44.55s' or 'retry after 60s'.
        Returns parsed seconds or 0 if not found.
        """
        match = re.search(r'retry\s+(?:in|after)\s+([\d.]+)s', error_str, re.IGNORECASE)
        if match:
            return float(match.group(1))
        return 0

    def _call_gemini_with_retry(
        self,
        prompt: str,
        system_prompt: str,
        max_retries: int = 3,
        progress_callback: Optional[Callable[[str], None]] = None,
    ):
        """
        Call Gemini API with multi-key rotation and retry.

        Strategy:
        1. Try current key
        2. On quota error (429/503) → rotate to next key immediately
        3. If all keys exhausted → next model in chain; then wait for cooldown
        4. Non-quota errors still use exponential backoff

        Args:
            prompt: The translation prompt
            system_prompt: System instruction
            max_retries: Max retries per key before rotating (default 3)
            progress_callback: Optional callback to report retry status (for GUI)

        Returns:
            Gemini API response, or None when every key × model is exhausted and
            ``fallback_to_google`` is set.

        Raises:
            TranslationQuotaExhausted: every key × model is exhausted, waiting out
                MAX_COOLDOWN_ROUNDS cooldowns did not help, and fallback is off.
        """
        base_delays = [5, 15, 30]  # Shorter backoff since we rotate keys
        last_error = None
        total_keys = len(self._api_keys)
        keys_tried_this_round = 0
        cooldown_rounds = 0

        while True:
            # Ensure we have an available key
            available_idx = self._get_available_key_index()
            if available_idx is None:
                # Hết key cho model hiện tại → thử model kế trong chuỗi (quota
                # free của mỗi model là riêng) trước khi bỏ cuộc.
                if self._advance_gemini_model():
                    msg = f"🔀 Chuyển sang model '{self.model}' (quota model trước đã cạn)"
                    if progress_callback:
                        progress_callback(msg)
                    continue

                # Đã thử hết mọi model trong chuỗi.
                if self.fallback_to_google:
                    msg = (
                        f"⚠️ Tất cả {total_keys} key × {len(self._gemini_models)} model "
                        f"Gemini đã hết quota. Tự động dùng Google Translate cho đoạn này."
                    )
                    print(msg)
                    if progress_callback:
                        progress_callback(msg)
                    return None  # Signal caller to use Google Translate

                # Không fallback: chờ key nguội rồi thử lại — nhưng CÓ GIỚI HẠN.
                # Lỗi 429 theo phút sẽ tự khỏi sau một vòng cooldown; quota cạn
                # theo NGÀY thì chờ bao lâu cũng vô ích, nên sau MAX_COOLDOWN_ROUNDS
                # ta bỏ cuộc và báo lên để pipeline chuyển sang dịch thủ công.
                if cooldown_rounds >= self.MAX_COOLDOWN_ROUNDS:
                    raise TranslationQuotaExhausted(
                        f"Đã cạn quota trên toàn bộ {total_keys} Gemini key × "
                        f"{len(self._gemini_models)} model, và chờ "
                        f"{self.MAX_COOLDOWN_ROUNDS} vòng cooldown vẫn không được cấp lại."
                    )

                cooldown_rounds += 1
                # Wait for the earliest key to cool down
                earliest_exhaust = min(self._exhausted_keys.values())
                wait_time = self.KEY_COOLDOWN - (time.time() - earliest_exhaust) + 2
                if wait_time > 0:
                    msg = (
                        f"⏳ Tất cả key × model hết quota. Chờ {wait_time:.0f}s để reset "
                        f"(vòng {cooldown_rounds}/{self.MAX_COOLDOWN_ROUNDS})..."
                    )
                    print(msg)
                    if progress_callback:
                        progress_callback(msg)
                    time.sleep(wait_time)
                # Chờ xong: về model tốt nhất, xóa trạng thái, thử lại từ đầu.
                self._reset_gemini_model()
                self._exhausted_keys.clear()
                self._gemini_clients.clear()
                continue

            self._current_key_index = available_idx

            # Try this key with retries
            for attempt in range(max_retries + 1):
                try:
                    client = self._get_gemini_client(self._current_key_index)
                    response = client.models.generate_content(
                        model=self.model,
                        contents=prompt,
                        config={
                            "system_instruction": system_prompt,
                            "temperature": 0.7,
                        }
                    )
                    return response
                except Exception as e:
                    last_error = e
                    error_str = str(e)
                    is_quota_error = (
                        "429" in error_str
                        or "RESOURCE_EXHAUSTED" in error_str
                    )
                    is_server_error = (
                        "503" in error_str
                        or "UNAVAILABLE" in error_str
                    )
                    # Model không tồn tại/không hỗ trợ (ID sai trong chuỗi, model
                    # bị ngừng, hoặc key không có quyền dùng model đó).
                    is_model_error = (
                        "404" in error_str
                        or "NOT_FOUND" in error_str
                        or "not found" in error_str.lower()
                        or "is not supported" in error_str.lower()
                        or "does not exist" in error_str.lower()
                    )

                    if is_model_error:
                        # Bỏ qua model hỏng, thử model kế; hết model thì fallback.
                        print(f"⚠️ Model '{self.model}' không dùng được: {error_str[:80]}")
                        if self._advance_gemini_model():
                            break  # outer while sẽ chạy lại với model mới
                        if self.fallback_to_google:
                            return None
                        raise last_error

                    if is_quota_error:
                        # Rotate to next key immediately (no wait)
                        key_label = f"key {self._current_key_index + 1}/{total_keys}"
                        msg = f"🔄 {key_label} hết quota, chuyển key..."
                        print(msg)
                        if progress_callback:
                            progress_callback(msg)

                        next_idx = self._mark_key_exhausted(self._current_key_index)
                        keys_tried_this_round += 1
                        break  # Break retry loop, outer while will find next key

                    elif is_server_error and attempt < max_retries:
                        # Server error: short retry with same key
                        api_delay = self._parse_retry_after(error_str)
                        fallback_delay = base_delays[min(attempt, len(base_delays) - 1)]
                        delay = max(api_delay + 2, fallback_delay)

                        msg = (
                            f"⚠️ Gemini server lỗi tạm (key {self._current_key_index + 1}), "
                            f"thử lại sau {delay:.0f}s... "
                            f"(lần {attempt + 1}/{max_retries})"
                        )
                        print(msg)
                        if progress_callback:
                            progress_callback(msg)
                        time.sleep(delay)

                    elif attempt == max_retries:
                        # Exhausted retries for this key on server errors
                        if is_server_error and total_keys > 1:
                            self._mark_key_exhausted(self._current_key_index)
                            break  # Try next key
                        else:
                            raise last_error
                    else:
                        # Non-retryable error
                        raise last_error
            else:
                # Retry loop completed without break — shouldn't happen but safety
                continue

    @classmethod
    def _syllable_budget(cls, segment: Dict[str, Any]) -> Optional[int]:
        """
        Số âm tiết tối đa bản dịch của segment này nên có, tính từ thời lượng.

        None khi segment không có timestamp (dịch text rời) — không áp giới hạn.
        """
        start, end = segment.get("start"), segment.get("end")
        if start is None or end is None:
            return None
        duration = float(end) - float(start)
        if duration <= 0:
            return None
        return max(4, round(duration * cls.TTS_SYLLABLES_PER_SEC * cls.FIT_HEADROOM))

    @classmethod
    def _build_numbered_lines(cls, segments: List[Dict[str, Any]]) -> str:
        """
        Ghép các segment thành danh sách đánh số cho prompt dịch batch, kèm
        ngân sách âm tiết ``(tối đa N âm tiết)`` khi segment có timestamp.
        """
        lines = []
        for i, seg in enumerate(segments):
            text = seg["text"].strip()
            if not text:
                continue
            budget = cls._syllable_budget(seg)
            if budget:
                lines.append(f"[{i}] (tối đa {budget} âm tiết) {text}")
            else:
                lines.append(f"[{i}] {text}")
        return "\n".join(lines)

    @classmethod
    def _build_context_block(cls, segments: List[Dict[str, Any]]) -> str:
        """
        Ghép toàn bộ lời thoại gốc thành một khối văn xuôi để làm NGỮ CẢNH cho
        từng chunk khi dịch. Đánh số [N] theo index toàn cục để AI định vị được
        câu đang dịch nằm ở đâu trong mạch truyện.
        """
        parts = []
        for i, seg in enumerate(segments):
            text = seg["text"].strip()
            if text:
                parts.append(f"[{i}] {text}")
        return "\n".join(parts)

    def set_source_lang(self, lang_code: str) -> None:
        """Update the detected source language (called by pipeline after Whisper detection)."""
        self._detected_lang = lang_code
        self.source_lang = lang_code

    def _get_source_lang_hint(self) -> str:
        """Get a human-readable source language name for prompts."""
        lang = self._detected_lang or self.source_lang
        if not lang or lang == "auto":
            return ""
        return LANG_NAMES.get(lang.lower(), lang)

    def _get_source_lang_hint_en(self) -> str:
        """Get an English source language name for Ollama prompts."""
        lang = self._detected_lang or self.source_lang
        if not lang or lang == "auto":
            return ""
        return LANG_NAMES_EN.get(lang.lower(), lang)

    def _get_system_prompt(self) -> str:
        """Get the system prompt for the current style.
        
        Uses English prompts for Ollama/local models to prevent
        Vietnamese/Chinese confusion.
        """
        if self.engine == "ollama":
            style_config = OLLAMA_TRANSLATION_STYLES.get(
                self.style, OLLAMA_TRANSLATION_STYLES["review"]
            )
        else:
            style_config = TRANSLATION_STYLES.get(self.style, TRANSLATION_STYLES["review"])

        base_prompt = style_config["system_prompt"]

        # Append source language hint if detected
        if self.engine == "ollama":
            src_hint = self._get_source_lang_hint_en()
            if src_hint:
                base_prompt += (
                    f"\nIMPORTANT: The source text is in {src_hint}. "
                    f"You MUST translate it into Vietnamese. "
                    f"Do NOT return {src_hint} text."
                )
        else:
            src_hint = self._get_source_lang_hint()
            if src_hint:
                base_prompt += (
                    f"\nQUAN TRỌNG: Văn bản gốc là {src_hint}. "
                    f"Bạn PHẢI dịch sang tiếng Việt. "
                    f"KHÔNG ĐƯỢC giữ nguyên {src_hint}."
                )

        return base_prompt

    def _get_user_prompt(self, text: str) -> str:
        """Get the user prompt for translation.
        
        Includes source language info when available.
        Uses English prompt for Ollama to prevent language confusion.
        """
        if self.engine == "ollama":
            src_hint = self._get_source_lang_hint_en()
            src_info = f" from {src_hint}" if src_hint else ""
            return (
                f"Translate the following text{src_info} into Vietnamese (tiếng Việt). "
                f"Return ONLY the Vietnamese translation, nothing else.\n\n"
                f"Original text:\n{text}"
            )
        src_hint = self._get_source_lang_hint()
        src_info = f" từ {src_hint}" if src_hint else ""
        return (
            f"Dịch đoạn sau{src_info} sang tiếng Việt. CHỈ trả về bản dịch, không giải thích gì thêm.\n\n"
            f"Đoạn gốc:\n{text}"
        )

    def _get_batch_prompt(self, numbered_text: str, context: Optional[str] = None) -> str:
        """Get the batch translation prompt.

        Includes source language info when available.
        Uses English prompt for Ollama to prevent language confusion.

        Args:
            numbered_text: the ``[N] ...`` lines to translate.
            context: toàn bộ lời thoại gốc của video (chỉ để tham khảo ngữ cảnh).
                Truyền khi dịch theo chunk để mỗi chunk vẫn "nhớ" mạch truyện
                toàn bộ — giữ nhất quán tên riêng, xưng hô, thuật ngữ, giọng văn.
        """
        if self.engine == "ollama":
            src_hint = self._get_source_lang_hint_en()
            src_info = f" from {src_hint}" if src_hint else ""
            consistency = (
                "These are the CONTINUOUS subtitles of one video. Translate them as a "
                "single coherent whole, NOT as isolated sentences. Keep names, places, "
                "the way characters address each other, terminology and tone CONSISTENT "
                "across the entire video. Use the surrounding context to resolve pronouns "
                "and sentence fragments correctly.\n"
            )
            context_block = (
                "FULL VIDEO TRANSCRIPT (for context only — DO NOT translate this part "
                "and DO NOT include it in your answer):\n"
                f"{context}\n\n----------\n\n" if context else ""
            )
            return (
                consistency + context_block +
                f"Now translate ONLY the numbered sentences below{src_info} into "
                f"Vietnamese (tiếng Việt). Keep the numbering [N] at the beginning of each sentence.\n"
                f"Every line MUST be in Vietnamese with proper diacritics. "
                f"NEVER output Chinese characters and NEVER leave a sentence in the original language.\n"
                f"LENGTH LIMIT: the note '(tối đa N âm tiết)' after a number is the maximum "
                f"number of Vietnamese syllables the voice actor has time to speak — it is "
                f"NOT part of the text to translate and MUST NOT appear in your output. "
                f"Keep each translation within its limit: drop filler words and minor details "
                f"if needed, but keep the core meaning. A SHORT translation is better than a "
                f"long one.\n"
                f"NEVER shorten by abbreviating: proper nouns and terms must keep their full "
                f"form from the original (e.g. 'World Cup' must stay 'World Cup', never 'WC'). "
                f"Only use an abbreviation if the ORIGINAL text itself uses it.\n"
                f"Return ONLY the translations in format [N] translation, one per line. "
                f"Do not explain anything.\n\n"
                f"{numbered_text}"
            )
        src_hint = self._get_source_lang_hint()
        src_info = f" từ {src_hint}" if src_hint else ""
        consistency = (
            "Đây là phụ đề LIÊN TỤC của một video. Hãy dịch như MỘT TỔNG THỂ mạch lạc, "
            "KHÔNG dịch rời rạc từng câu. Giữ NHẤT QUÁN xuyên suốt cả video: tên nhân vật, "
            "địa danh, cách các nhân vật xưng hô với nhau, thuật ngữ và giọng văn. Dựa vào "
            "ngữ cảnh trước–sau để hiểu đúng đại từ, câu cụt và chọn nghĩa phù hợp mạch truyện.\n"
        )
        context_block = (
            "TOÀN BỘ LỜI THOẠI GỐC CỦA VIDEO (chỉ để hiểu ngữ cảnh — TUYỆT ĐỐI không dịch "
            "phần này và không đưa nó vào câu trả lời):\n"
            f"{context}\n\n----------\n\n" if context else ""
        )
        return (
            consistency + context_block +
            f"Bây giờ CHỈ dịch các câu đánh số [N] dưới đây{src_info} sang tiếng Việt. "
            f"Giữ nguyên số thứ tự [N] ở đầu mỗi câu.\n"
            f"GIỚI HẠN ĐỘ DÀI: ghi chú '(tối đa N âm tiết)' sau số thứ tự là thời gian người "
            f"lồng tiếng kịp đọc — KHÔNG phải nội dung cần dịch và TUYỆT ĐỐI không được chép "
            f"vào bản dịch. Mỗi bản dịch phải nằm trong giới hạn đó: lược bỏ từ đệm, chi tiết "
            f"phụ nếu cần nhưng giữ ý chính. Bản dịch NGẮN GỌN luôn tốt hơn bản dịch dài.\n"
            f"KHÔNG được rút gọn bằng cách viết tắt: tên riêng/thuật ngữ phải giữ dạng đầy đủ "
            f"như bản gốc (vd 'World Cup' phải giữ là 'World Cup', không được viết 'WC'). "
            f"Chỉ dùng viết tắt nếu chính bản gốc dùng viết tắt.\n"
            f"CHỈ trả về bản dịch theo format [N] bản dịch, mỗi câu một dòng. "
            f"Không giải thích gì thêm.\n\n"
            f"{numbered_text}"
        )

    def _translate_with_gemini(self, text: str) -> str:
        """
        Translate text using Gemini AI.

        Args:
            text: Text to translate

        Returns:
            Translated text
        """
        if not text.strip():
            return text

        system_prompt = self._get_system_prompt()
        prompt = self._get_user_prompt(text)

        response = self._call_gemini_with_retry(prompt, system_prompt)

        # Fallback to Google Translate if all Gemini keys exhausted
        if response is None:
            return self._translate_with_google(text)

        return response.text.strip()

    def _translate_with_gemini_batch(
        self, segments: List[Dict[str, Any]], context: Optional[str] = None
    ) -> List[str]:
        """
        Translate all segments in one Gemini call for better context and consistency.

        Args:
            segments: List of segments with 'text'
            context: toàn bộ lời thoại gốc của video để giữ ngữ cảnh xuyên chunk.

        Returns:
            List of translated texts
        """
        system_prompt = self._get_system_prompt()

        # Build numbered text (kèm ngân sách âm tiết) for batch translation
        numbered_text = self._build_numbered_lines(segments)

        prompt = self._get_batch_prompt(numbered_text, context=context)

        response = self._call_gemini_with_retry(prompt, system_prompt)

        # Fallback to Google Translate if all Gemini keys exhausted
        if response is None:
            result = []
            for seg in segments:
                text = seg["text"].strip()
                if text:
                    result.append(self._translate_with_google(text))
                else:
                    result.append(text)
            return result

        # Parse response (robust against merged lines / markdown numbering)
        translations = self._parse_batch_response(response.text.strip(), len(segments))

        # Build ordered results
        result = []
        for i, seg in enumerate(segments):
            if i in translations:
                result.append(translations[i])
            else:
                result.append(seg["text"].strip())

        return result

    def _to_vietnamese(self, original: str, candidate: Optional[str]) -> str:
        """
        Đảm bảo một dòng dịch thực sự là tiếng Việt.

        Dùng để "cứu" các dòng bị LLM (nhất là Ollama) trôi ngôn ngữ hoặc bỏ sót:
          1. Nếu ``candidate`` đã là tiếng Việt hợp lệ → giữ nguyên.
          2. Nếu không → dịch lại 1 lần bằng LLM với prompt ép tiếng Việt.
          3. Vẫn hỏng → fallback Google Translate (luôn cho ra tiếng Việt).

        Truyền ``candidate=None`` để buộc dịch (dùng cho dòng bị thiếu trong
        phản hồi batch).
        """
        original = (original or "").strip()
        if not original:
            return (candidate or "").strip()

        if candidate and not looks_non_vietnamese(candidate):
            return candidate

        # (2) Thử lại chỉ với dòng này, prompt nhấn mạnh tiếng Việt có dấu.
        if self._provider_router is not None:
            retry_prompt = (
                "Translate the text below into Vietnamese (tiếng Việt) ONLY.\n"
                "The output MUST use Vietnamese with diacritics and MUST NOT "
                "contain any Chinese characters or untranslated English.\n"
                "Return only the translation, nothing else.\n\n"
                f"{original}"
            )
            try:
                retry = self._provider_router.call(retry_prompt, self._get_system_prompt())
            except Exception:
                retry = None
            if retry:
                retry = self.clean_translation_text(retry)
                if retry and not looks_non_vietnamese(retry):
                    return retry

        # (3) Fallback cuối cùng — Google Translate.
        try:
            google = self._translate_with_google(original)
            if google and google.strip():
                return google
        except Exception:
            pass

        # Hết cách: trả candidate nếu có, không thì để nguyên gốc.
        return candidate if candidate else original

    def _translate_with_llm(self, text: str) -> str:
        """
        Translate text using LLM provider router (Groq/OpenRouter/Cerebras/Mistral/Ollama).

        Args:
            text: Text to translate

        Returns:
            Translated text
        """
        if not text.strip():
            return text

        system_prompt = self._get_system_prompt()
        prompt = self._get_user_prompt(text)

        result = self._provider_router.call(prompt, system_prompt)

        # Fallback to Google Translate if all providers exhausted
        if result is None:
            return self._translate_with_google(text)

        # Chống trôi ngôn ngữ: đảm bảo đầu ra là tiếng Việt.
        return self._to_vietnamese(text, result)

    def _translate_with_llm_batch(
        self, segments: List[Dict[str, Any]], context: Optional[str] = None
    ) -> List[str]:
        """
        Translate all segments in one LLM call for better context and consistency.

        Args:
            segments: List of segments with 'text'
            context: toàn bộ lời thoại gốc của video để giữ ngữ cảnh xuyên chunk.

        Returns:
            List of translated texts
        """
        system_prompt = self._get_system_prompt()

        # Build numbered text (kèm ngân sách âm tiết) for batch translation
        numbered_text = self._build_numbered_lines(segments)

        prompt = self._get_batch_prompt(numbered_text, context=context)

        result = self._provider_router.call(prompt, system_prompt)

        # Fallback to Google Translate if all providers exhausted
        if result is None:
            fallback_result = []
            for seg in segments:
                text = seg["text"].strip()
                if text:
                    fallback_result.append(self._translate_with_google(text))
                else:
                    fallback_result.append(text)
            return fallback_result

        # Parse response (robust against merged lines / markdown numbering)
        translations = self._parse_batch_response(result.strip(), len(segments))

        # Build ordered results, cứu các dòng bị trôi ngôn ngữ hoặc bỏ sót.
        ordered = []
        for i, seg in enumerate(segments):
            original = seg["text"].strip()
            # candidate=None cho dòng thiếu → buộc dịch lại thay vì để nguyên gốc.
            ordered.append(self._to_vietnamese(original, translations.get(i)))

        return ordered

    def _translate_with_google(self, text: str) -> str:
        """
        Translate text using Google Translate (basic).

        Args:
            text: Text to translate

        Returns:
            Translated text
        """
        if not text.strip():
            return text

        from deep_translator import GoogleTranslator
        translator = GoogleTranslator(source=self.source_lang, target=self.target_lang)
        return translator.translate(text)

    def translate_text(self, text: str) -> str:
        """
        Translate a single text string.

        Args:
            text: Text to translate

        Returns:
            Translated text
        """
        if self.engine == "gemini":
            return self._translate_with_gemini(text)
        elif self.engine in self.LLM_ENGINES:
            return self._translate_with_llm(text)
        else:
            return self._translate_with_google(text)

    # Rate limit config per engine type
    CHUNK_SIZE = 50
    RATE_LIMIT_DELAY = 7  # For Gemini free tier
    LLM_RATE_LIMIT_DELAY = 3  # For other LLM providers

    def _load_checkpoint(self, checkpoint_path: Optional[str]) -> Dict[int, str]:
        """Load per-segment translations cached from a previous (partial) run."""
        if not checkpoint_path or not os.path.exists(checkpoint_path):
            return {}
        try:
            with open(checkpoint_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            # JSON keys are strings; convert back to int indices
            return {int(k): v for k, v in raw.items()}
        except (json.JSONDecodeError, ValueError, OSError):
            return {}

    @staticmethod
    def _save_checkpoint(checkpoint_path: Optional[str], cache: Dict[int, str]) -> None:
        """Persist per-segment translations so a failed run can resume."""
        if not checkpoint_path:
            return
        try:
            with open(checkpoint_path, "w", encoding="utf-8") as f:
                json.dump({str(k): v for k, v in cache.items()}, f, ensure_ascii=False)
        except OSError:
            pass

    def translate_segments(
        self,
        segments: List[Dict[str, Any]],
        batch: bool = True,
        progress_callback: Optional[Callable[[str], None]] = None,
        checkpoint_path: Optional[str] = None,
        should_cancel: Optional[Callable[[], bool]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Translate all segments while preserving timestamps.

        Args:
            segments: List of Whisper segments with 'start', 'end', 'text'
            batch: If True and engine is gemini, translate all at once for better context
            progress_callback: Optional callback to report progress (for GUI)
            checkpoint_path: If given (gemini batch only), translations are saved
                chunk-by-chunk to this file. A later run reuses completed chunks,
                so hitting the quota mid-translation doesn't waste already-spent
                requests on rerun.
            should_cancel: Optional callback checked between chunks/segments —
                return True to stop early. CALLER must check it again after this
                returns: a cancelled run returns segments where untranslated
                lines still hold the ORIGINAL text, which must not be cached
                as a completed translation.

        Returns:
            List of segments with translated text and original text preserved
        """
        if self.engine == "manual":
            raise RuntimeError(
                "engine='manual' không tự dịch được. Dùng build_manual_prompt() để "
                "xuất prompt, rồi load_manual_translation_file() để nạp bản dịch."
            )

        rate_limit_delay = (
            self.RATE_LIMIT_DELAY if self.engine == "gemini"
            else self._provider_router.rate_limit_delay if self._provider_router
            else self.LLM_RATE_LIMIT_DELAY
        )

        if self.engine in (self.LLM_ENGINES | {"gemini"}) and batch:
            # Batch translation with Gemini (better context across segments).
            chunk_size = self.CHUNK_SIZE
            total_chunks = (len(segments) + chunk_size - 1) // chunk_size

            # Khi phải chia nhiều chunk, mỗi chunk mất ngữ cảnh của phần còn lại
            # → nhét TOÀN BỘ lời thoại gốc làm ngữ cảnh (chỉ đọc) vào từng chunk
            # để giữ nhất quán tên riêng/xưng hô/giọng văn. Video 1 chunk thì
            # bản thân chunk đã là toàn bộ nội dung nên không cần lặp lại.
            full_context = (
                self._build_context_block(segments) if total_chunks > 1 else None
            )

            # Resume from checkpoint if available
            cache = self._load_checkpoint(checkpoint_path)
            if cache and progress_callback:
                progress_callback(
                    f"♻️ Tiếp tục từ checkpoint: {len(cache)}/{len(segments)} segments đã dịch"
                )

            translated_any = False
            for chunk_idx, start_idx in enumerate(range(0, len(segments), chunk_size)):
                if should_cancel and should_cancel():
                    print("⏹️ Đã hủy — dừng dịch (chunk đã dịch được giữ trong checkpoint).")
                    break

                chunk = segments[start_idx:start_idx + chunk_size]
                indices = range(start_idx, start_idx + len(chunk))

                # Skip chunks already fully translated in a previous run
                if all(i in cache for i in indices):
                    continue

                # Rate limit before each *new* request (skip wait before the
                # very first request of this run)
                if translated_any:
                    if progress_callback:
                        progress_callback(f"⏳ Chờ {rate_limit_delay}s (rate limit)...")
                    time.sleep(rate_limit_delay)

                if progress_callback and total_chunks > 1:
                    progress_callback(
                        f"🔄 Dịch chunk {chunk_idx + 1}/{total_chunks} "
                        f"({start_idx + 1}-{start_idx + len(chunk)}/{len(segments)} segments)"
                    )

                # On quota exhaustion this raises after retries — but every
                # chunk completed so far is already on disk in the checkpoint.
                if self.engine == "gemini":
                    chunk_translations = self._translate_with_gemini_batch(chunk, context=full_context)
                else:
                    chunk_translations = self._translate_with_llm_batch(chunk, context=full_context)
                for offset, translated_text in enumerate(chunk_translations):
                    cache[start_idx + offset] = translated_text
                self._save_checkpoint(checkpoint_path, cache)
                translated_any = True

            translated_segments = []
            for i, segment in enumerate(segments):
                translated_segments.append({
                    "start": segment["start"],
                    "end": segment["end"],
                    "text": cache.get(i, segment["text"].strip()),
                    "original_text": segment["text"].strip(),
                })

            return translated_segments
        else:
            # One-by-one translation
            translated_segments = []
            for idx, segment in enumerate(segments):
                if should_cancel and should_cancel():
                    print("⏹️ Đã hủy — dừng dịch.")
                    break
                original_text = segment["text"].strip()
                if original_text:
                    translated_text = self.translate_text(original_text)
                    # Rate limit for one-by-one LLM calls
                    if self.engine != "google" and idx < len(segments) - 1:
                        time.sleep(rate_limit_delay)
                else:
                    translated_text = ""

                translated_segments.append({
                    "start": segment["start"],
                    "end": segment["end"],
                    "text": translated_text,
                    "original_text": original_text,
                })

            return translated_segments

    def build_manual_prompt(self, segments: List[Dict[str, Any]]) -> str:
        """
        Dựng prompt hoàn chỉnh để người dùng dán vào một AI bất kỳ.

        Prompt mang đúng system prompt (phong cách dịch), ngân sách âm tiết theo
        từng segment và quy tắc không-viết-tắt như đường Gemini tự động, nên bản
        dịch thủ công đạt cùng baseline chất lượng.
        """
        header = (
            "# HƯỚNG DẪN\n"
            "# 1. Copy TOÀN BỘ nội dung dưới dấu ==== và gửi cho một AI bất kỳ\n"
            "#    (ChatGPT, Claude, Grok, DeepSeek...).\n"
            "# 2. Chép nguyên câu trả lời của AI vào một file .txt.\n"
            "# 3. Quay lại app, chọn file .txt đó ở ô 'File bản dịch' rồi chạy lại.\n"
            "#\n"
            f"# Cần đúng {sum(1 for s in segments if s['text'].strip())} câu dịch, "
            "mỗi câu bắt đầu bằng số thứ tự [N] như bản gốc.\n"
            "# KHÔNG được bỏ sót hay gộp câu — app sẽ báo lỗi nếu thiếu.\n"
            "\n" + "=" * 60 + "\n\n"
        )
        numbered_text = self._build_numbered_lines(segments)
        return header + self._get_system_prompt() + "\n\n" + self._get_batch_prompt(numbered_text)

    @classmethod
    def parse_manual_response(
        cls, response_text: str, segments: List[Dict[str, Any]]
    ) -> List[str]:
        """
        Đọc câu trả lời của AI ngoài (định dạng ``[N] bản dịch``) thành danh sách
        bản dịch thẳng hàng với ``segments``.

        Khớp theo index [N] chứ không theo thứ tự dòng, nên chịu được việc AI gộp
        dòng, thêm markdown hay xuống dòng giữa câu. Segment rỗng (Whisper không
        bắt được lời) không cần bản dịch.

        Raises:
            ValueError: thiếu bản dịch cho một hay nhiều segment — báo rõ index
                nào thiếu thay vì để phụ đề lệch âm thầm.
        """
        expected = [i for i, s in enumerate(segments) if s["text"].strip()]
        if not expected:
            raise ValueError("Không có segment nào cần dịch.")

        parsed = cls._parse_batch_response(response_text, len(segments))
        missing = [i for i in expected if i not in parsed]
        if missing:
            if not parsed:
                raise ValueError(
                    "Không tìm thấy số thứ tự [N] nào trong file bản dịch. "
                    "File phải theo định dạng '[0] câu một' / '[1] câu hai'..."
                )
            preview = ", ".join(f"[{i}]" for i in missing[:10])
            more = f" và {len(missing) - 10} câu nữa" if len(missing) > 10 else ""
            raise ValueError(
                f"File bản dịch thiếu {len(missing)}/{len(expected)} câu: {preview}{more}. "
                f"Hãy yêu cầu AI dịch nốt các số thứ tự còn thiếu."
            )

        return [parsed.get(i, "") for i in range(len(segments))]

    @classmethod
    def load_manual_translation_file(
        cls, filepath: str, segments: List[Dict[str, Any]]
    ) -> List[str]:
        """Đọc file bản dịch ``[N]`` từ đĩa và khớp với ``segments``."""
        with open(filepath, "r", encoding="utf-8") as f:
            return cls.parse_manual_response(f.read(), segments)

    @staticmethod
    def load_manual_translation(filepath: str) -> List[str]:
        """
        Load manual translation from a text file.
        Each line corresponds to one segment.

        Args:
            filepath: Path to text file with translated lines

        Returns:
            List of translated text lines
        """
        with open(filepath, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f.readlines()]
        return lines

    @staticmethod
    def apply_manual_translation(
        segments: List[Dict[str, Any]], translations: List[str]
    ) -> List[Dict[str, Any]]:
        """
        Apply manual translations to segments.

        Args:
            segments: Original segments with timestamps
            translations: List of translated text (one per segment)

        Returns:
            Segments with manual translations applied
        """
        if len(translations) != len(segments):
            raise ValueError(
                f"Số dòng dịch ({len(translations)}) không khớp với số segment ({len(segments)}). "
                f"Mỗi dòng trong file dịch tương ứng với một segment."
            )

        result = []
        for segment, translation in zip(segments, translations):
            result.append({
                "start": segment["start"],
                "end": segment["end"],
                "text": translation,
                "original_text": segment["text"].strip(),
            })
        return result

    @staticmethod
    def list_styles() -> Dict[str, Dict[str, str]]:
        """
        List all available translation styles.

        Returns:
            Dictionary of style_id -> {name, description}
        """
        return {
            key: {"name": val["name"], "description": val["description"]}
            for key, val in TRANSLATION_STYLES.items()
        }
