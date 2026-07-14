"""
Dubbing Pipeline - Full end-to-end video dubbing workflow.
Orchestrates: Transcribe → Translate → TTS → Mix Video
"""

import os
import json
import shutil
from typing import Optional, List, Dict, Any, Callable

from video_long_tieng.transcriber import VideoLongTieng
from video_long_tieng.translator import Translator, TranslationQuotaExhausted
from video_long_tieng.tts import VoiceGenerator
from video_long_tieng.mixer import VideoMixer
from video_long_tieng.subtitle import SubtitleExporter
from video_long_tieng.utils import ensure_dir, validate_file, format_duration, get_audio_duration


class ManualTranslationRequired(RuntimeError):
    """
    Pipeline dừng ở bước 2 và chờ một bản dịch thủ công.

    Xảy ra khi người dùng chọn engine 'manual', hoặc khi Gemini cạn sạch quota.
    Prompt đã được ghi sẵn ra ``prompt_path``; người dùng dán nó vào một AI bất
    kỳ rồi chạy lại pipeline với ``translation_file`` trỏ tới câu trả lời.

    Work dir được giữ lại nên lần chạy sau tái dùng transcript Whisper đã có.
    """

    def __init__(self, prompt_path: str, segment_count: int):
        self.prompt_path = prompt_path
        self.segment_count = segment_count
        super().__init__(
            f"Cần bản dịch thủ công cho {segment_count} câu. "
            f"Prompt đã xuất tại: {prompt_path}"
        )


def export_manual_prompt(
    translator: Translator,
    segments: List[Dict[str, Any]],
    work_dir: str,
    log: Callable[[str], None] = print,
) -> ManualTranslationRequired:
    """
    Ghi prompt dịch thủ công ra ``work_dir`` và dựng exception để caller ném.

    Trả về (chứ không ném) exception để chỗ gọi giữ được ``raise ... from exc``,
    không mất nguyên nhân gốc. Dùng chung bởi DubbingPipeline và BatchWorker.
    """
    prompt_path = os.path.join(work_dir, Translator.MANUAL_PROMPT_FILENAME)
    with open(prompt_path, "w", encoding="utf-8") as f:
        f.write(translator.build_manual_prompt(segments))

    count = sum(1 for s in segments if s["text"].strip())
    log("\n" + "=" * 60)
    log("📋 CẦN DỊCH THỦ CÔNG")
    log("=" * 60)
    log(f"📄 Prompt đã xuất: {prompt_path}")
    log(f"   Gồm {count} câu, kèm ngân sách âm tiết cho từng câu.")
    log("   1. Mở file, copy phần dưới dấu ==== gửi cho một AI bất kỳ")
    log("   2. Lưu câu trả lời vào một file .txt")
    log("   3. Chạy lại, chọn file .txt đó làm 'File bản dịch'")
    log("   (Whisper sẽ không chạy lại — transcript đã có trong cache)")
    return ManualTranslationRequired(prompt_path, count)


