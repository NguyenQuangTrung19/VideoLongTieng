"""
OCR sub cứng - Trích phụ đề đã "cháy" vào hình (hardsub) bằng RapidOCR.

Whisper chỉ NGHE audio để đoán chữ nên với video tiếng Trung có phụ đề cháy
sẵn thì nó vừa kém chính xác vừa bỏ phí "đáp án" nằm ngay trên hình. Module này
đọc thẳng chữ từ dải phụ đề dưới đáy khung hình:

    khung hình (ffmpeg) → cắt dải phụ đề → RapidOCR → gộp khung trùng chữ
    → segment {start, end, text}

Kết quả trả về CÙNG hình dạng với transcriber Whisper (``transcribe()`` cho ra
``{"language", "text", "segments"}``) nên nó là bản thay thế "cắm-là-chạy" ở
bước 1 của pipeline: toàn bộ cache/dịch/lồng tiếng phía sau giữ nguyên.
"""

import os
import subprocess
from collections import Counter
from difflib import SequenceMatcher
from typing import Optional, Dict, Any, List, Callable

import numpy as np

from video_long_tieng.utils import validate_file, get_video_size, get_audio_duration


class OCRCancelled(RuntimeError):
    """Người dùng hủy giữa chừng khi đang OCR."""


class HardSubOCR:
    """
    Trích phụ đề cứng từ video thành segment có timestamp bằng RapidOCR.

    Là bản thay thế của :class:`VideoLongTieng` (Whisper) ở bước nhận dạng: cùng
    có ``.model_name`` và ``.transcribe()`` trả về ``{"language", "text",
    "segments"}`` nên DubbingPipeline dùng lẫn được.

    Usage:
        ocr = HardSubOCR(lang="ch", crop_top=0.72)
        result = ocr.transcribe("video.mp4")
        # result["segments"] = [{"start":.., "end":.., "text":".."}]
    """

    # Ngôn ngữ RapidOCR hỗ trợ tốt cho hardsub phim (mã của RapidOCR, không phải
    # mã Whisper). 'ch' = model nhận cả chữ Hán + số/latin lẫn trong phụ đề.
    LANG_TO_WHISPER = {"ch": "zh", "chinese_cht": "zh", "japan": "ja",
                       "korean": "ko", "en": "en"}

    def __init__(
        self,
        lang: str = "ch",
        sample_fps: float = 3.0,
        crop_top: float = 0.72,
        crop_bottom: float = 1.0,
        crop_left: float = 0.0,
        crop_right: float = 1.0,
        min_confidence: float = 0.5,
        similarity_threshold: float = 0.75,
        min_duration: float = 0.4,
        device: Optional[str] = None,
    ):
        """
        Args:
            lang: Ngôn ngữ OCR của RapidOCR ('ch' cho tiếng Trung — mặc định).
            sample_fps: Số khung/giây lấy mẫu để OCR. Cao hơn = timing mượt hơn
                nhưng chậm hơn tuyến tính. 3 fps đủ cho phụ đề đổi ~1-2s/lần.
            crop_top/crop_bottom: Dải chiều dọc chứa phụ đề, theo tỷ lệ chiều cao
                (0=mép trên, 1=mép dưới). Mặc định 0.72–1.0 = ~1/4 dưới màn hình.
            crop_left/crop_right: Dải chiều ngang (thường để 0–1 = full).
            min_confidence: Bỏ box OCR có độ tin cậy thấp hơn mức này.
            similarity_threshold: Hai khung có text giống nhau tới mức này thì coi
                là CÙNG một câu phụ đề (gộp lại), tránh cắt vụn do OCR chập chờn.
            min_duration: Segment ngắn hơn (giây) bị loại như nhiễu.
            device: Giữ chỗ cho tương lai (RapidOCR-onnx chạy CPU là chính).
        """
        self.lang = lang
        self.sample_fps = float(sample_fps)
        self.crop_top = float(crop_top)
        self.crop_bottom = float(crop_bottom)
        self.crop_left = float(crop_left)
        self.crop_right = float(crop_right)
        self.min_confidence = float(min_confidence)
        self.similarity_threshold = float(similarity_threshold)
        self.min_duration = float(min_duration)
        self.device = device
        self._engine = None

        # Chữ ký gọn để pipeline nhét vào fingerprint cache: đổi bất kỳ tham số
        # nào ảnh hưởng kết quả OCR → transcript cũ vô hiệu, chạy lại đúng như ý.
        self.model_name = (
            f"ocr-{lang}-fps{self.sample_fps:g}"
            f"-crop{self.crop_top:.2f}:{self.crop_bottom:.2f}"
            f":{self.crop_left:.2f}:{self.crop_right:.2f}"
            f"-conf{self.min_confidence:g}-sim{self.similarity_threshold:g}"
        )

    @property
    def engine(self):
        """Nạp RapidOCR ở lần dùng đầu (tải model ONNX một lần)."""
        if self._engine is None:
            try:
                from rapidocr_onnxruntime import RapidOCR
            except ImportError as exc:
                raise ImportError(
                    "Chưa cài RapidOCR. Chạy: pip install rapidocr_onnxruntime"
                ) from exc
            print(f"⏳ Đang nạp RapidOCR (lang={self.lang})...")
            self._engine = RapidOCR()
            print("✅ RapidOCR đã sẵn sàng!")
        return self._engine

    # ------------------------------------------------------------------ #
    # Đọc khung hình đã cắt dải phụ đề qua ffmpeg (không cần OpenCV)
    # ------------------------------------------------------------------ #
    def _crop_geometry(self, width: int, height: int):
        """(cw, ch, cx, cy) tính từ tỷ lệ crop; kẹp trong khung hình."""
        cx = max(0, min(width - 1, int(round(width * self.crop_left))))
        cy = max(0, min(height - 1, int(round(height * self.crop_top))))
        cw = max(2, int(round(width * (self.crop_right - self.crop_left))))
        ch = max(2, int(round(height * (self.crop_bottom - self.crop_top))))
        cw = min(cw, width - cx)
        ch = min(ch, height - cy)
        return cw, ch, cx, cy

    def _iter_frames(self, video_path: str, width: int, height: int):
        """
        Sinh (timestamp_giây, ảnh RGB ndarray) cho từng khung đã lấy mẫu.

        ffmpeg vừa hạ fps vừa cắt dải phụ đề rồi bơm rawvideo rgb24 ra stdout;
        ta đọc đúng ``cw*ch*3`` byte mỗi khung. Không sinh file tạm.
        """
        cw, ch, cx, cy = self._crop_geometry(width, height)
        vf = f"fps={self.sample_fps},crop={cw}:{ch}:{cx}:{cy}"
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-i", video_path,
            "-vf", vf,
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-",
        ]
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=10 ** 8
        )
        frame_bytes = cw * ch * 3
        interval = 1.0 / self.sample_fps
        idx = 0
        try:
            while True:
                buf = proc.stdout.read(frame_bytes)
                if not buf or len(buf) < frame_bytes:
                    break
                frame = np.frombuffer(buf, dtype=np.uint8).reshape(ch, cw, 3)
                yield idx * interval, frame
                idx += 1
        finally:
            if proc.stdout:
                proc.stdout.close()
            proc.wait()

    @staticmethod
    def _box_cy(box) -> float:
        return sum(pt[1] for pt in box) / 4.0

    @staticmethod
    def _box_height(box) -> float:
        return max(pt[1] for pt in box) - min(pt[1] for pt in box)

    def _ocr_frame(self, frame_rgb: np.ndarray) -> str:
        """
        OCR một khung, trả về text DÒNG DƯỚI CÙNG (rỗng nếu không có chữ đáng tin).

        Video review thường có nhiều overlay (banner bình chọn, danh sách phim,
        watermark) lọt vào dải cắt. Phụ đề thật gần như luôn nằm ở dòng thấp nhất
        màn hình, nên ta chỉ giữ cụm box ở đáy — bỏ mọi chữ rác phía trên. Muốn
        giữ phụ đề 2 dòng thì hạ ``crop_top`` cho khít dòng phụ đề rồi tăng
        ``similarity_threshold`` thay vì ghép hết.
        """
        # RapidOCR theo quy ước BGR (như cv2); ảnh ffmpeg là RGB → đảo kênh.
        bgr = np.ascontiguousarray(frame_rgb[:, :, ::-1])
        result, _ = self.engine(bgr)
        if not result:
            return ""
        kept = [
            (box, text) for box, text, score in result
            if score is not None and score >= self.min_confidence and text.strip()
        ]
        if not kept:
            return ""
        # Box thấp nhất màn hình = neo của dòng phụ đề. Gộp cùng dòng theo y.
        bottom = max(kept, key=lambda r: self._box_cy(r[0]))
        tol = max(self._box_height(bottom[0]) * 0.6, 8.0)
        line = [r for r in kept if abs(self._box_cy(r[0]) - self._box_cy(bottom[0])) <= tol]
        line.sort(key=lambda r: min(pt[0] for pt in r[0]))  # trái → phải
        # Tiếng Trung không chèn space giữa các mảnh cùng dòng.
        return "".join(text.strip() for _, text in line)

    @staticmethod
    def _norm(text: str) -> str:
        """Chuẩn hóa nhẹ để so khớp/gộp: bỏ khoảng trắng thừa hai đầu + giữa."""
        return "".join(text.split())

    def _similar(self, a: str, b: str) -> bool:
        if a == b:
            return True
        return SequenceMatcher(None, a, b).ratio() >= self.similarity_threshold

    # ------------------------------------------------------------------ #
    # API chính - drop-in thay cho VideoLongTieng.transcribe()
    # ------------------------------------------------------------------ #
    def transcribe(
        self,
        video_path: str,
        language: Optional[str] = None,   # bỏ qua: ngôn ngữ do OCR quyết định
        verbose: bool = True,
        should_cancel: Optional[Callable[[], bool]] = None,
        **_kwargs,
    ) -> Dict[str, Any]:
        """
        OCR phụ đề cứng của cả video thành ``{"language", "text", "segments"}``.

        Args giống transcriber Whisper cho tương thích; ``language`` bị bỏ qua vì
        ngôn ngữ nguồn do model OCR (``self.lang``) quyết định.
        """
        validate_file(video_path)
        size = get_video_size(video_path)
        if not size:
            raise ValueError(
                f"Không đọc được kích thước video (file có luồng hình không?): {video_path}"
            )
        width, height = size
        duration = get_audio_duration(video_path)

        if verbose:
            cw, ch, cx, cy = self._crop_geometry(width, height)
            print(f"🔎 OCR sub cứng: {os.path.basename(video_path)} "
                  f"({width}x{height}, lấy mẫu {self.sample_fps:g} fps)")
            print(f"   Dải phụ đề: {cw}x{ch} tại (x={cx}, y={cy}) "
                  f"[{self.crop_top:.0%}–{self.crop_bottom:.0%} chiều cao]")
        total_frames = int((duration or 0) * self.sample_fps) or None

        # --- Gom khung liên tiếp cùng nội dung thành một câu phụ đề ---
        segments: List[Dict[str, Any]] = []
        interval = 1.0 / self.sample_fps
        cur: Optional[Dict[str, Any]] = None   # {"start", "last", "texts": Counter}

        def close(cur_group, end_time):
            if not cur_group:
                return
            text = cur_group["texts"].most_common(1)[0][0]  # bản OCR hay gặp nhất
            if text and (end_time - cur_group["start"]) >= self.min_duration:
                segments.append(
                    {"start": round(cur_group["start"], 3),
                     "end": round(end_time, 3),
                     "text": text}
                )

        processed = 0
        last_ts = 0.0
        for ts, frame in self._iter_frames(video_path, width, height):
            if should_cancel and should_cancel():
                raise OCRCancelled("Đã hủy khi đang OCR phụ đề.")
            raw = self._ocr_frame(frame)
            text = self._norm(raw)
            last_ts = ts

            if not text:
                # Khoảng trống giữa hai câu → chốt câu đang mở tại thời điểm này.
                close(cur, ts)
                cur = None
            elif cur is None:
                cur = {"start": ts, "last": ts, "texts": Counter([text])}
            elif self._similar(text, cur["texts"].most_common(1)[0][0]):
                cur["last"] = ts
                cur["texts"][text] += 1
            else:
                close(cur, ts)   # câu đổi nội dung ngay tại ts
                cur = {"start": ts, "last": ts, "texts": Counter([text])}

            processed += 1
            if verbose and processed % 100 == 0:
                pct = f"{processed}/{total_frames}" if total_frames else str(processed)
                print(f"   ...đã quét {pct} khung, {len(segments)} câu")

        # Câu cuối còn mở: đóng ở khung cuối + 1 khoảng lấy mẫu (kẹp theo duration).
        end_last = last_ts + interval
        if duration:
            end_last = min(end_last, duration)
        close(cur, end_last)

        full_text = " ".join(s["text"] for s in segments)
        whisper_lang = self.LANG_TO_WHISPER.get(self.lang, self.lang)
        if verbose:
            print(f"✅ OCR xong! {len(segments)} câu phụ đề, ngôn ngữ nguồn: {whisper_lang}")

        return {"language": whisper_lang, "text": full_text, "segments": segments}
