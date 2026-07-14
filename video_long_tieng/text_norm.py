"""
Chuẩn hóa văn bản tiếng Việt TRƯỚC khi đưa vào TTS.

VieNeu-TTS (và hầu hết TTS) đọc vấp hoặc sai khi gặp: chữ số ("2025", "3.5",
"50%"), ký hiệu ($, &, %, +...), emoji, markdown, hoặc chữ hoa toàn bộ. Module
này đọc số thành chữ tiếng Việt, thay ký hiệu bằng từ, loại bỏ emoji/markup và
gom khoảng trắng — nhờ đó giọng đọc tự nhiên và trơn hơn.

Điểm vào chính: ``normalize_vietnamese_for_tts(text)``.
"""

import re
import unicodedata

# ---- Đọc số thành chữ tiếng Việt ----

_ONES = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]


def _read_three_digits(n: int, full: bool) -> str:
    """Đọc một nhóm 3 chữ số (0..999). ``full`` = có nhóm bậc cao đứng trước
    (khi đó phải đọc đủ 'không trăm', 'lẻ')."""
    tram, du = divmod(n, 100)
    chuc, donvi = divmod(du, 10)
    words = []

    if tram > 0 or full:
        words.append(_ONES[tram] + " trăm")

    if chuc == 0:
        if donvi > 0 and (tram > 0 or full):
            words.append("lẻ")
        if donvi > 0:
            words.append(_ONES[donvi])
    elif chuc == 1:
        words.append("mười")
        if donvi == 5:
            words.append("lăm")
        elif donvi > 0:
            words.append(_ONES[donvi])
    else:
        words.append(_ONES[chuc] + " mươi")
        if donvi == 1:
            words.append("mốt")
        elif donvi == 5:
            words.append("lăm")
        elif donvi == 4:
            words.append("tư")
        elif donvi > 0:
            words.append(_ONES[donvi])

    return " ".join(words)


_SCALES = ["", " nghìn", " triệu", " tỷ"]


def read_number_vi(num: int) -> str:
    """Đọc một số nguyên (âm/dương) thành chữ tiếng Việt."""
    if num == 0:
        return "không"
    neg = num < 0
    num = abs(num)

    # Tách thành các nhóm 3 chữ số từ thấp lên cao
    groups = []
    while num > 0:
        num, r = divmod(num, 1000)
        groups.append(r)

    parts = []
    highest = len(groups) - 1
    for idx in range(highest, -1, -1):
        g = groups[idx]
        if g == 0:
            continue
        # Nhóm không phải cao nhất phải đọc đủ 3 chữ số (đúng 'không trăm lẻ')
        chunk = _read_three_digits(g, full=(idx != highest))
        scale = _SCALES[idx % 4]
        # 'tỷ' có thể lặp cho số cực lớn — bỏ qua trường hợp > 999 tỷ để đơn giản
        parts.append(chunk + scale)

    result = " ".join(parts).strip()
    result = re.sub(r"\s+", " ", result)
    return ("âm " + result) if neg else result


def _read_number_token(tok: str) -> str:
    """Đọc một token số (có thể có dấu phẩy/chấm thập phân) thành chữ."""
    tok = tok.replace(".", "").replace(",", ".") if tok.count(",") == 1 and "." not in tok else tok
    # Bỏ dấu phân tách hàng nghìn kiểu 1.000.000 hoặc 1,000,000
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", tok):
        digits = re.sub(r"[.,]", "", tok)
        return read_number_vi(int(digits))
    # Thập phân: 3.5 hoặc 3,5
    m = re.fullmatch(r"(\d+)[.,](\d+)", tok)
    if m:
        intp = read_number_vi(int(m.group(1)))
        decp = " ".join(_ONES[int(d)] for d in m.group(2))
        return f"{intp} phẩy {decp}"
    if tok.isdigit():
        return read_number_vi(int(tok))
    return tok


# ---- Thay ký hiệu bằng từ ----

_SYMBOL_WORDS = [
    ("%", " phần trăm"),
    ("&", " và "),
    ("+", " cộng "),
    ("=", " bằng "),
    ("@", " a còng "),
    ("$", " đô la"),
    ("€", " euro"),
    ("£", " bảng"),
    ("₫", " đồng"),
    ("°", " độ"),
]

# Emoji & pictographs (loại bỏ để không bị đọc thành ký tự lạ)
_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF←-⇿⌀-⏿]",
    flags=re.UNICODE,
)

# Token số đứng riêng (kèm dấu phẩy/chấm nội bộ)
_NUMBER_TOKEN_RE = re.compile(r"(?<![\w])\d[\d.,]*\d|\d(?![\w])")


def normalize_vietnamese_for_tts(text: str) -> str:
    """
    Chuẩn hóa văn bản tiếng Việt cho TTS.

    - NFC unicode, bỏ emoji & ký tự điều khiển
    - Đọc số/thập phân/hàng nghìn thành chữ
    - Thay %, &, +, =, $... bằng từ
    - Gom khoảng trắng, bỏ markdown thừa (*, _, `, #, >)
    - Đảm bảo kết thúc bằng dấu câu để prosody tự nhiên hơn

    An toàn: nếu chuẩn hóa ra chuỗi rỗng thì trả lại text gốc đã strip.
    """
    if not text or not text.strip():
        return text

    original = text
    text = unicodedata.normalize("NFC", text)
    text = _EMOJI_RE.sub(" ", text)

    # Bỏ ký tự markdown/định dạng hay lẫn vào bản dịch LLM
    text = re.sub(r"[*_`#>|~]+", " ", text)

    # Thay ký hiệu bằng từ (trước khi đọc số để '$100' đọc 'một trăm đô la')
    for sym, word in _SYMBOL_WORDS:
        text = text.replace(sym, word)

    # Đọc số thành chữ
    text = _NUMBER_TOKEN_RE.sub(lambda m: " " + _read_number_token(m.group(0)) + " ", text)

    # Bỏ ký tự điều khiển còn sót
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C")

    # Gom khoảng trắng, chuẩn hóa khoảng trắng quanh dấu câu
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()

    if not text:
        return original.strip()

    # Đảm bảo có dấu kết câu (giúp TTS ngắt nhịp tự nhiên)
    if text[-1] not in ".!?…":
        text += "."

    return text