class DubbingPipeline:
    """
    Full dubbing pipeline for creating Vietnamese dubbed videos.

    Pipeline steps:
    1. Transcribe audio using Whisper (speech-to-text)
    2. Translate text to Vietnamese (auto or manual)
    3. Generate Vietnamese voice using VieNeu-TTS
    4. Mix voice audio with original video

    Usage:
        pipeline = DubbingPipeline(whisper_model="base", voice="Bình An")
        pipeline.dub_video("input.mp4", "output_dubbed.mp4")
    """

    def __init__(
        self,
        whisper_model: str = "base",
        voice: Optional[str] = None,
        ref_audio: Optional[str] = None,
        source_lang: str = "auto",
        target_lang: str = "vi",
        device: Optional[str] = None,
        speed: float = 1.0,
        auto_fit: bool = True,
        max_fit_speed: float = 1.25,
        temperature: float = 0.8,
        emotion: str = "natural",
        repetition_penalty: float = 1.2,
        keep_background: bool = True,
        duck_db: float = 10.0,
        bg_gain_db: float = 0.0,
        voice_gain_db: float = 0.0,
        translate_engine: str = "gemini",
        translate_style: str = "review",
        gemini_api_key: Optional[str] = None,
        gemini_api_keys: Optional[List[str]] = None,
        tts_engine: str = "vieneu",
        ausync_api_key: Optional[str] = None,
        ausync_voice_id: Optional[str] = None,
        ausync_model: str = "fast",
        transcribe_source: str = "whisper",
        ocr_lang: str = "ch",
        ocr_sample_fps: float = 3.0,
        ocr_crop_top: float = 0.72,
        ocr_crop_bottom: float = 1.0,
        ocr_crop_left: float = 0.0,
        ocr_crop_right: float = 1.0,
        ocr_min_confidence: float = 0.5,
        ocr_similarity: float = 0.75,
    ):
        """
        Initialize dubbing pipeline.

        Args:
            whisper_model: Whisper model name for transcription
            voice: VieNeu-TTS preset voice name
            ref_audio: Path to reference audio for voice cloning
            source_lang: Source language for translation ('auto' for auto-detect)
            target_lang: Target language for translation (default: 'vi')
            device: Device for Whisper ('cuda' or 'cpu')
            speed: Speech speed multiplier (0.5=slow, 1.0=normal, 2.0=fast)
            auto_fit: Auto-adjust speed to fit segment timestamps
            max_fit_speed: Max time-stretch factor used by auto_fit (lower = gentler,
                           less "chipmunk", but more residual push-back drift)
            temperature: VieNeu sampling temperature (lower = steadier, higher = expressive)
            emotion: 'natural' or 'storytelling' (only affects cloned voices)
            repetition_penalty: VieNeu penalty against stutter/repeat loops
            keep_background: Keep the original music/ambience and duck it under the
                             dubbed voice instead of replacing the soundtrack
            duck_db: dB to lower the background by while a dubbed line plays
            bg_gain_db: Constant gain on the whole background (negative = quieter)
            voice_gain_db: Extra gain on the dubbed voice on top of the automatic
                           loudness normalization (positive = louder voice)
            translate_engine: 'gemini' (dịch tự động) hoặc 'manual' (xuất prompt,
                              người dùng dán vào AI ngoài rồi nạp bản dịch về)
            translate_style: Translation style - 'review', 'narration', 'casual', 'literal'
            gemini_api_key: Gemini API key (reads GEMINI_API_KEY env if None)
            gemini_api_keys: List of Gemini API keys for rotation (reads GEMINI_API_KEYS env if None)
            tts_engine: 'vieneu' (local, mặc định) hoặc 'ausync' (AusyncLab API)
            ausync_api_key: Khóa API AusyncLab (đọc env AUSYNC_API_KEY nếu None)
            ausync_voice_id: ID giọng AusyncLab (bắt buộc khi tts_engine='ausync')
            ausync_model: 'fast' (rẻ nhất) | 'myna-1-turbo' | 'myna-1' | 'myna-2'
            transcribe_source: nguồn text bước 1 — 'whisper' (nghe audio, mặc định)
                               hoặc 'ocr' (đọc phụ đề CỨNG cháy trên hình bằng
                               RapidOCR — chính xác hơn hẳn cho video có sẵn sub).
            ocr_lang: ngôn ngữ RapidOCR khi transcribe_source='ocr' ('ch'=Trung).
            ocr_sample_fps: số khung/giây lấy mẫu để OCR (cao hơn = mượt, chậm hơn).
            ocr_crop_top/ocr_crop_bottom: dải chiều dọc chứa phụ đề (tỷ lệ chiều cao).
            ocr_crop_left/ocr_crop_right: dải chiều ngang (tỷ lệ chiều rộng).
            ocr_min_confidence: ngưỡng tin cậy tối thiểu của box OCR.
            ocr_similarity: ngưỡng coi hai khung là cùng một câu phụ đề.
        """
        self.transcribe_source = transcribe_source
        if transcribe_source == "ocr":
            from video_long_tieng.ocr_subs import HardSubOCR
            self.transcriber = HardSubOCR(
                lang=ocr_lang, sample_fps=ocr_sample_fps,
                crop_top=ocr_crop_top, crop_bottom=ocr_crop_bottom,
                crop_left=ocr_crop_left, crop_right=ocr_crop_right,
                min_confidence=ocr_min_confidence,
                similarity_threshold=ocr_similarity,
                device=device,
            )
        else:
            self.transcriber = VideoLongTieng(model=whisper_model, device=device)
        self.translate_engine = translate_engine

        def _make_translator(engine: str) -> Translator:
            # fallback_to_google=False: Google Translate là engine duy nhất có thể
            # âm thầm kéo chất lượng xuống dưới baseline. Cạn quota → dịch thủ công.
            return Translator(
                source_lang=source_lang,
                target_lang=target_lang,
                engine=engine,
                style=translate_style,
                api_key=gemini_api_key,
                api_keys=gemini_api_keys,
                fallback_to_google=False,
            )

        # Thiếu API key thì HOÃN lỗi tới bước 2 thay vì ném ở đây: Whisper cần
        # chạy trước để có transcript, nếu không sẽ chẳng có gì để xuất prompt.
        self._translator_unavailable: Optional[str] = None
        try:
            self.translator = _make_translator(translate_engine)
        except TranslationQuotaExhausted as exc:
            self._translator_unavailable = str(exc)
            self.translator = _make_translator("manual")
        self.voice_gen = VoiceGenerator(
            voice=voice, ref_audio=ref_audio, speed=speed, auto_fit=auto_fit,
            max_fit_speed=max_fit_speed,
            temperature=temperature, emotion=emotion,
            repetition_penalty=repetition_penalty,
            tts_engine=tts_engine,
            ausync_api_key=ausync_api_key,
            ausync_voice_id=ausync_voice_id,
            ausync_model=ausync_model,
        )
        self.mixer = VideoMixer()
        self.exporter = SubtitleExporter()
        self.keep_background = keep_background
        self.duck_db = duck_db
        self.bg_gain_db = bg_gain_db
        self.voice_gain_db = voice_gain_db

        # Tham số quyết định tính hợp lệ của từng cache khi resume. Nếu người dùng
        # đổi model/ngôn ngữ → transcript cũ vô hiệu; đổi engine/phong cách dịch →
        # bản dịch cũ vô hiệu; đổi giọng/tốc độ/... → audio cũ vô hiệu. Nhờ vậy
        # có thể GIỮ cache sau khi chạy xong mà không sợ tái dùng nhầm dữ liệu cũ.
        self._translate_style = translate_style
        self._source_lang = source_lang
        self._target_lang = target_lang
        self._audio_params = {
            "voice": voice,
            "ref_audio": ref_audio,
            "speed": speed,
            "auto_fit": auto_fit,
            "max_fit_speed": max_fit_speed,
            "temperature": temperature,
            "emotion": emotion,
            "tts_engine": tts_engine,
            "ausync_voice_id": ausync_voice_id,
            "ausync_model": ausync_model,
        }

    @staticmethod
    def _audio_cache_complete(
        translated_segments: List[Dict[str, Any]], segments_audio_dir: str
    ) -> bool:
        """
        Check whether cached TTS audio exists for every non-empty segment.

        More robust than counting files: matches each non-empty segment to its
        expected ``segment_XXXX.wav`` so leftover temp files or skipped empty
        segments don't cause false positives/negatives.
        """
        if not os.path.isdir(segments_audio_dir):
            return False
        expected = [i for i, s in enumerate(translated_segments) if s.get("text", "").strip()]
        if not expected:
            return False
        return all(
            os.path.exists(os.path.join(segments_audio_dir, f"segment_{i:04d}.wav"))
            for i in expected
        )

    @staticmethod
    def _file_signature(path: Optional[str]):
        """Chữ ký nhẹ của một file (để phát hiện file bản dịch thay đổi)."""
        if not path or not os.path.exists(path):
            return None
        st = os.stat(path)
        return [os.path.basename(path), st.st_size, int(st.st_mtime)]

    def _build_run_params(
        self, language: Optional[str], translation_file: Optional[str],
        transcript_srt: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Chụp lại tham số ảnh hưởng tới từng bước cache của lần chạy này."""
        return {
            "transcript": {
                "source": self.transcribe_source,
                "model": self.transcriber.model_name,
                "language": language or "auto",
                "srt_import": self._file_signature(transcript_srt),
            },
            "translation": {
                "engine": self.translate_engine,
                "style": self._translate_style,
                "src": self._source_lang,
                "tgt": self._target_lang,
                "manual_file": self._file_signature(translation_file),
            },
            "audio": self._audio_params,
        }

    @staticmethod
    def _load_run_params(params_path: str) -> Dict[str, Any]:
        """Đọc params.json của lần chạy trước (rỗng nếu chưa có)."""
        if not os.path.exists(params_path):
            return {}
        try:
            with open(params_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    @staticmethod
    def _save_run_params(params_path: str, params: Dict[str, Any]) -> None:
        """Lưu params.json để lần chạy sau đối chiếu cache."""
        try:
            with open(params_path, "w", encoding="utf-8") as f:
                json.dump(params, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def dub_video(
        self,
        input_video: str,
        output_video: str,
        translation_file: Optional[str] = None,
        transcript_srt: Optional[str] = None,
        language: Optional[str] = None,
        keep_intermediate: bool = False,
        export_srt: bool = True,
        burn_subs: bool = True,
        resume: bool = True,
        verbose: bool = True,
        visual=None,
        on_step_start: Optional[Callable[[int], None]] = None,
        on_step_finish: Optional[Callable[[int], None]] = None,
        should_cancel: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, str]:
        """
        Full dubbing pipeline: video in → dubbed video out.

        This is the single source of truth for the dubbing workflow, used by
        both the CLI and the GUI worker. It supports resuming a previously
        failed run (cached transcript/translation/audio are reused) and
        optional callbacks for driving a GUI progress UI.

        Args:
            input_video: Path to input video file
            output_video: Path to save the dubbed video
            translation_file: Path to a manual translation file in "[N] bản dịch"
                            format. Overrides both the configured engine and any
                            cached translation. If None, translate with the engine.
            transcript_srt: Đường dẫn file .srt tiếng gốc (vd bản OCR đã soát tay)
                            dùng làm transcript, BỎ QUA cả Whisper lẫn OCR ở bước 1.
            language: Source language code for Whisper (auto-detect if None)
            keep_intermediate: Keep intermediate files (segments audio, etc.)
            export_srt: Also export SRT subtitle file
            burn_subs: Burn subtitles into the video (white text, black outline, blur bg)
            resume: Reuse cached intermediate files from a previous run if present
            verbose: Print progress to stdout
            visual: VisualConfig hoặc dict — vị trí phụ đề & logo overlay
                    (None = phụ đề giữa-dưới mặc định, không logo)
            on_step_start: Callback fired with step index (0-3) when a step begins
            on_step_finish: Callback fired with step index (0-3) when a step ends
            should_cancel: Callback returning True to abort between steps

        Returns:
            Dictionary with paths to output files:
                - 'video': Path to dubbed video
                - 'srt': Path to SRT file (if export_srt=True)
                - 'transcript': Path to transcript JSON

        Raises:
            ManualTranslationRequired: engine là 'manual', hoặc Gemini cạn quota.
                Prompt đã ghi ra work_dir; chạy lại với ``translation_file`` để
                tiếp tục (transcript Whisper được tái dùng từ cache).
        """
        def log(msg: str) -> None:
            if verbose:
                print(msg)

        def step_start(i: int) -> None:
            if on_step_start:
                on_step_start(i)

        def step_finish(i: int) -> None:
            if on_step_finish:
                on_step_finish(i)

        def cancelled() -> bool:
            return bool(should_cancel and should_cancel())

        validate_file(input_video)
        base_name = os.path.splitext(os.path.basename(input_video))[0]
        output_dir = os.path.dirname(output_video) or "output"
        work_dir = os.path.join(output_dir, f".{base_name}_work")
        ensure_dir(work_dir)
        ensure_dir(output_dir)

        transcript_path = os.path.join(work_dir, "transcript.json")
        translated_path = os.path.join(work_dir, "translated.json")
        segments_audio_dir = os.path.join(work_dir, "segments_audio")
        params_path = os.path.join(work_dir, "params.json")

        # So khớp tham số lần trước với lần này để biết cache nào còn dùng được.
        old_params = self._load_run_params(params_path)
        new_params = self._build_run_params(language, translation_file, transcript_srt)
        transcript_fp_ok = old_params.get("transcript") == new_params["transcript"]
        translation_fp_ok = (
            transcript_fp_ok
            and old_params.get("translation") == new_params["translation"]
        )
        audio_fp_ok = (
            translation_fp_ok
            and old_params.get("audio") == new_params["audio"]
        )

        results: Dict[str, str] = {}
        pipeline_success = False

        # Chữ ký được commit dần sau MỖI bước hoàn thành, không chờ tới lúc chạy
        # xong cả pipeline. Nhờ vậy khi dừng ở bước 2 để chờ bản dịch thủ công
        # (ManualTranslationRequired), chữ ký transcript đã nằm trên đĩa → lần
        # chạy lại tái dùng được transcript, Whisper không chạy lại.
        _STEP_ORDER = ["transcript", "translation", "audio"]
        committed_params: Dict[str, Any] = dict(old_params)

        def commit_params(step_key: str) -> None:
            # Nếu bước này đổi giá trị so với lần trước thì mọi chữ ký HẠ NGUỒN
            # (dịch/audio) không còn đáng tin — xóa để không validate nhầm cache
            # cũ sinh ra từ transcript/bản dịch khác. Nếu giá trị y hệt thì giữ
            # nguyên chữ ký hạ nguồn (cache của chúng vẫn hợp lệ, ví dụ khi hủy
            # giữa chừng ở một dự án đã cache đầy đủ).
            if committed_params.get(step_key) != new_params[step_key]:
                for downstream in _STEP_ORDER[_STEP_ORDER.index(step_key) + 1:]:
                    committed_params.pop(downstream, None)
            committed_params[step_key] = new_params[step_key]
            self._save_run_params(params_path, committed_params)

        try:
            # === STEP 1: Transcribe ===
            if cancelled():
                return results
            step_start(0)

            if resume and transcript_fp_ok and os.path.exists(transcript_path):
                log("📝 BƯỚC 1/4: Nhận dạng giọng nói — ĐÃ CÓ CACHE, bỏ qua ⏩")
                with open(transcript_path, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                segments = cached["segments"]
                detected_lang = cached.get("language", "unknown")
                log(f"✅ Tải từ cache: {len(segments)} segments, ngôn ngữ: {detected_lang}")
            else:
                log("\n" + "=" * 60)
                if transcript_srt:
                    title = "Nạp phụ đề gốc từ file .srt"
                elif self.transcribe_source == "ocr":
                    title = "Đọc phụ đề cứng trên hình (OCR)"
                else:
                    title = "Nhận dạng giọng nói (Whisper)"
                log(f"📝 BƯỚC 1/4: {title}")
                log("=" * 60)

                duration = get_audio_duration(input_video)
                if duration:
                    log(f"⏱️ Thời lượng video: {format_duration(duration)}")

                if transcript_srt:
                    # File .srt tiếng gốc (vd bản OCR đã soát tay) → dùng thẳng,
                    # bỏ qua cả Whisper lẫn OCR. Ngôn ngữ nguồn để translator tự
                    # nhận (hoặc theo ``language`` nếu người dùng chỉ định).
                    from video_long_tieng.utils import parse_srt
                    log(f"📄 Nạp transcript: {transcript_srt}")
                    segments = parse_srt(transcript_srt)
                    if not segments:
                        raise ValueError(
                            f"File .srt không có câu nào đọc được: {transcript_srt}"
                        )
                    detected_lang = language or "auto"
                    full_text = " ".join(s["text"] for s in segments)
                else:
                    transcription = self.transcriber.transcribe(
                        input_video, language=language, verbose=verbose
                    )
                    segments = transcription["segments"]
                    detected_lang = transcription.get("language", "unknown")
                    full_text = transcription.get("text", "")

                log(f"✅ Nhận dạng xong! Ngôn ngữ: {detected_lang}, {len(segments)} segments")

                # Save transcript for potential resume
                with open(transcript_path, "w", encoding="utf-8") as f:
                    json.dump({
                        "language": detected_lang,
                        "text": full_text,
                        "segments": [
                            {"start": s["start"], "end": s["end"], "text": s["text"]}
                            for s in segments
                        ]
                    }, f, ensure_ascii=False, indent=2)

            results["transcript"] = transcript_path
            commit_params("transcript")
            step_finish(0)

            # === STEP 2: Translate ===
            if cancelled():
                return results
            step_start(1)

            # File bản dịch do người dùng đưa vào LUÔN thắng cache: họ vừa dán nó
            # vào để thay thế bản dịch cũ, đọc lại translated.json sẽ phớt lờ nó.
            use_cached_translation = (
                resume and not translation_file and translation_fp_ok
                and os.path.exists(translated_path)
            )
            if use_cached_translation:
                log("🌐 BƯỚC 2/4: Dịch thuật — ĐÃ CÓ CACHE, bỏ qua ⏩")
                with open(translated_path, "r", encoding="utf-8") as f:
                    translated_segments = json.load(f)
                log(f"✅ Tải từ cache: {len(translated_segments)} segments đã dịch")
            else:
                log("\n" + "=" * 60)
                log("🌐 BƯỚC 2/4: Dịch thuật sang tiếng Việt")
                log("=" * 60)

                self.translator.set_source_lang(detected_lang)

                if translation_file:
                    log(f"📄 Nạp bản dịch thủ công: {translation_file}")
                    manual_lines = self.translator.load_manual_translation_file(
                        translation_file, segments
                    )
                    translated_segments = self.translator.apply_manual_translation(
                        segments, manual_lines
                    )
                elif self.translate_engine == "manual" or self._translator_unavailable:
                    if self._translator_unavailable:
                        log(f"⚠️ {self._translator_unavailable}")
                    raise export_manual_prompt(self.translator, segments, work_dir, log)
                else:
                    log(f"🤖 Dịch tự động {detected_lang} → vi ({self.translator.engine})")
                    translate_checkpoint = os.path.join(work_dir, "translate_checkpoint.json")
                    try:
                        translated_segments = self.translator.translate_segments(
                            segments, checkpoint_path=translate_checkpoint,
                            should_cancel=should_cancel,
                        )
                    except TranslationQuotaExhausted as exc:
                        # Cạn quota giữa chừng: bỏ phần Gemini đã dịch và xuất
                        # prompt TOÀN BỘ. Trộn hai nguồn sẽ lệch xưng hô, tên
                        # riêng và giọng văn ở chỗ nối — một AI dịch trọn video
                        # thì nhất quán hơn hẳn.
                        log(f"\n⚠️ {exc}")
                        raise export_manual_prompt(self.translator, segments, work_dir, log) from exc

                # Hủy giữa chừng: KHÔNG lưu translated.json (bản dịch dở dang sẽ
                # đầu độc cache resume) — checkpoint theo chunk đã giữ phần dịch xong.
                if cancelled():
                    return results

                log(f"✅ Dịch xong! {len(translated_segments)} segments")
                for i, seg in enumerate(translated_segments[:3]):
                    log(f"  [{i + 1}] {seg.get('original_text', '')[:40]}...")
                    log(f"      → {seg['text'][:40]}...")

                # Save translated segments for potential resume
                with open(translated_path, "w", encoding="utf-8") as f:
                    json.dump(translated_segments, f, ensure_ascii=False, indent=2)

            # Strip any "[N]" numbering artifacts before TTS/subtitles — also
            # covers stale caches/checkpoints saved by older versions.
            translated_segments = [
                {**seg, "text": Translator.clean_translation_text(seg.get("text", ""))}
                for seg in translated_segments
            ]

            commit_params("translation")
            step_finish(1)

            # === STEP 3: Generate Voice ===
            if cancelled():
                return results
            step_start(2)

            # Chỉ tái dùng audio khi bản dịch cũng lấy từ cache (nội dung không
            # đổi) VÀ tham số giọng y hệt — tránh phát giọng cũ sau khi đổi voice.
            audio_ok = use_cached_translation and audio_fp_ok
            if resume and audio_ok and self._audio_cache_complete(translated_segments, segments_audio_dir):
                log("🔊 BƯỚC 3/4: Tạo giọng đọc — ĐÃ CÓ CACHE, bỏ qua ⏩")
                voiced_segments = []
                for i, seg in enumerate(translated_segments):
                    audio_path = os.path.join(segments_audio_dir, f"segment_{i:04d}.wav")
                    if os.path.exists(audio_path):
                        voiced_segments.append({**seg, "audio_path": audio_path})
                log(f"✅ Tải từ cache: {len(voiced_segments)} audio segments")
            else:
                log("\n" + "=" * 60)
                log("🔊 BƯỚC 3/4: Tạo giọng đọc tiếng Việt (VieNeu-TTS)")
                log("=" * 60)

                # Nếu tham số giọng (voice/tốc độ/temp...) hoặc bản dịch đã đổi thì
                # WAV segment cũ không còn đúng — xóa để tổng hợp lại, nếu không
                # generate_segments_audio sẽ tái dùng nhầm file cũ (vd giữ nguyên
                # tốc độ cũ dù đã tăng slider). Chỉ giữ khi CÙNG tham số + bản dịch
                # (trường hợp resume dở dang: tái dùng phần đã xong).
                if os.path.isdir(segments_audio_dir) and not (audio_fp_ok and use_cached_translation):
                    shutil.rmtree(segments_audio_dir, ignore_errors=True)
                    log("🧹 Tham số giọng/bản dịch đã đổi — làm mới audio segment.")

                voiced_segments = self.voice_gen.generate_segments_audio(
                    translated_segments, segments_audio_dir,
                    should_cancel=should_cancel,
                )

                # Hủy giữa chừng: file audio đã tạo vẫn nằm trên đĩa cho resume
                if cancelled():
                    return results

                log(f"✅ Tạo giọng xong! {len(voiced_segments)} audio segments")

            commit_params("audio")
            step_finish(2)

            # === STEP 4: Mix Video ===
            if cancelled():
                return results
            step_start(3)
            log("\n" + "=" * 60)
            log("🎞️ BƯỚC 4/4: Ghép audio vào video" + (" + burn phụ đề" if burn_subs else ""))
            log("=" * 60)

            self.mixer.create_dubbed_video(
                input_video, voiced_segments, output_video,
                burn_subs=burn_subs,
                subtitle_segments=translated_segments,
                keep_background=self.keep_background,
                duck_db=self.duck_db,
                bg_gain_db=self.bg_gain_db,
                voice_gain_db=self.voice_gain_db,
                visual=visual,
            )
            results["video"] = output_video
            log(f"✅ Video lồng tiếng đã lưu: {output_video}")

            # Export SRT if requested
            if export_srt:
                if burn_subs:
                    # Save SRT in a subfolder to prevent video players from
                    # auto-loading it on top of the already-burned subtitles
                    srt_dir = os.path.join(output_dir, "subtitles")
                    ensure_dir(srt_dir)
                    srt_path = os.path.join(
                        srt_dir,
                        os.path.splitext(os.path.basename(output_video))[0] + ".srt"
                    )
                else:
                    srt_path = os.path.splitext(output_video)[0] + ".srt"
                # SRT dùng timestamp giọng thực tế phát (đã retime) để khớp tiếng
                srt_segments = self.mixer.last_sync_segments or translated_segments
                self.exporter.to_srt(srt_segments, srt_path)
                results["srt"] = srt_path
                log(f"📝 Phụ đề SRT: {srt_path}")

            step_finish(3)
            pipeline_success = True

        finally:
            # GIỮ cache cả khi thành công: lần chạy lại (đổi vị trí phụ đề, logo,
            # mức duck, giọng...) sẽ bỏ qua Whisper/dịch/TTS nếu tham số không đổi
            # — params.json + fingerprint ở đầu hàm bảo đảm không tái dùng nhầm.
            # Chữ ký đã được commit_params ghi dần sau mỗi bước (kể cả khi dừng ở
            # bước 2 chờ bản dịch thủ công), nên ở đây chỉ cần log lại.
            # Muốn làm lại từ đầu: xóa thư mục ``work_dir`` này.
            if pipeline_success and os.path.exists(work_dir):
                log(f"💾 Đã giữ cache để lần sau chạy lại nhanh (bỏ qua bước đã xong): {work_dir}")
            elif not pipeline_success and os.path.exists(work_dir):
                log(f"💾 Giữ lại file tạm để resume: {work_dir}")

        if verbose:
            log("\n" + "=" * 60)
            log("🎉 HOÀN TẤT! Pipeline lồng tiếng thành công!")
            log("=" * 60)
            for key, path in results.items():
                log(f"  📁 {key}: {path}")

        return results

    def list_voices(self) -> List[tuple]:
        """List all available VieNeu-TTS preset voices."""
        return self.voice_gen.list_voices()
