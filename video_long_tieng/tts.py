"""
TTS module - Vietnamese Text-to-Speech.

Hai backend tổng hợp giọng, chọn bằng ``tts_engine``:
  - 'vieneu' (mặc định): VieNeu-TTS chạy local, miễn phí, offline.
  - 'ausync': AusyncLab qua API đám mây (tính phí theo ký tự, cần mạng).

Chỉ ``_synthesize()`` phân nhánh theo backend. Toàn bộ speed / auto-fit /
trim-silence dùng chung, nên đổi backend không đụng tới logic khớp timestamp.
"""

import os
import subprocess
from typing import Optional, List, Dict, Any, Callable

from pydub import AudioSegment
from pydub.silence import detect_leading_silence

from video_long_tieng.utils import ensure_dir
from video_long_tieng.voice_library import VoiceLibrary
from video_long_tieng.text_norm import normalize_vietnamese_for_tts


class VoiceGenerator:
    """
    Generate Vietnamese voice audio using VieNeu-TTS v3 Turbo.
    Supports preset voices, voice cloning, emotion cues, and speed control.
    """

    # Speed limits
    MIN_SPEED = 0.5   # Slowest: 50% speed
    MAX_SPEED = 2.5   # Fastest: 250% speed

    # Khoảng đệm chừa lại trước câu kế tiếp khi auto-fit mượn khoảng lặng
    # (khớp với gap_silence_ms của mixer để hai câu không dính nhau).
    FIT_GAP_MS = 120

    def __init__(
        self,
        voice: Optional[str] = None,
        ref_audio: Optional[str] = None,
        speed: float = 1.0,
        auto_fit: bool = True,
        max_fit_speed: Optional[float] = None,
        temperature: float = 0.8,
        top_k: int = 25,
        top_p: float = 0.95,
        repetition_penalty: float = 1.2,
        emotion: str = "natural",
        voices_dir: Optional[str] = None,
        normalize_text: bool = True,
        trim_silence: bool = True,
        tts_engine: str = "vieneu",
        ausync_api_key: Optional[str] = None,
        ausync_voice_id: Optional[str] = None,
        ausync_model: str = "fast",
    ):
        """
        Initialize VieNeu-TTS engine.

        Args:
            voice: Voice name. May be a built-in preset (e.g. 'Bình An') or the
                   name of a saved cloned voice from the voice library.
                   None uses the default voice.
            ref_audio: Path to reference audio for a one-off voice clone (3-10s).
                       Takes precedence over ``voice`` when set.
            speed: Global speech speed multiplier (0.5 = slow, 1.0 = normal, 2.0 = fast).
            auto_fit: If True, automatically adjust speed to fit within segment timestamps.
                      Overrides global speed setting per segment when needed.
            max_fit_speed: Upper bound on the auto_fit time-stretch factor. Lower values
                           (e.g. 1.5) keep the voice natural at the cost of more residual
                           push-back drift in the mixer. Defaults to MAX_SPEED.
            temperature: VieNeu sampling temperature. Lower (e.g. 0.6) = steadier/flatter,
                         higher (e.g. 0.9) = more expressive but less stable.
            top_k: VieNeu top-k sampling.
            top_p: VieNeu nucleus sampling.
            repetition_penalty: Penalty against repeated tokens (guards stutter/loops).
            emotion: 'natural' or 'storytelling'. NOTE: only affects CLONED voices —
                     built-in preset voices carry their own speaker token and ignore it.
            voices_dir: Directory for the cloned-voice library (default: project ``voices/``).
            tts_engine: 'vieneu' (local, mặc định) hoặc 'ausync' (AusyncLab API).
            ausync_api_key: Khóa API AusyncLab (đọc env AUSYNC_API_KEY nếu None).
            ausync_voice_id: ID giọng trên AusyncLab (bắt buộc khi dùng 'ausync').
            ausync_model: 'fast' (rẻ nhất) | 'myna-1-turbo' | 'myna-1' | 'myna-2'.

        NOTE: các tham số ``temperature``/``top_k``/``top_p``/``repetition_penalty``/
        ``emotion`` chỉ có tác dụng với VieNeu — AusyncLab không nhận chúng.
        """
        self.voice = voice
        self.ref_audio = ref_audio
        self.speed = max(self.MIN_SPEED, min(self.MAX_SPEED, speed))
        self.auto_fit = auto_fit
        if max_fit_speed is None:
            max_fit_speed = self.MAX_SPEED
        self.max_fit_speed = max(1.0, min(self.MAX_SPEED, max_fit_speed))
        # VieNeu generation params (passed straight to tts.infer)
        self.temperature = temperature
        self.top_k = top_k
        self.top_p = top_p
        self.repetition_penalty = repetition_penalty
        self.emotion = emotion if emotion in ("natural", "storytelling") else "natural"
        # Tinh chỉnh chất lượng giọng: chuẩn hóa text (đọc số/ký hiệu, bỏ emoji)
        # và cắt khoảng lặng đầu/cuối để giọng gọn, khớp timestamp hơn.
        self.normalize_text = normalize_text
        self.trim_silence = trim_silence
        self.library = VoiceLibrary(voices_dir)
        self._tts = None
        self._voice_kwargs = None  # cached infer() voice kwargs

        self.tts_engine = tts_engine if tts_engine in ("vieneu", "ausync") else "vieneu"
        self._ausync_api_key = ausync_api_key
        self._ausync_voice_id = ausync_voice_id
        self._ausync_model = ausync_model
        self._ausync = None  # lazy: chỉ dựng (và validate key) khi thực sự dùng

    @property
    def tts(self):
        """Lazy load VieNeu-TTS engine on first use."""
        if self._tts is None:
            print("⏳ Đang tải VieNeu-TTS v3 Turbo...")
            from vieneu import Vieneu
            self._tts = Vieneu()
            print("✅ VieNeu-TTS đã sẵn sàng!")
        return self._tts

    @property
    def ausync(self):
        """Lazy build AusyncLab client (validate key/model ở lần dùng đầu tiên)."""
        if self._ausync is None:
            from video_long_tieng.ausync import AusyncClient

            self._ausync = AusyncClient(
                api_key=self._ausync_api_key,
                voice_id=self._ausync_voice_id,
                model_name=self._ausync_model,
            )
            print(f"☁️ AusyncLab TTS sẵn sàng (model: {self._ausync_model})")
        return self._ausync

    def _voice_infer_kwargs(self) -> Dict[str, Any]:
        """
        Resolve the voice selection into kwargs for ``tts.infer()``.

        Precedence: explicit ref_audio (one-off clone) > saved cloned voice
        (by name, passed as encoded codes) > built-in preset name. Cached so the
        codes file is read once, not per segment.
        """
        if self._voice_kwargs is not None:
            return self._voice_kwargs

        kwargs: Dict[str, Any] = {}
        if self.ref_audio:
            kwargs["ref_audio"] = self.ref_audio
        elif self.voice:
            if self.library.exists(self.voice):
                # Saved cloned voice → pass its encoded reference codes
                kwargs["voice"] = {"codes": self.library.get_codes(self.voice)}
            else:
                # Built-in preset name
                kwargs["voice"] = self.voice

        self._voice_kwargs = kwargs
        return kwargs

    def _gen_kwargs(self) -> Dict[str, Any]:
        """Generation params passed to ``tts.infer`` to tune voice quality."""
        return {
            "temperature": self.temperature,
            "top_k": self.top_k,
            "top_p": self.top_p,
            "repetition_penalty": self.repetition_penalty,
            "emotion": self.emotion,
        }

    # Bậc thang max_chars khi phải chia nhỏ lại vì hết bộ nhớ ONNX (OOM).
    # None = dùng mặc định của VieNeu (256). Attention của codec decoder tốn bộ
    # nhớ theo seq² nên chunk ngắn hơn → tụt mạnh mức đỉnh RAM/VRAM cần cấp.
    _OOM_MAX_CHARS_STEPS = (160, 96, 56)

    @staticmethod
    def _looks_like_oom(exc: Exception) -> bool:
        """Nhận diện lỗi hết bộ nhớ của ONNX Runtime (BFCArena/allocate/OOM)."""
        msg = str(exc).lower()
        return any(
            kw in msg
            for kw in (
                "failed to allocate",
                "bfcarena",
                "out of memory",
                "allocate memory",
                "cuda_error_out_of_memory",
                "bad_alloc",
            )
        )

    def _synthesize(self, text: str, output_path: str) -> None:
        """Synthesize ``text`` to ``output_path`` (no speed adjustment).

        Isolated so the synthesis backend can be swapped without touching the
        speed/auto-fit logic in ``generate_audio``/``generate_segments_audio``.

        Nếu ONNX Runtime hết bộ nhớ (segment quá dài → attention của codec
        decoder phình theo seq²), tự thử lại với ``max_chars`` nhỏ dần để chia
        segment thành nhiều chunk ngắn hơn thay vì làm hỏng/mất cả câu.
        """
        if self.normalize_text:
            text = normalize_vietnamese_for_tts(text)

        if self.tts_engine == "ausync":
            # API đám mây: không có OOM cục bộ, không có max_chars. Tổng hợp ở
            # speed 1.0 rồi để ffmpeg atempo lo auto-fit như nhánh VieNeu.
            self.ausync.synthesize(text, output_path)
            return

        base_kwargs = {**self._voice_infer_kwargs(), **self._gen_kwargs()}

        # Lần đầu dùng mặc định của VieNeu (giữ nguyên baseline); các lần sau hạ
        # max_chars dần nếu gặp OOM.
        attempts = [None, *self._OOM_MAX_CHARS_STEPS]
        for i, max_chars in enumerate(attempts):
            kwargs = dict(base_kwargs)
            if max_chars is not None:
                kwargs["max_chars"] = max_chars
            try:
                audio = self.tts.infer(text, **kwargs)
                self.tts.save(audio, output_path)
                return
            except Exception as exc:
                is_last = i == len(attempts) - 1
                if is_last or not self._looks_like_oom(exc):
                    raise
                next_chars = attempts[i + 1]
                print(
                    f"  ⚠️ Hết bộ nhớ TTS ở câu dài — chia nhỏ lại "
                    f"(max_chars={next_chars}) rồi thử lại..."
                )

    @staticmethod
    def _trim_silence_file(path: str, silence_thresh: int = -45, keep_ms: int = 40) -> None:
        """
        Cắt khoảng lặng ở đầu/cuối file WAV, chừa lại ``keep_ms`` padding.

        Giúp giọng gọn, khớp timestamp và bớt "khoảng chết". An toàn: nếu phát
        hiện lỗi hoặc audio gần như im lặng hoàn toàn thì giữ nguyên file.
        """
        try:
            audio = AudioSegment.from_file(path)
            if len(audio) == 0:
                return
            lead = detect_leading_silence(audio, silence_threshold=silence_thresh)
            trail = detect_leading_silence(audio.reverse(), silence_threshold=silence_thresh)
            start = max(0, lead - keep_ms)
            end = max(start, len(audio) - max(0, trail - keep_ms))
            # Bỏ qua nếu gần như toàn bộ là im lặng (tránh cắt cụt lời)
            if end - start < 80:
                return
            if start > 0 or end < len(audio):
                audio[start:end].export(path, format="wav")
        except Exception:
            pass

    def clone_voice(self, name: str, ref_audio: str) -> str:
        """
        Clone a voice from a reference clip and save it for permanent reuse.

        Args:
            name: Display name for the new voice.
            ref_audio: Path to a clean 3-10s reference audio clip.

        Returns:
            The id of the saved voice (selectable later via ``voice=name``).
        """
        return self.library.add_voice(name, ref_audio, encoder=self.tts.encode_reference)

    def list_voices(self) -> List[tuple]:
        """
        List all available preset voices (loads the engine).

        Với backend 'ausync' đây là các giọng trên tài khoản AusyncLab; giá trị
        thứ hai của tuple là ``voice_id`` phải truyền lại qua ``ausync_voice_id``.

        Returns:
            List of (label, voice_id) tuples
        """
        if self.tts_engine == "ausync":
            return self.ausync.list_voices()
        return self.tts.list_preset_voices()

    def list_custom_voices(self) -> List[tuple]:
        """
        List saved cloned voices (no engine load required).

        Returns:
            List of (display_name, id) tuples
        """
        return self.library.list_voices()

    @staticmethod
    def _change_speed_ffmpeg(input_path: str, output_path: str, speed: float) -> str:
        """
        Change audio speed using FFmpeg atempo filter.
        Preserves pitch while changing speed.

        FFmpeg atempo filter supports range [0.5, 100.0].
        For speeds < 0.5, we chain multiple atempo filters.

        Args:
            input_path: Path to input WAV file
            output_path: Path to save the speed-adjusted WAV file
            speed: Speed multiplier (e.g., 1.5 = 50% faster)

        Returns:
            Path to the output file
        """
        # Build atempo filter chain (atempo supports 0.5-100.0 per instance)
        filters = []
        remaining_speed = speed

        while remaining_speed > 100.0:
            filters.append("atempo=100.0")
            remaining_speed /= 100.0

        while remaining_speed < 0.5:
            filters.append("atempo=0.5")
            remaining_speed /= 0.5

        filters.append(f"atempo={remaining_speed:.4f}")
        filter_str = ",".join(filters)

        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-filter:a", filter_str,
            "-vn",
            output_path,
        ]

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg speed change failed: {result.stderr}")

        return output_path

    @staticmethod
    def _get_audio_duration_ms(audio_path: str) -> float:
        """Get audio duration in milliseconds."""
        audio = AudioSegment.from_file(audio_path)
        return len(audio)

    def _calculate_fit_speed(
        self, audio_duration_ms: float, target_duration_ms: float
    ) -> float:
        """
        Calculate the speed multiplier needed to fit audio into target duration.

        Args:
            audio_duration_ms: Current audio duration in ms
            target_duration_ms: Target duration to fit into (segment duration)

        Returns:
            Speed multiplier (clamped to MIN_SPEED..MAX_SPEED)
        """
        if target_duration_ms <= 0 or audio_duration_ms <= 0:
            return 1.0

        # speed > 1 means faster (shorter audio), speed < 1 means slower (longer audio)
        speed = audio_duration_ms / target_duration_ms

        # Clamp to safe range. The upper bound is max_fit_speed so auto_fit never
        # compresses the voice harder than the user allows (avoids "chipmunk").
        return max(self.MIN_SPEED, min(self.max_fit_speed, speed))

    def generate_audio(
        self, text: str, output_path: str, speed: Optional[float] = None
    ) -> str:
        """
        Generate audio from text, optionally adjusting speed.

        Args:
            text: Vietnamese text to synthesize
            output_path: Path to save the WAV file
            speed: Speed multiplier override. None uses instance default.

        Returns:
            Path to the saved audio file
        """
        ensure_dir(os.path.dirname(output_path))

        self._synthesize(text, output_path)

        # Cắt khoảng lặng đầu/cuối để giọng gọn và khớp thời lượng hơn
        if self.trim_silence:
            self._trim_silence_file(output_path)

        # Apply speed adjustment if needed
        effective_speed = speed if speed is not None else self.speed
        if abs(effective_speed - 1.0) > 0.01:
            temp_path = output_path + ".tmp.wav"
            os.rename(output_path, temp_path)
            try:
                self._change_speed_ffmpeg(temp_path, output_path, effective_speed)
            finally:
                if os.path.exists(temp_path):
                    os.remove(temp_path)

        return output_path

    # AusyncLab cho phép 4 job song song (trường ``limit_threads`` trong phản hồi
    # POST). VieNeu chạy local, bị chặn bởi GPU/RAM nên song song không giúp gì.
    AUSYNC_MAX_WORKERS = 4

    @property
    def _max_workers(self) -> int:
        """Số segment tổng hợp song song. Chỉ >1 với backend gọi API qua mạng."""
        return self.AUSYNC_MAX_WORKERS if self.tts_engine == "ausync" else 1

    def _cached_audio_ok(self, audio_path: str) -> bool:
        """
        File audio của segment đã có sẵn và dùng lại được?

        Chỉ ``os.path.exists`` là chưa đủ: một lần chạy bị giết giữa chừng có thể
        để lại WAV cụt/rỗng. Đọc thử thời lượng để loại file hỏng — rẻ hơn nhiều
        so với tổng hợp lại (và với AusyncLab thì tổng hợp lại còn TỐN TIỀN).
        """
        if not os.path.exists(audio_path):
            return False
        try:
            return self._get_audio_duration_ms(audio_path) > 0
        except Exception:
            return False

    def _render_segment(
        self,
        i: int,
        segment: Dict[str, Any],
        audio_path: str,
        next_start: Optional[float],
    ) -> Dict[str, Any]:
        """
        Tổng hợp + auto-fit một segment. An toàn khi gọi từ nhiều thread: mọi
        trạng thái ghi đều nằm trong ``audio_path`` riêng của segment đó.
        """
        text = segment["text"].strip()

        self.generate_audio(text, audio_path, speed=1.0)

        # Tốc độ NỀN do người dùng chọn (slider "Tốc độ") LUÔN được áp — kể cả khi
        # auto_fit bật. auto_fit chỉ ép NHANH THÊM khi câu vẫn quá dài so với slot,
        # và không bao giờ làm CHẬM hơn tốc độ nền. Nhờ vậy AusyncLab 'fast' (API
        # bỏ qua tham số speed) vẫn đọc nhanh hơn được: đặt slider ví dụ 1.1x.
        # Mặc định speed=1.0 → không đổi gì cho ai không chỉnh slider.
        segment_speed = self.speed
        if self.auto_fit:
            slot_ms = (segment["end"] - segment["start"]) * 1000
            # Cửa sổ thực sự có thể dùng: đến đầu câu có lời kế tiếp (trừ khoảng
            # đệm). Câu cuối không có mốc kế tiếp → giữ slot.
            if next_start is not None:
                window_ms = (next_start - segment["start"]) * 1000 - self.FIT_GAP_MS
                target_ms = max(slot_ms, window_ms)
            else:
                target_ms = slot_ms
            audio_duration_ms = self._get_audio_duration_ms(audio_path)

            if audio_duration_ms > target_ms * 1.05:
                # Câu quá dài → ép vừa slot, nhưng không chậm hơn tốc độ nền.
                fit_speed = self._calculate_fit_speed(audio_duration_ms, target_ms)
                segment_speed = max(segment_speed, fit_speed)

        if abs(segment_speed - 1.0) > 0.01:
            self._apply_speed_inplace(audio_path, segment_speed)
            print(f"  🔊 Segment {i + 1}: {text[:40]}... (speed: {int(segment_speed * 100)}%)")
        else:
            print(f"  🔊 Segment {i + 1}: {text[:40]}...")

        return {**segment, "audio_path": audio_path, "speed": segment_speed}

    def _apply_speed_inplace(self, audio_path: str, speed: float) -> None:
        """Đổi tốc độ file tại chỗ qua một file tạm riêng cho từng segment."""
        temp_path = audio_path + ".tmp.wav"
        os.rename(audio_path, temp_path)
        try:
            self._change_speed_ffmpeg(temp_path, audio_path, speed)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def generate_segments_audio(
        self,
        segments: List[Dict[str, Any]],
        output_dir: str,
        prefix: str = "segment",
        should_cancel: Optional[Callable[[], bool]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Generate audio for each segment individually.
        When auto_fit is enabled, adjusts speed to fit within segment timestamps.

        Segment nào đã có file audio hợp lệ trên đĩa thì được DÙNG LẠI, không
        tổng hợp lại — nên một lần chạy bị hủy/lỗi giữa chừng sẽ chạy tiếp từ
        chỗ dở, thay vì trả lại tiền cho AusyncLab từ segment đầu.

        Với backend 'ausync', các segment được tổng hợp song song
        ``AUSYNC_MAX_WORKERS`` luồng vì phần lớn thời gian là ngồi chờ API.

        Args:
            segments: List of segments with 'text', 'start', 'end'
            output_dir: Directory to save individual audio files
            prefix: Filename prefix for segment audio files
            should_cancel: Optional callback checked before each segment —
                           return True to stop early (files done so far remain
                           on disk so a resumed run picks up where this left off)

        Returns:
            List of segments with 'audio_path' and 'speed' added, theo đúng thứ
            tự segment gốc (kể cả khi chạy song song).
        """
        ensure_dir(output_dir)

        # Với mỗi segment có lời, tìm thời điểm bắt đầu của segment CÓ LỜI kế
        # tiếp. Auto-fit sẽ cho giọng tràn vào khoảng lặng phía sau slot thay vì
        # ép quá nhanh — phần dư không đẩy lùi câu sau nên giảm lệch timestamp.
        voiced_indices = [
            idx for idx, s in enumerate(segments) if s.get("text", "").strip()
        ]
        next_voiced_start = {
            idx: segments[voiced_indices[pos + 1]]["start"]
            for pos, idx in enumerate(voiced_indices[:-1])
        }

        # Tách sẵn phần đã có cache — không tốn API, không cần vào pool.
        pending: List[tuple] = []  # (index, segment, audio_path)
        done: Dict[int, Dict[str, Any]] = {}
        for i in voiced_indices:
            audio_path = os.path.join(output_dir, f"{prefix}_{i:04d}.wav")
            if self._cached_audio_ok(audio_path):
                # 'speed' chỉ để log, không ai dùng xuôi dòng; file trên đĩa đã
                # được ép tốc độ ở lần chạy trước nên không đụng vào nữa.
                done[i] = {**segments[i], "audio_path": audio_path, "speed": None}
            else:
                pending.append((i, segments[i], audio_path))

        if done:
            print(f"  ♻️ Dùng lại {len(done)} segment audio đã có sẵn.")
        if not pending:
            return [done[i] for i in sorted(done)]

        if self._max_workers > 1:
            # Dựng client TRƯỚC khi vào pool: property lazy không thread-safe,
            # bốn thread cùng chạm sẽ tạo bốn client (và bốn lần validate key).
            _ = self.ausync
            self._render_pending_parallel(pending, next_voiced_start, done, should_cancel)
        else:
            self._render_pending_serial(pending, next_voiced_start, done, should_cancel)

        return [done[i] for i in sorted(done)]

    def _render_pending_serial(
        self,
        pending: List[tuple],
        next_voiced_start: Dict[int, float],
        done: Dict[int, Dict[str, Any]],
        should_cancel: Optional[Callable[[], bool]],
    ) -> None:
        for i, segment, audio_path in pending:
            if should_cancel and should_cancel():
                print(f"⏹️ Đã hủy — dừng tạo giọng ở segment {i}.")
                return
            try:
                done[i] = self._render_segment(
                    i, segment, audio_path, next_voiced_start.get(i)
                )
            except Exception as e:
                print(f"  ❌ Lỗi segment {i + 1}: {e}")

    def _render_pending_parallel(
        self,
        pending: List[tuple],
        next_voiced_start: Dict[int, float],
        done: Dict[int, Dict[str, Any]],
        should_cancel: Optional[Callable[[], bool]],
    ) -> None:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        cancelled = False

        def task(i: int, segment: Dict[str, Any], audio_path: str):
            # Kiểm tra hủy NGAY ĐẦU mỗi task, không chỉ ở vòng lặp thu kết quả:
            # worker vừa xong một segment là bốc ngay segment kế trong hàng đợi,
            # nên future.cancel() gần như không bao giờ kịp. Không có chốt này
            # thì bấm Hủy vẫn tổng hợp (và trả tiền) cho toàn bộ segment.
            if cancelled or (should_cancel and should_cancel()):
                return None
            return self._render_segment(i, segment, audio_path, next_voiced_start.get(i))

        with ThreadPoolExecutor(max_workers=self._max_workers) as pool:
            futures = {
                pool.submit(task, i, segment, audio_path): i
                for i, segment, audio_path in pending
            }
            for fut in as_completed(futures):
                i = futures[fut]
                if not cancelled and should_cancel and should_cancel():
                    cancelled = True
                    for f in futures:
                        f.cancel()  # chỉ ăn với task chưa khởi chạy
                    print("⏹️ Đã hủy — dừng tạo giọng.")
                try:
                    result = fut.result()
                except Exception as e:
                    print(f"  ❌ Lỗi segment {i + 1}: {e}")
                    continue
                # None = task bị bỏ qua vì đã hủy; file của các task đang dở vẫn
                # được ghi xong và sẽ được dùng lại ở lần chạy sau.
                if result is not None:
                    done[i] = result

    def generate_full_audio(self, text: str, output_path: str) -> str:
        """
        Generate a single audio file from full text.

        Args:
            text: Full text to synthesize
            output_path: Path to save the WAV file

        Returns:
            Path to the saved audio file
        """
        return self.generate_audio(text, output_path)
